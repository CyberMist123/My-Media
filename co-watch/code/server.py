"""共同观影服务（127.0.0.1:8791）：给 Jellyfin 网页里的注入脚本供弹幕/场次数据，跟着她的播放进度把感知材料增量喂给 Fable。

python server.py            环境变量 CO_WATCH_MODEL 可临时换模型（测管道用，正式用 Fable）
增量读取照 open-watch-cinema：服务端记游标，只放出 ≤ 播放头的材料；拖动进度时只补播放头往前一小段，并告诉 Fable「她跳过去了」。
"""
import json
import os
import re
import threading
import time
import traceback
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from common import DATA, HERE, LAB, PACKS, clip, clip_for_item, hms, jellyfin, read_json, write_json
from fable import FABLE_MODEL, FableSession, material, parse_reply

PORT = 8791
SESSIONS = DATA / 'sessions'
MODEL = os.environ.get('CO_WATCH_MODEL', FABLE_MODEL)
FEED_SEC = float(os.environ.get('CO_WATCH_FEED_SEC', '30'))   # 她不说话时，每放多少秒给 Fable 一次材料
START_SEC = 8                                                  # 刚开始一起看时，先给一小段就开场
STALE_SEC = 25                                                 # 回复晚于这么久，只进侧栏不飘屏
ALLOWED_ORIGINS = re.compile(r'^https?://(127\.0\.0\.1|localhost)(:\d+)?$')
LOG = DATA / 'server.log'


def log(*a):
    with open(LOG, 'a', encoding='utf-8') as f:
        f.write(time.strftime('%m-%d %H:%M:%S ') + ' '.join(str(x) for x in a) + '\n')


# ---------- 片段识别 ----------
_item_cache = {}


def resolve_item(item_id):
    if item_id in _item_cache:
        return _item_cache[item_id]
    cid = clip_for_item(item_id)
    if not cid:
        try:
            path = (jellyfin(f'/Items?Ids={item_id}&Fields=Path&Recursive=true')['Items'] or [{}])[0].get('Path', '')
        except Exception:  # noqa: BLE001
            path = ''
        for k, c in LAB['clips'].items():
            if path and path.lower() in (c.get('jellyfin_path', '').lower(), c['src'].lower()):
                cid = k
    _item_cache[item_id] = cid
    return cid


def default_variant(cid):
    pref = LAB['clips'][cid].get('live_pack') or LAB.get('live_pack', [
        'video-agy-cine-v2', 'video-agy-rich-cine', 'video-agy', 'video-api-rich-cine', 'video-api-rich', 'subs'])
    for v in ([pref] if isinstance(pref, str) else pref):
        p = read_json(PACKS / cid / f'{v}.json')
        if p and p.get('complete', True) and p.get('entries'):   # 只认完整包（v1 包没有这个字段，按完整处理）
            return v
    return 'subs'


def bili(cid):
    p = LAB['clips'][cid].get('bili_xml')
    if not p or not Path(p).exists():
        return []
    out = []
    for d in ET.parse(p).getroot().iter('d'):
        parts = d.get('p', '').split(',')
        try:
            out.append({'time': float(parts[0]), 'mode': int(parts[1]), 'color': int(parts[3]), 'text': d.text or ''})
        except (ValueError, IndexError):
            pass
    return out


def history(cid):
    rows = []
    for f in sorted((SESSIONS / cid).glob('*.json')):
        s = read_json(f, {})
        rows.append({'id': s.get('id'), 'kind': s.get('kind'), 'model': s.get('model'), 'variant': s.get('variant'),
                     'started': s.get('started'), 'ended': s.get('ended'), 'rating': s.get('rating'),
                     'count': len(s.get('messages', []))})
    return rows


# ---------- 现场（共同观影） ----------
class Live:
    def __init__(self, cid, item_id):
        self.cid, self.item_id, self.c = cid, item_id, clip(cid)
        self.variant = default_variant(cid)
        self.entries = read_json(PACKS / cid / f'{self.variant}.json', {}).get('entries', [])
        sid = time.strftime('%m%d-%H%M%S') + f'-{cid}-live'
        self.ses = {'id': sid, 'clip': cid, 'kind': 'live', 'model': MODEL, 'variant': self.variant,
                    'started': time.strftime('%Y-%m-%d %H:%M:%S'), 'ended': None, 'messages': [], 'usage': []}
        self.cursor = None          # 已经给 Fable 看到的影片时间（只在一轮成功后提交）
        self.pos = {'t': None, 'paused': True, 'rate': 1.0, 'at': 0}
        self.pending, self.notes = [], []
        self.generation = 0         # 每次拖动 +1：用来认出「拖动前那一轮」的回复
        self.flush_tail = False     # 暂停/放完时，把不足一喂的尾巴也送出去
        self.started_feed = False
        self.busy, self.failed, self.error = False, False, ''
        self.alive = True
        self.cond = threading.Condition(threading.RLock())
        self.fable = None
        threading.Thread(target=self.loop, daemon=True).start()

    # ---- 状态写入一律在锁内 ----
    def save(self):
        write_json(SESSIONS / self.cid / f"{self.ses['id']}.json", self.ses)

    def add(self, sender, kind, t, text, **kw):
        with self.cond:
            m = {'n': len(self.ses['messages']), 'sender': sender, 'kind': kind,
                 't': round(t, 2) if t is not None else None, 'text': text, 'at': time.strftime('%H:%M:%S')}
            m.update(kw)
            self.ses['messages'].append(m)
            self.save()
            return m

    def progress(self, t, paused, seek=False, rate=1.0, ended=False):
        with self.cond:
            prev = self.pos['t']
            self.pos = {'t': t, 'paused': paused, 'rate': rate, 'at': time.time()}
            if self.cursor is None:
                self.cursor = max(self.c['start'], t - 15)
            elif seek and prev is not None and abs(t - prev) > 2:
                self.generation += 1
                if t < prev:
                    self.notes.append(f'她把进度从 {hms(prev)} 拖回到 {hms(t)}，在回看——后面你已经看过的别主动带出来')
                    self.cursor = min(self.cursor, t)
                else:
                    self.notes.append(f'她从 {hms(prev)} 跳到了 {hms(t)}，中间那段你没看到')
                    self.cursor = max(self.cursor, t - 15)
                self.failed = False
            if paused or ended:
                self.flush_tail = True
            self.cond.notify_all()

    def chat(self, t, text, paused=None):
        with self.cond:
            if paused is not None:
                self.pos.update(t=t, paused=paused, at=time.time())
            m = self.add('her', 'chat', t, text, said_at=t)
            self.pending.append(m)
            self.failed = False          # 她一说话就重试（失败那轮的话也还在 pending 里）
            self.cond.notify_all()

    def loop(self):
        while True:
            with self.cond:
                self.cond.wait(timeout=1)
                if not self.alive:
                    break
                t = self.pos['t']
                if t is None or self.cursor is None or self.busy:
                    continue
                playing_for = t - self.cursor
                first_due = not self.started_feed and playing_for >= START_SEC
                auto = (not self.failed and not self.pos['paused'] and (first_due or playing_for >= FEED_SEC))
                tail = self.flush_tail and playing_for >= 2 and not self.failed
                if self.failed or not (self.pending or self.notes or auto or tail):
                    continue          # 失败后不自己重试；她说话或拖动会清掉 failed
                a, b = self.cursor, max(t, self.cursor)
                said, self.pending = self.pending, []
                notes, self.notes = self.notes, []
                self.flush_tail = False
                gen = self.generation
                self.busy = True
            try:
                self.turn(a, b, said, notes, gen)
            except Exception as e:  # noqa: BLE001
                log('turn error', traceback.format_exc())
                with self.cond:
                    self.pending = said + self.pending      # 她的话不丢，等她下次说话/拖动再送
                    self.notes = notes + self.notes
                    self.failed, self.error = True, str(e)
                self.add('system', 'error', b, f'（Fable 没接上：{e}。你再说一句就会重试）')
            else:
                with self.cond:
                    if gen == self.generation:
                        self.cursor = max(self.cursor, b)
                    self.started_feed = True
                    self.error = ''
            finally:
                with self.cond:
                    self.busy = False
                    self.cond.notify_all()
        if self.fable:
            self.fable.close()

    def turn(self, a, b, said, notes, gen):
        if self.fable is None:
            where = ('这是第一集的开头。' if self.c['start'] == 0 else
                     f"实验片段从影片 {hms(self.c['start'])} 开始，之前的部分你没看过。")
            self.fable = FableSession(f"【这次】你和她一起看{self.c['title']}（{self.c['kind']}）。她在 Jellyfin 里放，你在旁边。{where}",
                                      model=MODEL, effort='medium', log=log)
            self.ses['claude_session_id'] = self.fable.session_id
        parts = []
        if not self.ses.get('opened'):
            parts.append('（她按下了一起看）')
            self.ses['opened'] = True
        state = []
        if self.pos['paused']:
            state.append('现在是暂停的')
        if abs(self.pos.get('rate', 1.0) - 1.0) > 0.01:
            state.append(f"她在用 {self.pos['rate']:g} 倍速")
        parts += [f'（{n}）' for n in notes + state]
        end = min(b, self.c['end'])
        if a < end:
            parts.append(material(self.entries, a, end, now=b))
        if b > self.c['end']:
            parts.append(f"（材料只准备到 {hms(self.c['end'])}，再往后没有记录了）")
        for m in said:
            parts.append(f"她（在 {hms(m['t'])}）：{m['text']}")
        msg = '\n'.join(parts)
        started = time.time()
        reply, usage = self.fable.send(msg)
        with self.cond:
            now_t = self.pos['t'] if self.pos['t'] is not None else b
            stale_gen = gen != self.generation
        lag = time.time() - started
        self.ses['usage'].append(usage)
        items = parse_reply(reply, min(a, b - 1), max(now_t, b), default='chat' if said else 'note')
        with open(DATA / 'runs' / f"live-{self.ses['id']}.jsonl", 'a', encoding='utf-8') as f:
            f.write(json.dumps({'at': time.strftime('%H:%M:%S'), 'range': [a, b], 'now': now_t, 'gen': gen,
                                'stale_gen': stale_gen, 'input': msg, 'output': reply, 'usage': usage},
                               ensure_ascii=False) + '\n')
        for it in items:
            target = it['t'] if it['t'] is not None else now_t
            stale = stale_gen or (now_t - target > STALE_SEC) or it['bad_time']
            kind = it['kind']
            self.add('fable', kind, target, it['text'], said_at=now_t, stale=stale, bad_time=it['bad_time'],
                     lag=round(lag, 1))
        if not items:
            self.add('fable', 'quiet', now_t, '（安静看）', said_at=now_t)

    def stop(self):
        with self.cond:
            self.alive = False
            self.ses['ended'] = time.strftime('%Y-%m-%d %H:%M:%S')
            self.save()
            self.cond.notify_all()


LIVE = {}
LIVE_LOCK = threading.Lock()


# ---------- HTTP ----------
class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def cors(self):
        o = self.headers.get('Origin', '')
        if ALLOWED_ORIGINS.match(o):
            self.send_header('Access-Control-Allow-Origin', o)
            self.send_header('Access-Control-Allow-Headers', 'Content-Type')
            self.send_header('Access-Control-Allow-Methods', 'GET,POST,OPTIONS')
            self.send_header('Access-Control-Allow-Private-Network', 'true')

    def reply(self, obj, ctype='application/json; charset=utf-8', code=200):
        body = obj if isinstance(obj, bytes) else json.dumps(obj, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Cache-Control', 'no-store')
        self.cors()
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self.cors()
        self.end_headers()

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if u.path in ('/ui.js', '/danmaku.min.js'):
                return self.reply((HERE / 'web' / u.path.lstrip('/')).read_bytes(), 'application/javascript; charset=utf-8')
            if u.path == '/api/state':
                cid = resolve_item(q.get('itemId', ''))
                if not cid:
                    return self.reply({'known': False})
                lv = LIVE.get(q['itemId'])
                c = LAB['clips'][cid]
                return self.reply({'known': True, 'clip': cid, 'title': c['title'], 'start': c['start'], 'end': c['end'],
                                   'history': history(cid), 'hasBili': bool(c.get('bili_xml')),
                                   'live': {'id': lv.ses['id'], 'variant': lv.variant} if lv and lv.alive else None,
                                   'model': MODEL})
            if u.path == '/api/session':
                cid = resolve_item(q.get('itemId', ''))
                s = read_json(SESSIONS / cid / f"{q['id']}.json", {})
                return self.reply(s)
            if u.path == '/api/bili':
                return self.reply(bili(resolve_item(q.get('itemId', ''))))
            if u.path == '/api/live/events':
                lv = LIVE.get(q.get('itemId', ''))
                if not lv:
                    return self.reply({'messages': [], 'busy': False, 'alive': False})
                since = int(q.get('since', 0))
                with lv.cond:
                    msgs = list(lv.ses['messages'][since:])
                return self.reply({'messages': msgs, 'busy': lv.busy, 'alive': lv.alive, 'failed': lv.failed,
                                   'error': lv.error, 'cursor': lv.cursor})
            if u.path == '/health':
                return self.reply({'ok': True, 'model': MODEL, 'live': list(LIVE)})
            self.reply({'error': 'not found'}, code=404)
        except Exception as e:  # noqa: BLE001
            log('GET error', traceback.format_exc())
            self.reply({'error': str(e)}, code=500)

    def do_POST(self):
        u = urlparse(self.path)
        try:
            body = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)) or b'{}')
        except ValueError:
            return self.reply({'error': 'bad json (要 UTF-8)'}, code=400)
        item = body.get('itemId', '')
        try:
            if u.path == '/api/live/start':
                cid = resolve_item(item)
                if not cid:
                    return self.reply({'error': 'unknown item'}, code=400)
                with LIVE_LOCK:
                    if item not in LIVE or not LIVE[item].alive:
                        LIVE[item] = Live(cid, item)
                return self.reply({'id': LIVE[item].ses['id'], 'variant': LIVE[item].variant})
            if u.path == '/api/live/stop':
                with LIVE_LOCK:
                    lv = LIVE.pop(item, None)
                if lv:
                    lv.stop()
                return self.reply({'ok': True})
            lv = LIVE.get(item)
            if u.path == '/api/progress':
                if lv:
                    lv.progress(float(body['t']), bool(body.get('paused')), bool(body.get('seek')),
                                float(body.get('rate') or 1.0), bool(body.get('ended')))
                return self.reply({'ok': True, 'live': bool(lv)})
            if u.path == '/api/chat':
                if not lv:
                    return self.reply({'error': 'not live'}, code=400)
                lv.chat(float(body['t']), str(body['text'])[:2000], body.get('paused'))
                return self.reply({'ok': True})
            self.reply({'error': 'not found'}, code=404)
        except Exception as e:  # noqa: BLE001
            log('POST error', traceback.format_exc())
            self.reply({'error': str(e)}, code=500)


if __name__ == '__main__':
    log('start', PORT, MODEL)
    ThreadingHTTPServer(('127.0.0.1', PORT), H).serve_forever()

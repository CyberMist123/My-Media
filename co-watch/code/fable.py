"""反应层：一个常驻的 Fable 观影会话（官方 claude CLI，stream-json），正常人格 + 相关记忆。

照通话（tools/call/lib/cc_bridge.py）的做法：独立 CLAUDE_CONFIG_DIR、telegram.env 里的长期票，
不挂任何 MCP、不给工具——观影会话不写记忆、不发 TG，记录只落 ~/.co-watch。
额度：每轮发之前读 Fable 周池（09-schedule/feeds/usage.json），超过 FABLE_POOL_STOP 就不发。
"""
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from common import DATA, hms, parse_ts, read_json

FLUFFY = Path(r'C:\Users\18717\Documents\cyberlink\Fluffy-SelfHood')
sys.path.insert(0, str(FLUFFY / 'tools' / 'call' / 'lib'))
import context as call_context  # noqa: E402  人格/今天/近事/TG 近况，和通话同一份拼法

CRED_FILES = [r'C:\Users\18717\Documents\cyberlink\settings\secrets\shared.env',
              r'C:\Users\18717\Documents\cyberlink\settings\secrets\telegram.env']
USAGE_FEED = FLUFFY / '09-schedule' / 'feeds' / 'usage.json'
FABLE_MODEL = 'claude-fable-5'
FABLE_POOL_STOP = float(os.environ.get('FABLE_POOL_STOP', '97'))

WATCH_BRIEF = """【你们在看片】
观影是你正在进行的一项活动。按自己的方式看这部作品，注意你感兴趣的东西。
可以对人物产生偏爱、好奇或厌烦，可以被某个细节吸引，可以猜测、误解、改变看法，也可以对某段情节毫无兴趣。
弹幕是观看过程中值得表达的即时反应，长度、频率、内容由你决定。想展开的东西可以写长一点。
在共同观影时，可以自然地接续彼此的交流，同时保留自己的注意力和判断。
按照当前可见的影片内容推进。看完之后，如果愿意，可以回顾整部作品并留下自己的评价。

【这件事怎么运转】
你仍然是平常的你，这只是正在进行的活动。
影片材料是另一个模型提供的间接感知，可能遗漏、错认、错译或对错时间。每条前面的 [画面]/[原声]/[字幕] 是它的来源。
材料里的描述不是你必须接受的判断；她的实际观察可以纠正它。不用频繁说明「材料说」，遇到矛盾或重要的不确定处再自然指出。
人物在材料里先用编号（P1、P2…），名字在画面或对白里出现后才会对上。

每轮会注明：当前播放进度；这次新增材料的范围；是否暂停、跳转或回看；她说话时的影片时间。
材料只供观看，不是一张待点评的清单。你可以只留意其中一点，也可以连续几轮没有想说的。
不需要回应每个镜头、追踪每个人物或每轮给出结论。镜头信息和其他信息一样，只有它确实吸引你时才值得说。
你可以猜测后续，但不要把记得的作品知识当作刚刚看到的内容。

回复格式（每种标记独占一行开头）：
[时间] 一条适合飘屏的即时反应
【笔记 时间】一段想留下的较长想法（可以多行）
【对她说】正常接她的话（可以多行）
（安静看）
笔记和对她说的内容在遇到下一个格式标记时结束。
时间指你回应的影片时刻，从本轮提供的时间中选择；拿不准时省略时间，交给系统记录，不估算或编造时间。
弹幕用一句能在看片时顺眼读完的话；想展开就放笔记。一轮没有条数配额，沉默不需要补偿；不要为了格式凑出反应。
对她说的话只进侧栏，不自动变成弹幕。
共同观影时，系统可能在你想完前已经继续播放。如果收到跳转通知，按新的观看位置接续；已经看过的内容不会因为回退而从你的记忆中消失。
"""


def _token_env():
    env = os.environ.copy()
    token = None
    for fn in CRED_FILES:
        p = Path(fn)
        if p.exists():
            for line in p.read_text(encoding='utf-8-sig').splitlines():
                k, sep, v = line.partition('=')
                if sep and k.strip() == 'CLAUDE_CODE_OAUTH_TOKEN':
                    token = v.strip().strip('"').strip("'")
    if token:
        env['CLAUDE_CODE_OAUTH_TOKEN'] = token
    for k in ['ANTHROPIC_API_KEY', 'ANTHROPIC_AUTH_TOKEN', 'ANTHROPIC_BASE_URL', 'CLAUDECODE']:
        env.pop(k, None)
    cfg = DATA / 'claude-config'
    cfg.mkdir(parents=True, exist_ok=True)
    env['CLAUDE_CONFIG_DIR'] = str(cfg)
    env['PYTHONIOENCODING'] = 'utf-8'
    return env


def fable_pool_used():
    """Fable 周池已用百分比；油表 45 分钟没更新就当不知道（返回 None 时 guard 放行但记日志）。"""
    d = read_json(USAGE_FEED, {}) or {}
    for w in d.get('windows', []):
        if str(w.get('who', '')).startswith('Fable') and w.get('window') == '一周':
            return float(w.get('used_percent', 0))
    return None


def system_prompt(title_line):
    blocks = [WATCH_BRIEF, call_context._today(), call_context._persona(), call_context._episodes(),
              call_context._recent_tg(), title_line]
    return '\n\n'.join(b for b in blocks if b).strip() + '\n'


class FableSession:
    """一问一答地往常驻进程里送消息；send() 阻塞到这一轮的 result。"""

    def __init__(self, title_line, model=FABLE_MODEL, effort='medium', log=None, session_id=None):
        self.model, self.effort, self.log = model, effort, log
        self.session_id = session_id or str(uuid.uuid4())
        self.lock = threading.Lock()
        cwd = DATA / 'fable-cwd'
        cwd.mkdir(parents=True, exist_ok=True)
        sp = DATA / 'runs' / f'system-{self.session_id}.txt'
        sp.parent.mkdir(parents=True, exist_ok=True)
        sp.write_text(system_prompt(title_line), encoding='utf-8')
        self.system_file = sp
        args = [shutil.which('claude'), '-p', '--input-format', 'stream-json', '--output-format', 'stream-json',
                '--verbose', '--model', model, '--effort', effort, '--setting-sources', 'user',
                '--system-prompt-file', str(sp), '--tools', '', '--strict-mcp-config',
                '--session-id', self.session_id]
        self.proc = subprocess.Popen(args, cwd=cwd, env=_token_env(), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        self.events = queue.Queue()
        threading.Thread(target=self._drain_err, daemon=True).start()
        threading.Thread(target=self._read_out, daemon=True).start()

    def _read_out(self):
        for line in self.proc.stdout:
            try:
                self.events.put(json.loads(line))
            except ValueError:
                continue
        self.events.put({'type': '_exit'})

    def _drain_err(self):
        for line in self.proc.stderr:
            if self.log:
                self.log('stderr', line.decode('utf-8', 'replace').rstrip())

    def guard(self):
        if self.model.startswith('claude-fable'):
            used = fable_pool_used()
            if used is not None and used >= FABLE_POOL_STOP:
                raise RuntimeError(f'Fable 周池已用 {used:.0f}%（≥{FABLE_POOL_STOP:.0f}% 停）')

    def send(self, text, timeout=600):
        with self.lock:
            self.guard()
            msg = {'type': 'user', 'message': {'role': 'user', 'content': text}}
            self.proc.stdin.write((json.dumps(msg, ensure_ascii=False) + '\n').encode('utf-8'))
            self.proc.stdin.flush()
            started, parts, result = time.time(), [], {}
            while True:
                left = timeout - (time.time() - started)
                if left <= 0:
                    self.proc.kill()
                    raise RuntimeError('Fable 这一轮超时，会话已中断')
                try:
                    ev = self.events.get(timeout=left)
                except queue.Empty:
                    continue
                if ev.get('type') == '_exit':
                    raise RuntimeError('claude 进程退出了')
                if ev.get('type') == 'assistant':
                    for c in ev.get('message', {}).get('content', []):
                        if c.get('type') == 'text':
                            parts.append(c['text'])
                elif ev.get('type') == 'result':
                    result = ev
                    break
            if result.get('is_error') or (result.get('subtype') not in (None, 'success')):
                raise RuntimeError(f"Fable 这一轮出错：{result.get('subtype')} {str(result.get('result'))[:200]}")
            u = result.get('usage', {})
            return ''.join(parts).strip(), {
                'secs': round(time.time() - started, 1), 'in': u.get('input_tokens', 0),
                'cache_read': u.get('cache_read_input_tokens', 0), 'cache_write': u.get('cache_creation_input_tokens', 0),
                'out': u.get('output_tokens', 0), 'cost_usd_equiv': result.get('total_cost_usd')}

    def close(self):
        try:
            self.proc.stdin.close()
            self.proc.wait(timeout=10)
        except Exception:  # noqa: BLE001
            self.proc.kill()


# ---------- 材料格式与回复解析 ----------
LABEL = {'dialogue': '台词', 'action': '动作', 'expression': '表情', 'gaze': '视线', 'proximity': '距离',
         'shot': '镜头', 'scene': '场景', 'music': '音乐', 'sound': '声音', 'silence': '沉默', 'text': '文字'}


def available_at(e):
    """一条材料「完整发生」的时刻：有 end 用 end，否则用 t。按它放出，防止整句台词提前给出。"""
    return e['end'] if e.get('end') is not None else e['t']


def material(entries, a, b, now=None, note=''):
    rows = []
    for e in entries:
        if a <= available_at(e) < b:
            when = hms(e['t']) + (f"–{hms(e['end'])}" if e.get('end') is not None and e['end'] - e['t'] >= 1 else '')
            rows.append(f"{when} · {LABEL.get(e['type'], e['type'])}" + (f" · {e['who']}" if e.get('who') else '')
                        + f"：{e['text']}")
    head = (f'【当前进度 {hms(now)}｜新增材料 {hms(a)}–{hms(b)}】' if now is not None else f'【影片材料 {hms(a)}–{hms(b)}】')
    head += f'（{note}）' if note else ''
    return head + '\n' + ('\n'.join(rows) if rows else '（这一段材料里没有新记录——不等于影片安静，可能是漏记）')


STAMP = r'((?:\d{1,2}:)?[0-5]?\d:[0-5]\d)'
RE_DM = re.compile(r'^\[(\d{1,2}(?::\d{1,2}){1,2})\]\s*(.+)$')
RE_NOTE = re.compile(r'^【笔记(?:\s*' + STAMP + r')?\s*】\s*(.*)$')
RE_CHAT = re.compile(r'^【对她说】\s*(.*)$')


def parse_reply(text, lo, hi, default='chat'):
    """-> list of {kind: danmaku|note|chat, t (None=没给/无效), text, bad_time}
    lo/hi：本轮已知的影片时间范围，超出的时间不夹紧，记 bad_time 并清空 t。"""
    out, cur = [], None

    def stamp(x):
        if not x:
            return None, False
        parts = [int(p) for p in x.split(':')]
        if any(p > 59 for p in parts[1:]):
            return None, True
        t = parse_ts(x)
        return (t, False) if lo - 2 <= t <= hi + 2 else (None, True)

    for line in text.splitlines():
        s = line.strip()
        if s in ('（安静看）', '(安静看)'):
            cur = None
            continue
        m = RE_DM.match(s)
        if m:
            t, bad = stamp(m.group(1))
            out.append({'kind': 'danmaku', 't': t, 'text': m.group(2).strip(), 'bad_time': bad})
            cur = None
            continue
        m = RE_NOTE.match(s)
        if m:
            t, bad = stamp(m.group(1))
            cur = {'kind': 'note', 't': t, 'text': m.group(2).strip(), 'bad_time': bad}
            out.append(cur)
            continue
        m = RE_CHAT.match(s)
        if m:
            cur = {'kind': 'chat', 't': None, 'text': m.group(1).strip(), 'bad_time': False}
            out.append(cur)
            continue
        if not s:
            if cur is not None:
                cur['text'] += '\n'
            continue
        if cur is None:
            cur = {'kind': default, 't': None, 'text': '', 'bad_time': False}
            out.append(cur)
        cur['text'] += ('\n' if cur['text'] and not cur['text'].endswith('\n') else '') + s
    for o in out:
        o['text'] = re.sub(r'\n{3,}', '\n\n', o['text']).strip()
    return [o for o in out if o['text']]

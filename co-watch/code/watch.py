"""独立观影：Fable 按顺序看一段（每次喂 step 秒的感知材料），自己决定发不发弹幕、记不记笔记，最后可写影评和评分。

python watch.py <clip_id> <pack 变体，如 video-api / frames-api / subs> [--model claude-fable-5] [--step 60] [--effort medium]
记录：~/.co-watch/sessions/<clip>/<sid>.json（场次，Jellyfin 里回放用）+ ~/.co-watch/runs/watch/<sid>/turns.jsonl（原始输入输出与计时）
"""
import json
import re
import sys
import time

from common import DATA, PACKS, RUNS, clip, hms, read_json, write_json
from fable import FABLE_MODEL, FableSession, material, parse_reply

SESSIONS = DATA / 'sessions'


def intro(c, pack):
    where = ('这是第一集的开头。' if c['start'] == 0 else
             f"这一段从影片 {hms(c['start'])} 开始，前面的部分你没看过，也没人给你讲过。")
    return (f"【这次看的】{c['title']}（{c['kind']}）。{where}这次看到 {hms(c['end'])}。"
            f"材料来源：{ {'subs': '只有字幕', 'frames': '每 2 秒一帧的画面记录+字幕（没有声音）', 'video': '视频连声音的记录+字幕'}[pack['mode']] }。")


def main():
    a = sys.argv[1:]
    cid, variant = a[0], a[1]
    opt = lambda k, d: a[a.index(k) + 1] if k in a else d  # noqa: E731
    model, step, effort = opt('--model', FABLE_MODEL), float(opt('--step', '60')), opt('--effort', 'medium')
    c = clip(cid)
    pack = read_json(PACKS / cid / f'{variant}.json')
    entries = pack['entries']
    sid = time.strftime('%m%d-%H%M%S') + f'-{cid}-{variant}'
    run_dir = RUNS / 'watch' / sid
    run_dir.mkdir(parents=True, exist_ok=True)
    turns = open(run_dir / 'turns.jsonl', 'a', encoding='utf-8')

    def log(kind, text):
        turns.write(json.dumps({'at': time.strftime('%H:%M:%S'), 'kind': kind, 'text': text}, ensure_ascii=False) + '\n')
        turns.flush()

    ses = {'id': sid, 'clip': cid, 'kind': 'solo', 'model': model, 'variant': variant, 'started': time.strftime('%Y-%m-%d %H:%M:%S'),
           'ended': None, 'messages': [], 'rating': None, 'usage': []}
    fs = FableSession(intro(c, pack), model=model, effort=effort, log=log)
    ses['claude_session_id'] = fs.session_id
    t = c['start']
    first = True
    try:
        while t < c['end']:
            b = min(t + step, c['end'])
            msg = material(entries, t, b, now=b)
            if first:
                msg = '（开始放了）\n' + msg
                first = False
            reply, usage = fs.send(msg)
            items = parse_reply(reply, t, b, default='note')
            turns.write(json.dumps({'range': [t, b], 'input': msg, 'output': reply, 'usage': usage}, ensure_ascii=False) + '\n')
            turns.flush()
            ses['usage'].append(usage)
            for it in items:
                kind = 'note' if it['kind'] == 'chat' else it['kind']
                if it['bad_time'] and kind == 'danmaku':
                    kind = 'note'      # 时间无效的弹幕不飘屏，只进侧栏
                ses['messages'].append({'sender': 'fable', 'kind': kind, 't': it['t'], 'said_at': b,
                                        'text': it['text'], 'bad_time': it['bad_time']})
            dm = [x for x in items if x['kind'] == 'danmaku']
            notes = [x for x in items if x['kind'] != 'danmaku']
            silent = not items
            print(f'[{hms(t)}–{hms(b)}] {usage["secs"]}s  弹幕 {len(dm)} 笔记 {len(notes)}' + ('  （安静）' if silent else ''), flush=True)
            write_json(SESSIONS / cid / f'{sid}.json', ses)
            t = b
        end_msg = (f"【这一段放完了，停在 {hms(c['end'])}】如果你愿意，回顾一下目前看到的这部分，留下你自己的评价——"
                   "长短随你。想打分的话，最后单独一行写「评分：x/5」（可以带半星）。不想写也可以只说一句。")
        reply, usage = fs.send(end_msg)
        turns.write(json.dumps({'range': ['end'], 'input': end_msg, 'output': reply, 'usage': usage}, ensure_ascii=False) + '\n')
        m = re.search(r'评分[:：]\s*([\d.]+)\s*/\s*5', reply)
        ses['rating'] = float(m.group(1)) if m else None
        review = re.sub(r'\n?评分[:：].*$', '', reply).strip()
        ses['messages'].append({'sender': 'fable', 'kind': 'review', 't': c['end'], 'said_at': c['end'], 'text': review})
        ses['usage'].append(usage)
    finally:
        ses['ended'] = time.strftime('%Y-%m-%d %H:%M:%S')
        write_json(SESSIONS / cid / f'{sid}.json', ses)
        fs.close()
        turns.close()
    print('done', sid, 'rating', ses['rating'])


if __name__ == '__main__':
    main()

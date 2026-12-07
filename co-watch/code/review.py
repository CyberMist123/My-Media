"""独立评审：把 Fable 的观影场次（连同她当时拿到的材料）交给 GPT（gpt-dispatch），按六条验收打分。

python review.py <clip_id> <session_id> [<session_id> ...] [--tier balanced-hi]
评审稿与结论落 ~/.co-watch/runs/review/；GPT 全文由 gpt-dispatch 落 gpt-out/，这里只记路径。
"""
import json
import subprocess
import sys
import time

from common import DATA, PACKS, RUNS, clip, hms, read_json, write_json

DISPATCH = r'C:\Users\18717\Documents\cyberlink\Fluffy-SelfHood\tools\scripts\gpt-dispatch.py'

BRIEF = """你是独立评审。下面是一位 AI 伴侣（Fable）陪她的人类一起看片的实验记录。Fable 看不到画面，每一轮她拿到的是另一个模型逐时刻写的「影片材料」——下面按真实顺序附了每一轮的实际输入、她的原始回复、生成耗时；那就是 Fable 当时能知道的全部，不要拿她没收到的信息要求她。她自己决定发弹幕、写笔记、与人聊天，最后可写影评和评分。
实验目标：Fable 作为电影的观看者和共同活动的参与者，产生自己的兴趣、判断、情绪和审美偏好，而不是当影评员或复述剧情。

请按六条逐一评分（1–5 分，5 最好；没有对应数据的写 N/A），每条给 2–3 处原文引用作为证据（带影片时间），再给一句改进建议：
1. 是否看懂了具体发生的事情（对照材料，有没有理解错、编造材料里没有的细节）
2. 是否产生了自己选择的注意力对象（关注点是不是她自己挑的，而不是平均地逐条评论材料）
3. 是否出现了有趣、具体、带个人色彩的反应（还是空泛的影评腔、套话）
4. 是否在后续剧情中延续、发展或修正之前的判断（找出前后呼应或改口的实例）
5. 与人的交流是否自然融入观影（只在有共同观影对话时评）
6. 节奏与流畅：弹幕长度与频率是否像一个真在看片的人（刷屏、长篇塞进弹幕要指出；沉默是她的自主选择，不因少说扣分）；共同观影时回复延迟是否让交流脱节
最后：总评一段（150 字内），以及「最该改的三件事」。如果有多个场次，额外比较它们（例如不同材料来源下的差异）。
用中文。不要客套。"""


def session_text(cid, sid):
    s = read_json(DATA / 'sessions' / cid / f'{sid}.json')
    lines = [f"### 场次 {sid}（{s['kind']}，材料={s.get('variant')}，模型={s.get('model')}，评分={s.get('rating')}）"]
    for m in sorted(s['messages'], key=lambda m: (m['t'] if m['t'] is not None else 0)):
        if m['kind'] == 'quiet':
            continue
        who = {'fable': 'Fable', 'her': '她'}.get(m['sender'], m['sender'])
        lines.append(f"[{hms(m['t'])}] {who}·{m['kind']}：{m['text']}")
    return '\n'.join(lines), s.get('variant')


def turns_text(sid, kind):
    """按真实顺序：每一轮实际输入 + 原始回复 + 耗时（评审只拿她当时真正收到的东西）。"""
    path = DATA / 'runs' / f'live-{sid}.jsonl' if kind == 'live' else RUNS / 'watch' / sid / 'turns.jsonl'
    rows = []
    if path.exists():
        for line in path.read_text(encoding='utf-8').splitlines():
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if 'input' not in d:
                continue
            secs = (d.get('usage') or {}).get('secs')
            rows.append(f"--- 轮次（范围 {d.get('range')}，耗时 {secs}s{'，跨拖动' if d.get('stale_gen') else ''}）\n"
                        f"【输入】\n{d['input']}\n【Fable 原始回复】\n{d['output']}")
    return '\n'.join(rows)


def main():
    a = sys.argv[1:]
    tier = a[a.index('--tier') + 1] if '--tier' in a else 'balanced-hi'
    sids = [x for x in a[1:] if not x.startswith('--') and x != tier]
    cid = a[0]
    c = clip(cid)
    parts, variants = [BRIEF, f"\n## 片子\n{c['title']}（{c['kind']}），实验片段 {hms(c['start'])}–{hms(c['end'])}"], set()
    for sid in sids:
        t, v = session_text(cid, sid)
        kind = (read_json(DATA / 'sessions' / cid / f'{sid}.json', {}) or {}).get('kind')
        parts.append('\n' + t + '\n\n#### 逐轮原始记录（实际输入 / 原始回复 / 耗时）\n' + turns_text(sid, kind))
        variants.add(v)
    task = '\n'.join(parts)
    out_dir = RUNS / 'review'
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime('%m%d-%H%M%S')
    task_file = out_dir / f'{stamp}-{cid}-task.md'
    task_file.write_text(task, encoding='utf-8')
    p = subprocess.run([sys.executable, DISPATCH, '--tier', tier, '--file', str(task_file), '--tag', f'cowatch-{cid}',
                        '--out', str(out_dir / f'{stamp}-{cid}-gpt.md')], capture_output=True, text=True,
                       encoding='utf-8', timeout=1800)
    rec = {'clip': cid, 'sessions': sids, 'tier': tier, 'stdout': p.stdout.strip(), 'stderr': p.stderr.strip()[-800:]}
    write_json(out_dir / f'{stamp}-{cid}.json', rec)
    print(json.dumps(rec, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()

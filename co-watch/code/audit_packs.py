"""感知方式对比：每个观影包的统计 + 盲审准确率。

python audit_packs.py <clip_id> [--audit] [--per 8]
统计：条数、每分钟密度、各类型占比、非台词观察占比、耗时与额度。
--audit：每 2 分钟一段，从各变体里各抽 per 条非台词观察，打乱、去掉来源，交给反重力上的 Gemini（看原视频连声音）逐条判
  对 / 部分对 / 错 / 无法判断。结果落 ~/.co-watch/runs/audit/<clip>.json
"""
import json
import random
import subprocess
import sys
from collections import Counter

from common import CLIPS, LAB, PACKS, RUNS, clip, hms, read_json, write_json

VARIANTS = ['subs', 'frames-api', 'video-api', 'video-api-rich', 'frames-agy', 'video-agy', 'video-agy-rich-cine',
            'video-api-rich-cine', 'frames-agy-v2', 'video-agy-cine-v2', 'video-api-cine-v2',
            'video-api-cine-v2-3.1-flash-lite', 'video-api-cine-v2-3.5-flash-lite',
            'video-agy-cine-v2-4-hydrogen-low']
AUDIT_MODEL = 'gemini-4-neon-medium'


def stats(cid):
    c = clip(cid)
    mins = (c['end'] - c['start']) / 60
    out = {}
    for v in VARIANTS:
        p = read_json(PACKS / cid / f'{v}.json')
        if not p:
            continue
        es = p['entries']
        types = Counter(e['type'] for e in es)
        ch = p.get('chunks', [])
        out[v] = {
            'entries': len(es), 'per_min': round(len(es) / mins, 1),
            'non_dialogue_share': round(1 - types.get('dialogue', 0) / max(1, len(es)), 2),
            'types': dict(types.most_common()),
            'secs_total': round(sum(x.get('secs', 0) for x in ch), 1),
            'secs_per_chunk': round(sum(x.get('secs', 0) for x in ch) / max(1, len(ch)), 1),
            'in_tokens': sum(x.get('in', 0) for x in ch), 'out_tokens': sum(x.get('out', 0) for x in ch),
            'usd': round(sum(x.get('usd', 0) for x in ch), 4),
            'failed_chunks': sum(1 for x in ch if not x.get('ok')),
        }
    return out


AUDIT_PROMPT = """附件是一段影片视频（含声音），对应影片时间 {a}–{b}；视频内 0 秒 = 影片 {a}。
下面是几条别人写的观察记录（时间是影片时间）。请你亲自看、听这段视频，逐条判断它是否属实：
- 对：内容与时间都基本对得上
- 部分：大体对，但有细节错（人物、动作细节、时间偏差超过 3 秒等）
- 错：视频里没有这件事，或明显相反
- 无法判断：视频里看不清/听不清

只看事实对不对，不评价写得好不好。输出 JSON：{{"verdicts":[{{"id":编号,"verdict":"对|部分|错|无法判断","why":"一句话"}}]}}

{items}

附件：{path}（直接查看这个文件，不要运行命令、不要写文件）
"""


def audit(cid, per=8, seed=7):
    c = clip(cid)
    rnd = random.Random(seed)
    packs = {v: read_json(PACKS / cid / f'{v}.json') for v in VARIANTS if v != 'subs'}
    packs = {k: v for k, v in packs.items() if v}
    results = []
    t = c['start']
    while t < c['end']:
        dur = min(LAB['chunk_sec'], c['end'] - t)
        items = []
        for v, p in packs.items():
            pool = [e for e in p['entries'] if t <= e['t'] < t + dur and e['type'] != 'dialogue']
            for e in rnd.sample(pool, min(per, len(pool))):
                items.append({'variant': v, **e})
        rnd.shuffle(items)
        for i, it in enumerate(items):
            it['id'] = i
        listing = '\n'.join(f"{it['id']}. [{hms(it['t'])}] {it['type']}" + (f" · {it['who']}" if it.get('who') else '')
                            + f"：{it['text']}" for it in items)
        path = CLIPS / cid / f'v_{int(t)}.mp4'
        prompt = AUDIT_PROMPT.format(a=hms(t), b=hms(t + dur), items=listing, path=path)
        p = subprocess.run(['agy', '-p', prompt, '--model', AUDIT_MODEL, '--add-dir', str(path.parent), '--mode', 'plan',
                            '--output-format', 'json', '--disable-slash-commands'],
                           capture_output=True, text=True, encoding='utf-8', timeout=900)
        try:
            resp = json.loads(p.stdout).get('response', '')
            vs = json.loads(resp[resp.find('{'):resp.rfind('}') + 1])['verdicts']
        except Exception as e:  # noqa: BLE001
            print('audit chunk failed', t, e, p.stdout[:300], flush=True)
            vs = []
        by = {v['id']: v for v in vs}
        for it in items:
            it['verdict'] = by.get(it['id'], {}).get('verdict', '缺')
            it['why'] = by.get(it['id'], {}).get('why', '')
        results += items
        print('audited', hms(t), len(items), flush=True)
        t += dur
    summary = {}
    for v in packs:
        cnt = Counter(it['verdict'] for it in results if it['variant'] == v)
        judged = sum(cnt[k] for k in ('对', '部分', '错'))
        summary[v] = {'counts': dict(cnt), 'accuracy': round((cnt['对'] + 0.5 * cnt['部分']) / judged, 2) if judged else None,
                      'wrong_rate': round(cnt['错'] / judged, 2) if judged else None}
    return {'summary': summary, 'items': results}


if __name__ == '__main__':
    a = sys.argv[1:]
    cid = a[0]
    out = {'clip': cid, 'stats': stats(cid)}
    if '--audit' in a:
        out['audit'] = audit(cid, int(a[a.index('--per') + 1]) if '--per' in a else 8)
    write_json(RUNS / 'audit' / f'{cid}.json', out)
    print(json.dumps({'stats': out['stats'], 'audit': out.get('audit', {}).get('summary')}, ensure_ascii=False, indent=1))

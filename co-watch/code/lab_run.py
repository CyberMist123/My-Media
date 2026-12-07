"""reset 后一条命令跑完 Fable 本人的实验：6 场独立观影 → 2 场模拟共同观影 → GPT 独立评审。

python lab_run.py [--model claude-fable-5] [--only solo|live|review]
- 独立观影：两段 × {纯字幕 subs, 拼图 frames-agy, 视频+镜头语言 video-agy-rich-cine}，三场并行一批。
- 共同观影：自己起一个用该模型的 server.py（占 8791，先停掉别的），按 simulate_live.py 的剧本 1 倍速各放一遍。
- 评审：每段一份，把该段全部 Fable 场次交 GPT（balanced-hi）。
每轮发之前 fable.py 都查 Fable 周池，≥97% 自动停（FABLE_POOL_STOP 可调）。
"""
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from common import DATA, HERE, read_json

PY = sys.executable
SOLO = ['subs', 'frames-agy-v2', 'video-agy-cine-v2']
CLIPS = ['ym', 'afall']


def sh(args, log):
    with open(log, 'a', encoding='utf-8') as f:
        f.write(f'\n$ {" ".join(args)}\n')
        f.flush()
        return subprocess.run(args, cwd=HERE, stdout=f, stderr=subprocess.STDOUT).returncode


def main():
    a = sys.argv[1:]
    model = a[a.index('--model') + 1] if '--model' in a else 'claude-fable-5'
    only = a[a.index('--only') + 1] if '--only' in a else None
    log = DATA / 'runs' / f"lab-{time.strftime('%m%d-%H%M%S')}.log"
    print('log ->', log, flush=True)
    before = {c: {p.name for p in (DATA / 'sessions' / c).glob('*.json')} for c in CLIPS}

    if only in (None, 'solo'):
        jobs = [(c, v) for c in CLIPS for v in SOLO]
        with ThreadPoolExecutor(3) as ex:
            list(ex.map(lambda cv: sh([PY, 'watch.py', cv[0], cv[1], '--model', model], log), jobs))
        print('solo done', flush=True)

    if only in (None, 'live'):
        env_cmd = [PY, 'server.py']
        import os
        env = dict(os.environ, CO_WATCH_MODEL=model)
        srv = subprocess.Popen(env_cmd, cwd=HERE, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(3)
        try:
            for c in CLIPS:
                sh([PY, 'simulate_live.py', c], log)
        finally:
            srv.terminate()
        print('live done', flush=True)

    if only in (None, 'review'):
        for c in CLIPS:
            new = sorted(p.stem for p in (DATA / 'sessions' / c).glob('*.json')
                         if p.name not in before[c] or only == 'review')
            new = [s for s in new if (read_json(DATA / 'sessions' / c / f'{s}.json', {}) or {}).get('model') == model]
            if new:
                sh([PY, 'review.py', c, *new], log)
        print('review done', flush=True)


if __name__ == '__main__':
    main()

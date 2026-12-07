"""把硬字幕 OCR 成时间轴字幕（《是，大臣》这种字幕烧在画面里的片子用）。

用法（rapidocr 只在 3.12 下有轮子）：
  uv run --python 3.12 --with rapidocr_onnxruntime python ocr_subs.py <视频> <开始秒> <结束秒> <输出.json> [--fps 2] [--crop 0.22]
输出：[{"t0":秒,"t1":秒,"text":"中文 / English"}]，时间是影片绝对时间。
"""
import difflib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from rapidocr_onnxruntime import RapidOCR


def main():
    src, t0, t1, out = sys.argv[1], float(sys.argv[2]), float(sys.argv[3]), Path(sys.argv[4])
    fps = float(sys.argv[sys.argv.index('--fps') + 1]) if '--fps' in sys.argv else 2.0
    crop = float(sys.argv[sys.argv.index('--crop') + 1]) if '--crop' in sys.argv else 0.22
    ocr = RapidOCR()
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(['ffmpeg', '-v', 'error', '-ss', str(t0), '-t', str(t1 - t0), '-i', src,
                        '-vf', f'fps={fps},crop=iw:ih*{crop}:0:ih*(1-{crop})', f'{tmp}/%05d.png'], check=True)
        frames = sorted(Path(tmp).glob('*.png'))
        cues, cur = [], None
        for i, f in enumerate(frames):
            t = t0 + i / fps
            res, _ = ocr(str(f))
            lines = sorted([(box[0][1], txt) for box, txt, score in (res or []) if score > 0.6])
            text = ' / '.join(x for _, x in lines).strip()
            if cur and text and difflib.SequenceMatcher(None, cur['text'], text).ratio() > 0.8:
                cur['t1'] = t + 1 / fps
                if len(text) > len(cur['text']):
                    cur['text'] = text
                continue
            if cur:
                cues.append(cur)
                cur = None
            if text:
                cur = {'t0': round(t, 2), 't1': round(t + 1 / fps, 2), 'text': text}
            if i % 100 == 0:
                print(f'{i}/{len(frames)}', file=sys.stderr, flush=True)
        if cur:
            cues.append(cur)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(cues, ensure_ascii=False, indent=1), encoding='utf-8')
    print(f'{len(cues)} cues -> {out}')


if __name__ == '__main__':
    main()

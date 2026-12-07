"""切实验片段：每 chunk_sec 一段的低清视频（带单声道音轨）、带时间戳的 3x3 分镜拼图、字幕时间轴。

python prep.py <clip_id>      产物落 ~/.co-watch/clips/<clip_id>/
时间一律用影片绝对时间（秒），这样感知材料、弹幕和 Jellyfin 播放进度是同一根轴。
"""
import re
import subprocess
import sys

from common import CLIPS, LAB, clip, parse_ts, write_json

FONT = 'C\\:/Windows/Fonts/arial.ttf'


def chunks(c):
    step = LAB['chunk_sec']
    t = c['start']
    while t < c['end']:
        yield t, min(step, c['end'] - t)
        t += step


def srt_cues(path, t0, t1):
    text = open(path, encoding='utf-8-sig').read()
    out = []
    for block in re.split(r'\n\s*\n', text):
        lines = [x.strip() for x in block.strip().splitlines()]
        if len(lines) < 3 or '-->' not in lines[1]:
            continue
        a, b = [parse_ts(x) for x in lines[1].split('-->')]
        if b < t0 or a > t1:
            continue
        body = ' / '.join(re.sub(r'<[^>]+>', '', x) for x in lines[2:] if x)
        out.append({'t0': round(a, 2), 't1': round(b, 2), 'text': body})
    return out


def ass_cues(path, t0, t1):
    out = []
    for line in open(path, encoding='utf-8-sig', errors='replace'):
        if not line.startswith('Dialogue:'):
            continue
        parts = line.split(',', 9)
        if len(parts) < 10:
            continue
        a, b = parse_ts(parts[1]), parse_ts(parts[2])
        if b < t0 or a > t1:
            continue
        text = re.sub(r'\{[^}]*\}', '', parts[9]).replace('\\N', ' / ').replace('\\n', ' / ').strip()
        if text:
            out.append({'t0': round(a, 2), 't1': round(b, 2), 'text': text})
    # 同一时刻的中英两行合成一条
    merged = []
    for c in sorted(out, key=lambda x: x['t0']):
        if merged and abs(merged[-1]['t0'] - c['t0']) < 0.05 and c['text'] not in merged[-1]['text']:
            merged[-1]['text'] += ' / ' + c['text']
        else:
            merged.append(c)
    return merged


def main(cid):
    c = clip(cid)
    d = CLIPS / cid
    d.mkdir(parents=True, exist_ok=True)
    for t, dur in chunks(c):
        v = d / f'v_{int(t)}.mp4'
        if not v.exists():
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', str(t), '-t', str(dur), '-i', c['src'],
                            '-map', '0:v:0', '-map', '0:a:0', '-vf', 'scale=640:-2', '-c:v', 'libx264',
                            '-preset', 'veryfast', '-crf', '30', '-ac', '1', '-ar', '22050', '-c:a', 'aac',
                            '-b:a', '48k', str(v)], check=True)
        if not list(d.glob(f'f_{int(t)}_*.jpg')):
            # 每 2 秒一帧，9 帧拼一张；左上角烧影片绝对时间，供模型对时
            vf = (f"fps=1/2,scale=426:-2,drawtext=fontfile='{FONT}':text='%{{pts\\:hms\\:{t}}}':"
                  "x=6:y=6:fontsize=20:fontcolor=yellow:box=1:boxcolor=black@0.6,tile=3x3")
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', str(t), '-t', str(dur), '-i', c['src'],
                            '-vf', vf, '-q:v', '4', str(d / f'f_{int(t)}_%02d.jpg')], check=True)
        print('chunk', t, dur, flush=True)
    if c['subs']['type'] == 'srt':
        write_json(d / 'subs.json', srt_cues(c['subs']['path'], c['start'], c['end']))
    elif c['subs']['type'] == 'ass':
        write_json(d / 'subs.json', ass_cues(c['subs']['path'], c['start'], c['end']))
    print('done', d)


if __name__ == '__main__':
    main(sys.argv[1])

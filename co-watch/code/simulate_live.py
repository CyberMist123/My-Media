"""模拟一场共同观影（可复现、可评审）：按 1 倍速往共影服务报进度，按剧本在指定时刻插她的话。

python simulate_live.py <clip_id> [--speed 1]
服务须已在跑（server.py，反应模型取它的 CO_WATCH_MODEL）。剧本在下面 SCRIPTS；真人体验请直接在 Jellyfin 里点「一起看」。
"""
import json
import sys
import time
import urllib.request

from common import clip, hms, jellyfin

BASE = 'http://127.0.0.1:8791'
# (影片秒, 她说的话)——故意混了吐槽、提问、邀请注意细节、表态，看 Fable 会不会接、会不会改变之后的注意力
SCRIPTS = {
    'ym': [(95, '这个哈克也太急着等电话了吧哈哈'),
           (250, '你注意他老婆的表情，她好像一直在看他笑话'),
           (420, '我没太看懂，这群人到底在争什么'),
           (560, '你现在最喜欢谁？')],
    'afall': [(5300, '她吃面的样子好冷静'),
              (5450, '你注意他的手，他一直在比划'),
              (5640, '你站哪边？'),
              (5800, '这段你最难受的是哪里')],
}


def post(path, body):
    r = urllib.request.Request(BASE + path, data=json.dumps(body, ensure_ascii=False).encode('utf-8'),
                               headers={'Content-Type': 'application/json'})
    return json.loads(urllib.request.urlopen(r, timeout=30).read())


def get(path):
    return json.loads(urllib.request.urlopen(BASE + path, timeout=30).read())


def item_of(cid):
    c = clip(cid)
    if c.get('jellyfin_item'):
        return c['jellyfin_item']
    d = jellyfin('/Items?Recursive=true&Fields=Path&IncludeItemTypes=Episode,Movie&searchTerm=' +
                 urllib.request.quote('Minister'))
    for it in d['Items']:
        if it.get('Path', '').lower() == c.get('jellyfin_path', '').lower():
            return it['Id']
    raise SystemExit('Jellyfin 里找不到这个片段对应的条目')


def main():
    cid = sys.argv[1]
    speed = float(sys.argv[sys.argv.index('--speed') + 1]) if '--speed' in sys.argv else 1.0
    c, item = clip(cid), item_of(cid)
    script = list(SCRIPTS[cid])
    r = post('/api/live/start', {'itemId': item})
    print('live', r, flush=True)
    t, seen = float(c['start']), 0
    wall = time.time()
    while t < c['end']:
        post('/api/progress', {'itemId': item, 't': t, 'paused': False})
        while script and script[0][0] <= t:
            at, text = script.pop(0)
            post('/api/chat', {'itemId': item, 't': t, 'text': text})
            print(f'[{hms(t)}] 她：{text}', flush=True)
        ev = get(f'/api/live/events?itemId={item}&since={seen}')
        for m in ev['messages']:
            seen = m['n'] + 1
            if m['sender'] != 'her':
                print(f"[{hms(m['t'])}] {m['sender']}·{m['kind']}：{m['text']}", flush=True)
        time.sleep(2 / speed)
        t = c['start'] + (time.time() - wall) * speed
    post('/api/progress', {'itemId': item, 't': c['end'], 'paused': True})
    for _ in range(90):                       # 等最后一轮说完
        ev = get(f'/api/live/events?itemId={item}&since={seen}')
        for m in ev['messages']:
            seen = m['n'] + 1
            print(f"[{hms(m['t'])}] {m['sender']}·{m['kind']}：{m['text']}", flush=True)
        if not ev['busy']:
            break
        time.sleep(2)
    print('stop', post('/api/live/stop', {'itemId': item}), flush=True)


if __name__ == '__main__':
    main()

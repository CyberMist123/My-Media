"""共影 MVP 公用：路径、时间格式、实验片段登记、额度账本、Jellyfin 小工具。"""
import json
import os
import re
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = Path(os.environ.get('CO_WATCH_HOME') or (Path.home() / '.co-watch'))
CLIPS = DATA / 'clips'
PACKS = DATA / 'packs'
RUNS = DATA / 'runs'
for _p in (CLIPS, PACKS, RUNS):
    _p.mkdir(parents=True, exist_ok=True)

LAB = json.loads((HERE / 'lab.json').read_text(encoding='utf-8'))


def clip(cid):
    c = dict(LAB['clips'][cid])
    c['id'] = cid
    return c


def hms(sec):
    sec = int(round(sec))
    h, r = divmod(sec, 3600)
    m, s = divmod(r, 60)
    return f'{h}:{m:02d}:{s:02d}' if h else f'{m:02d}:{s:02d}'


def parse_ts(s):
    """'01:27:03,120' / '1:27:03' / '27:03' / '83.5' -> seconds."""
    s = str(s).strip().replace(',', '.')
    if re.fullmatch(r'[\d.]+', s):
        return float(s)
    parts = [float(p) for p in s.split(':')]
    while len(parts) < 3:
        parts.insert(0, 0.0)
    return parts[0] * 3600 + parts[1] * 60 + parts[2]


def write_json(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding='utf-8')
    os.replace(tmp, path)


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return default


# ---------- 付费 API 额度账本（本次实验的有限预算） ----------
# 美元 / 百万 token，取自官方价目页 2026-12-07（3.8 Flash 为年内价，2027-01-01 起翻倍）
PRICES = {
    'gemini-3.8-flash': (0.75, 3.75),
    'gemini-3.5-flash-lite': (0.30, 2.50),
    'gemini-3.1-flash-lite': (0.25, 1.50),
    'gemini-3-flash-preview': (0.50, 3.00),
}
AUDIO_IN = {'gemini-3.1-flash-lite': 0.50, 'gemini-3-flash-preview': 1.00}   # 音频输入单价不同的模型
BUDGET_FILE = DATA / 'budget.json'


def budget():
    return read_json(BUDGET_FILE, {'cap_usd': LAB.get('api_budget_usd', 3.0), 'spent_usd': 0.0, 'calls': []})


def budget_check(estimate_usd=0.0):
    b = budget()
    if b['spent_usd'] + estimate_usd > b['cap_usd']:
        raise RuntimeError(f"实验预算已到顶：已花 ${b['spent_usd']:.4f} / 上限 ${b['cap_usd']:.2f}")
    return b


def budget_charge(model, in_tok, out_tok, note='', audio_tok=0):
    pin, pout = PRICES.get(model, (1.5, 7.5))  # 不认识的模型按贵的算
    pa = AUDIO_IN.get(model, pin)
    cost = (in_tok - audio_tok) / 1e6 * pin + audio_tok / 1e6 * pa + out_tok / 1e6 * pout
    b = budget()
    b['spent_usd'] = round(b['spent_usd'] + cost, 6)
    b['calls'].append({'at': time.strftime('%Y-%m-%d %H:%M:%S'), 'model': model, 'in': in_tok,
                       'out': out_tok, 'usd': round(cost, 6), 'note': note})
    write_json(BUDGET_FILE, b)
    return cost


# ---------- Jellyfin ----------
def _jf_env():
    env = {}
    for line in Path(r'D:\My Media\.env').read_text(encoding='utf-8').splitlines():
        k, sep, v = line.partition('=')
        if sep and not k.startswith('#'):
            env[k.strip()] = v.strip()
    return env.get('JELLYFIN_URL', 'http://127.0.0.1:8096'), env['JELLYFIN_API_KEY']


def jellyfin(path, method='GET', body=None):
    base, key = _jf_env()
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method, headers={
        'Authorization': f'MediaBrowser Token="{key}"', 'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=20) as r:
        raw = r.read()
    return json.loads(raw) if raw.strip() else None


def clip_for_item(item_id):
    for cid, c in LAB['clips'].items():
        if c.get('jellyfin_item') == item_id:
            return cid
    return None

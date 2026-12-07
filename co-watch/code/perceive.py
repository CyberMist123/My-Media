"""感知层：把影片切段交给 Gemini，产出带时间戳的细粒度观察（不是剧情摘要）。

python perceive.py <clip_id> <mode> <backend> [--model M] [--chunks N]
  mode    : subs（纯字幕，不调模型） | frames（3x3 分镜拼图+字幕） | video（低清视频+音轨+字幕）
  backend : api（经 gemini-hub，按实验预算记账） | agy（反重力订阅额度） | gemini（Gemini CLI，见卡：个人登录已被官方停用）
产物：~/.co-watch/packs/<clip>/<mode>-<backend>.json（观影包），原始输入输出与计时落 ~/.co-watch/runs/perceive/
"""
import base64
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from common import CLIPS, LAB, PACKS, RUNS, budget_charge, budget_check, clip, hms, parse_ts, read_json, write_json

DEFAULT_MODEL = {'api': 'gemini-3.8-flash', 'agy': 'gemini-4-neon-low'}
HUB = 'http://127.0.0.1:18765/v1beta/models/{model}:streamGenerateContent?alt=sse'
TYPES = ['dialogue', 'action', 'expression', 'gaze', 'proximity', 'shot', 'scene', 'music', 'sound',
         'silence', 'text']

SCHEMA = {
    'type': 'object',
    'properties': {
        'entries': {'type': 'array', 'items': {'type': 'object', 'properties': {
            't': {'type': 'string'}, 'end': {'type': 'string'},
            'type': {'type': 'string', 'enum': TYPES},
            'who': {'type': 'string'}, 'text': {'type': 'string'}},
            'required': ['t', 'type', 'text']}},
        'roster': {'type': 'array', 'items': {'type': 'object', 'properties': {
            'label': {'type': 'string'}, 'look': {'type': 'string'}}, 'required': ['label', 'look']}},
    },
    'required': ['entries', 'roster'],
}

PROMPT = """你是一部影片的「眼睛和耳朵」。另一位观众之后会按顺序读你的记录来看这部片，她要自己产生兴趣、判断和情绪——所以你只负责把这段里能直接看到、听到的东西尽量具体、细密地记下来，不替她下结论。

片名：{title}
这一段：影片 {a} – {b}（{span}）
{timing}

逐时刻记录，大约每 2–4 秒至少一条，同一时刻可以有多条。type 用这些：
- dialogue：谁说的、原话（外语保留原文，后面括号附中文）、语气/音量/语速/停顿（如「声音压低」「抢话」「说到一半停住」）
- action：手、身体、走位、拿起放下什么
- expression：脸上具体的变化（嘴角、眉、眼眶、下巴、吞咽、视线下垂…），写看得见的样子，不要只写情绪标签；实在要说，写成「看上去像…」
- gaze：谁在看谁/看哪里、对视还是避开、看了多久
- proximity：两人之间的距离、朝向、有无触碰、谁靠近谁后退
- shot：景别、机位、运镜、构图、焦点、剪辑节奏（如「从中景切到她的特写，手持轻晃」）
- scene：地点或时间的变化、光线
- music / sound / silence：配乐的有无和性质、环境声、动作声、明显的沉默有多长
- text：画面里出现的文字

规矩：
1. 只写有证据的。看不清、听不清、拿不准就照实写（「可能是…」「看不清他手里是什么」），保留歧义，不要替它选一个解释。
2. 不写剧情摘要，不评价人物，不判断两人关系或谁对谁错，不解读这段的意义或象征。
3. 人物：画面或对白里叫出了名字才用名字，否则用稳定的外观称呼（如「金发女人」「戴眼镜的男人」）。下面是前几段已用过的称呼，沿用：
{roster}
4. 下面是这一段的字幕，台词以它为准对时；字幕没有、但你听到/看到的话也要记。字幕有翻译错误时以原声为准并注明。
{subs}

{rich}
输出 JSON：{{"entries":[{{"t":时间,"end":结束时间(可省),"type":类型,"who":人物(可省),"text":内容}}...], "roster":[{{"label":称呼,"look":外观要点}}...]}}
"""


def subs_for(c, t0, t1):
    cues = read_json(CLIPS / c['id'] / 'subs.json', [])
    rows = [f"[{hms(x['t0'])}] {x['text']}" for x in cues if x['t1'] >= t0 and x['t0'] <= t1]
    return '\n'.join(rows) or '（这一段没有字幕）'


def chunk_starts(c):
    t, step = c['start'], LAB['chunk_sec']
    while t < c['end']:
        yield t, min(step, c['end'] - t)
        t += step


RICH = """5. 密度要求（重要）：台词只是一部分。每个 10 秒窗口里，只要画面上有人脸，至少写一条 expression 和一条 gaze；
   两人同框时写 proximity（距离、朝向、谁动了）；每次切镜写 shot；说话者以外的人在听时的反应（脸、手、身体）也要写；
   配乐进出、环境声、超过 2 秒的停顿写 music/sound/silence。宁可多写具体细节，不要合并成概括句。
"""

CINE = """6. 镜头语言（按镜头写，不按秒写）：每次切镜时写一条 shot，把这个镜头看得见的拍法写全——
   景别与机位（俯仰、正侧、过肩）；构图（人在画面哪一侧、前景遮挡、门框窗框这类框中框、留白、两人同框还是被剪成各自的单人镜头）；
   光（光源方向、明暗对比、谁的脸在暗处、色温冷暖、光线有没有变化）；焦点（谁实谁虚、焦点有没有转移）；
   运镜（推拉摇移、手持晃动、固定不动）；剪辑（正反打的快慢、长时间不切、跳切）。镜头里没变的就别重复写。
   声音设计并入 music/sound/silence：配乐何时进何时出、环境声的变化、静默多长。
   只写看得见听得见的样子，不写它「象征」「暗示」「营造了什么氛围」——那是观众自己的事。
"""


PROMPT_V2 = """你负责记录这一段影片中实际可见、可听的内容，供另一位观众按时间顺序观看。
你的任务是提供具体感知，不替观众选择立场、理解人物或解释作品。

【输入范围与时钟】
这一段对应影片 {a}–{b}，长度 {span}。
{timing}
只记录附件包含的这一段，不调用作品知识补全。
t 与 end 必须使用上述同一种时钟；end 是这条记录最后一个细节实际发生的时刻。
一条包含先后动作、整句对白或持续变化的记录必须填写 end。
不要把后面才发生的动作、才听全的句子或才确认的身份放进更早的记录。

【证据边界】
1. 每条 text 以来源开头：[画面]、[原声]、[字幕]。同一事件有多个来源时可写 [原声+画面]，但只有你确实获得这些来源时才能使用。
2. 写看见、听见的具体样子。例如「嘴角一侧抬起，停了约一秒后呼气」，不要改写成「不屑、讽刺、释然」。
   不写动机、关系结论、谁对谁错、象征、暗示、主题或观众应有的感受。对白中的人物判断照录，并明确它是人物说的话。
3. 看不清就写看不清，听不清就保留缺口。不从随后拿着的物品倒推此前拿起的动作；不把两张静态画面之间可能发生的动作写成已经看见。
4. 每条围绕一个事件或一次连续变化。对白按可定位的短语或短句拆分，保留打断、重叠、未说完、画外起声。不用一个起始时间承载后面十几秒的多个新事件。

【人物】
使用稳定人物编号 P1、P2……，并附简短外观。此前编号：
{roster}
只有本段画面文字或对白明确提供名字，且能确认对应人物时，才另写一条带时间的 text 或 dialogue，记录「编号—名字」的对应和来源；此前各条仍使用编号，不回填名字。
名字出现但无法对应到人时，只记录出现了该名字。不要凭片名、演员外貌或作品常识识别人名。

【记录内容】type 可用：
dialogue：原话；外语保留原文并附中文。标明说话者是否确定、是否画外；语气写可听的音高、音量、重音、停顿。
action：身体、手、物品、走位的实际变化。
expression：眉、眼、嘴、下巴等实际可见变化。
gaze：视线朝向；没有足够证据时不要确定在看谁。
proximity：相对位置、朝向、靠近、后退、接触；不猜精确米数。
shot：实际可见的景别、构图、机位、焦点、运动、切镜。
scene：地点、光线或画面环境变化；不要直接命名为回忆、幻想或真相。
music / sound / silence：实际听见的声音、进入退出、停顿；沉默要说明是无人说话还是所有声音停止。
text：画面上确实可读的文字；与外部字幕分开。

【连续性与密度】
按时间顺序记录。每约十秒检查一次：对白、听者反应、动作、视线、空间、声音是否有遗漏。
这是检查步骤，不是产出配额；没有可辨变化的类别不必硬写。发生了变化就具体记录；没有变化就不换词重复。
不要用剧情概括句替代连续事件，也不要把每条记录扩成面面俱到的描述。
{extra}
【参考字幕】
下面字幕只作为待核对的辅助输入，可能有 OCR 错误、误译或时间偏移。时间已换成和你输出相同的时钟。
{subs}
{audio_rule}

输出 JSON，不附前言：{{"entries":[{{"t":"时间","end":"结束时间","type":"类型","who":"人物编号或空字符串","text":"[来源] 具体记录"}}],
"roster":[{{"label":"P1","look":"用于继续识别的外观；不写心理、关系或未经确认的名字"}}]}}
"""

AUDIO_YES = """有音轨时：以可辨原声确定实际说了什么、何时说；字幕与原声冲突时保留两者差异和不确定性，不强行拼成一句。
连续多句明显对不上时，注明「参考字幕可能错位」，不要跟随字幕移动画面事件。"""
AUDIO_NO = """没有音轨：对白只能作为 [字幕] 记录。不能从标点、嘴型或剧情推断音量、语气、音乐、铃声、笑声和沉默。"""

FRAMES_V2 = """【静态采样】你收到的是每两秒采样的静态画面。可以描述每格实际看见的姿态与前后差异；
不能确定两格之间动作何时开始、持续多久、是否还有其他动作。镜头差异只能定位为「在这两个采样时刻之间发生」，不能伪造精确切镜时刻。嘴张开不等于正在说话。
"""

CINE_V2 = """【镜头细节】镜头发生变化时，记录能清楚辨认的拍法：人物在画面的位置、景别、前景遮挡、光线（方向、明暗、谁在暗处、冷暖）、焦点（谁实谁虚、是否转移）、机位和运动、剪辑节奏。
只写这一镜新增或改变的部分；看不清的项目省略。不要解释这种拍法表达什么、象征什么或令观众产生什么感受。
"""


def subs_rel(c, t0, t1, relative):
    cues = read_json(CLIPS / c['id'] / 'subs.json', [])
    rows = []
    for x in cues:
        if x['t1'] >= t0 and x['t0'] <= t1:
            if relative:
                rows.append(f"[{max(0, x['t0'] - t0):.1f}–{max(0, x['t1'] - t0):.1f}] {x['text']}")
            else:
                rows.append(f"[{hms(x['t0'])}–{hms(x['t1'])}] {x['text']}")
    return '\n'.join(rows) or '（这一段没有字幕）'


def build_prompt(c, mode, t0, dur, roster, rich=False, cine=False, v1=False):
    if v1:
        return build_prompt_v1(c, mode, t0, dur, roster, rich, cine)
    if mode == 'video':
        timing = (f'附件是这一段的低清视频（含原声）。视频内 0 秒 = 影片 {hms(t0)}。'
                  '「t」「end」填视频内的秒数（数字字符串，如 "37.5"），范围 0–' + f'{dur:.0f}。')
    else:
        timing = ('附件是这一段的分镜拼图：每 2 秒一帧，9 帧一张，从左到右、从上到下；每格左上角黄字是影片时间。'
                  f'「t」「end」填影片时间（如 "01:27:14"），范围 {hms(t0)}–{hms(t0 + dur)}。')
    ro = '\n'.join(f"- {r['label']}：{r['look']}" for r in roster) or '（还没有）'
    extra = (FRAMES_V2 if mode == 'frames' else '') + (CINE_V2 if cine else '')
    return PROMPT_V2.format(a=hms(t0), b=hms(t0 + dur), span=f'{int(dur)} 秒', timing=timing, roster=ro,
                            extra=extra, subs=subs_rel(c, t0, t0 + dur, mode == 'video'),
                            audio_rule=AUDIO_YES if mode == 'video' else AUDIO_NO)


def build_prompt_v1(c, mode, t0, dur, roster, rich=False, cine=False):
    if mode == 'video':
        timing = (f'附件是这一段的低清视频（含原声）。视频内 0 秒 = 影片 {hms(t0)}。'
                  '「t」请填视频内的秒数（数字，如 "37.5"），我会换算。')
    else:
        timing = ('附件是这一段的分镜拼图：每 2 秒一帧，9 帧一张，从左到右、从上到下；每格左上角黄字是影片时间。'
                  '你没有声音，只有画面和字幕。「t」请填影片时间（如 "01:27:14"）。')
    ro = '\n'.join(f"- {r['label']}：{r['look']}" for r in roster) or '（还没有）'
    return PROMPT.format(title=c['title'], a=hms(t0), b=hms(t0 + dur), span=f'{int(dur)} 秒',
                         timing=timing, roster=ro, subs=subs_for(c, t0, t0 + dur),
                         rich=(RICH if rich else '') + (CINE if cine else ''))


def media_files(c, mode, t0):
    d = CLIPS / c['id']
    if mode == 'video':
        return [d / f'v_{int(t0)}.mp4']
    return sorted(d.glob(f'f_{int(t0)}_*.jpg'))


def call_api(prompt, files, model, mode):
    budget_check(0.05)
    parts = [{'text': prompt}]
    for f in files:
        mime = 'video/mp4' if f.suffix == '.mp4' else 'image/jpeg'
        parts.append({'inline_data': {'mime_type': mime, 'data': base64.b64encode(f.read_bytes()).decode()}})
    body = {'contents': [{'role': 'user', 'parts': parts}],
            'generationConfig': {'temperature': 0.3, 'responseMimeType': 'application/json',
                                 'responseSchema': SCHEMA, 'maxOutputTokens': 16000,
                                 'thinkingConfig': {'thinkingLevel': 'low'},
                                 'mediaResolution': 'MEDIA_RESOLUTION_HIGH' if mode == 'frames' else 'MEDIA_RESOLUTION_LOW'}}
    req = urllib.request.Request(HUB.format(model=model), data=json.dumps(body).encode(), method='POST',
                                 headers={'Content-Type': 'application/json', 'X-Gemini-Caller': 'co-watch'})
    text, usage, backend = [], {}, ''
    with urllib.request.urlopen(req, timeout=600) as r:
        backend = r.headers.get('X-Gemini-Hub-Backend', '')
        for line in r:
            line = line.decode('utf-8', 'replace').strip()
            if not line.startswith('data:'):
                continue
            ev = json.loads(line[5:])
            for cand in ev.get('candidates', []):
                for p in cand.get('content', {}).get('parts', []):
                    if 'text' in p and not p.get('thought'):
                        text.append(p['text'])
            usage = ev.get('usageMetadata', usage)
    in_tok = usage.get('promptTokenCount', 0)
    out_tok = usage.get('candidatesTokenCount', 0) + usage.get('thoughtsTokenCount', 0)
    audio_tok = sum(d.get('tokenCount', 0) for d in usage.get('promptTokensDetails', []) if d.get('modality') == 'AUDIO')
    usd = budget_charge(model, in_tok, out_tok, note='perceive', audio_tok=audio_tok)
    return ''.join(text), {'in': in_tok, 'audio_in': audio_tok, 'out': out_tok, 'usd': round(usd, 5), 'backend': backend}


def call_agy(prompt, files, model):
    listing = '\n'.join(str(f) for f in files)
    full = (prompt + '\n\n附件文件（直接查看这些文件，不要运行任何命令、不要写文件）：\n' + listing)
    tmp = RUNS / 'perceive' / 'agy-schema.json'
    write_json(tmp, SCHEMA)
    p = subprocess.run(['agy', '-p', full, '--model', model, '--add-dir', str(files[0].parent), '--mode', 'plan',
                        '--output-format', 'json', '--json-schema', str(tmp), '--disable-slash-commands'],
                       capture_output=True, text=True, encoding='utf-8', timeout=900)
    d = json.loads(p.stdout)
    u = d.get('usage', {})
    return d.get('response', ''), {'in': u.get('input_tokens', 0), 'out': u.get('output_tokens', 0) + u.get('thinking_tokens', 0),
                                   'usd': 0, 'status': d.get('status')}


def parse_entries(raw, mode, t0, dur):
    """-> entries, roster, dropped。越界条目丢掉并计数（不夹紧，夹紧会伪造时间）。"""
    s = raw.strip()
    if s.startswith('```'):
        s = s.split('\n', 1)[1].rsplit('```', 1)[0]
    d, _ = json.JSONDecoder().raw_decode(s[s.find('{'):])   # 只取第一段 JSON（agy 偶尔会回两段）
    out, dropped, seen = [], [], set()
    for e in d.get('entries', []):
        try:
            t = parse_ts(e['t'])
            end = parse_ts(e['end']) if e.get('end') not in (None, '') else None
        except (ValueError, KeyError):
            dropped.append({'why': 'bad time', 'e': e})
            continue
        if mode == 'video':
            t += t0
            end = end + t0 if end is not None else None
        if not (t0 - 0.5 <= t <= t0 + dur + 0.5):
            dropped.append({'why': 'out of chunk', 'e': e})
            continue
        if end is not None and not (t <= end <= t0 + dur + 1):
            end = None   # 结束时间无效：丢掉 end，保留条目
        key = (round(t, 1), e.get('type'), e.get('text', '').strip())
        if key in seen:
            continue
        seen.add(key)
        out.append({'t': round(t, 2), 'end': round(end, 2) if end is not None else None, 'type': e.get('type'),
                    'who': e.get('who', ''), 'text': e.get('text', '')})
    return out, d.get('roster', []), dropped


def gaps(entries, a, b, limit=20):
    """连续超过 limit 秒没有任何条目的空洞（不能当成「影片安静」）。"""
    ts = [a] + sorted(e['t'] for e in entries) + [b]
    return [(round(x, 1), round(y, 1)) for x, y in zip(ts, ts[1:]) if y - x > limit]


def run(cid, mode, backend, model, max_chunks=99, rich=False, cine=False, v1=False):
    c = clip(cid)
    name = ((f'{mode}-{backend}' + ('-rich' if rich else '') + ('-cine' if cine else '') + ('' if v1 else '-v2'))
            if mode != 'subs' else 'subs')
    if mode != 'subs' and model not in DEFAULT_MODEL.values():
        name += '-' + model.replace('gemini-', '')      # 非默认模型单独成包，不覆盖
    log_dir = RUNS / 'perceive' / cid / name
    log_dir.mkdir(parents=True, exist_ok=True)
    pack = {'version': 1 if v1 else 2, 'clip': cid, 'title': c['title'], 'mode': mode, 'backend': backend, 'model': model,
            'rich': rich, 'cine': cine, 'start': c['start'], 'end': c['end'], 'entries': [], 'chunks': []}
    roster = []
    if mode == 'subs':
        for x in read_json(CLIPS / cid / 'subs.json', []):
            pack['entries'].append({'t': x['t0'], 'end': x['t1'], 'type': 'dialogue', 'who': '', 'text': '[字幕] ' + x['text']})
        pack['complete'] = True
        write_json(PACKS / cid / 'subs.json', pack)
        print('subs pack', len(pack['entries']))
        return pack
    planned = list(chunk_starts(c))
    for i, (t0, dur) in enumerate(planned):
        if i >= max_chunks:
            break
        raw = ''
        prompt = build_prompt(c, mode, t0, dur, roster, rich, cine, v1)
        files = media_files(c, mode, t0)
        started = time.time()
        rec = {'chunk': i, 't0': t0, 'dur': dur, 'files': [f.name for f in files]}
        try:
            if backend == 'api':
                raw, usage = call_api(prompt, files, model, mode)
            elif backend == 'agy':
                raw, usage = call_agy(prompt, files, model)
            else:
                raise RuntimeError('Gemini CLI 个人登录已被官方停用（2026-12-07 实测），此路不通')
            rec.update(usage)
            entries, new_roster, dropped = parse_entries(raw, mode, t0, dur)
            roster = new_roster or roster
            pack['entries'] += entries
            rec.update(ok=True, n=len(entries), dropped=len(dropped), gaps=gaps(entries, t0, t0 + dur))
            if dropped:
                write_json(log_dir / f'{i:02d}-dropped.json', dropped)
        except Exception as e:  # noqa: BLE001
            rec.update(ok=False, error=f'{type(e).__name__}: {e}')
        rec['secs'] = round(time.time() - started, 1)
        (log_dir / f'{i:02d}-prompt.txt').write_text(prompt, encoding='utf-8')
        (log_dir / f'{i:02d}-raw.txt').write_text(raw or '', encoding='utf-8')
        pack['chunks'].append(rec)
        print(json.dumps(rec, ensure_ascii=False), flush=True)
    pack['entries'].sort(key=lambda e: e['t'])
    pack['roster'] = roster
    pack['complete'] = len(pack['chunks']) == len(planned) and all(x.get('ok') for x in pack['chunks'])
    write_json(PACKS / cid / f'{name}.json', pack)
    return pack


if __name__ == '__main__':
    a = sys.argv[1:]
    model = a[a.index('--model') + 1] if '--model' in a else DEFAULT_MODEL.get(a[2], '')
    n = int(a[a.index('--chunks') + 1]) if '--chunks' in a else 99
    run(a[0], a[1], a[2], model, n, '--rich' in a, '--cine' in a, '--v1' in a)

/* 共影 MVP：Jellyfin 播放页里的 Fable 弹幕层 + 侧栏。由 JavaScript Injector 里的一行加载器从 127.0.0.1:8791 拉取。
 * 渲染用 weizhenye/Danmaku（MIT，取自 Izumiko/jellyfin-danmaku 内联的那份），场次回放思路照 open-watch-cinema。 */
(function () {
  if (window.__fableCoWatch) return;
  window.__fableCoWatch = true;
  const BASE = 'http://127.0.0.1:8791';
  const FABLE_STYLE = { font: 'bold 25px "Microsoft YaHei",sans-serif', fillStyle: '#ffd27a', strokeStyle: '#000', lineWidth: 3 };
  const PAST_STYLE = { font: '23px "Microsoft YaHei",sans-serif', fillStyle: '#e8c88f', strokeStyle: '#000', lineWidth: 2.5, globalAlpha: 0.8 };
  const HER_STYLE = { font: 'bold 25px "Microsoft YaHei",sans-serif', fillStyle: '#8fd0ff', strokeStyle: '#000', lineWidth: 3 };
  const BILI_STYLE = { font: '22px "Microsoft YaHei",sans-serif', fillStyle: '#ffffff', strokeStyle: '#000', lineWidth: 2, globalAlpha: 0.7 };

  const css = `
  #fcw-pill{position:fixed;top:72px;right:16px;z-index:2147483000;background:rgba(20,18,26,.82);color:#ffd27a;border:1px solid rgba(255,210,122,.45);
    border-radius:18px;padding:6px 14px;font:600 14px "Microsoft YaHei",sans-serif;cursor:pointer;backdrop-filter:blur(6px)}
  #fcw-panel{position:fixed;top:112px;right:16px;bottom:96px;width:360px;z-index:2147483000;display:flex;flex-direction:column;
    background:rgba(14,13,18,.86);color:#eee;border:1px solid rgba(255,255,255,.12);border-radius:12px;backdrop-filter:blur(8px);
    font:14px/1.55 "Microsoft YaHei",sans-serif;overflow:hidden}
  #fcw-panel.hide{display:none}
  #fcw-head{padding:10px 12px;border-bottom:1px solid rgba(255,255,255,.1)}
  #fcw-title{font-weight:600;color:#fff}
  #fcw-status{font-size:12px;color:#aaa;margin-top:2px}
  #fcw-ctrl{display:flex;gap:8px;margin-top:8px;flex-wrap:wrap}
  #fcw-ctrl button{background:#ffd27a;color:#1b1608;border:0;border-radius:14px;padding:4px 12px;font:600 13px inherit;cursor:pointer}
  #fcw-ctrl button.off{background:rgba(255,255,255,.12);color:#ddd}
  #fcw-hist{padding:6px 12px;border-bottom:1px solid rgba(255,255,255,.08);font-size:12px;color:#bbb;max-height:110px;overflow:auto}
  #fcw-hist label{display:block;cursor:pointer;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  #fcw-list{flex:1;overflow:auto;padding:8px 12px}
  .fcw-sec{font-size:12px;color:#888;margin:10px 0 4px}
  .fcw-m{margin:6px 0;padding:6px 8px;border-radius:8px;background:rgba(255,255,255,.05);white-space:pre-wrap;word-break:break-word}
  .fcw-m.fable{border-left:3px solid #ffd27a}
  .fcw-m.her{border-left:3px solid #8fd0ff;background:rgba(143,208,255,.08)}
  .fcw-m.note{background:rgba(255,210,122,.08)}
  .fcw-m.review{background:rgba(255,210,122,.14)}
  .fcw-m.quiet,.fcw-m.system{background:none;color:#777;font-size:12px;padding:2px 8px}
  .fcw-m.past{opacity:.78}
  .fcw-m.lit{outline:1px solid rgba(255,210,122,.6)}
  .fcw-t{color:#ffd27a;font-size:12px;margin-right:6px;cursor:pointer;text-decoration:underline dotted}
  .fcw-k{color:#999;font-size:11px;margin-right:4px}
  #fcw-in{display:flex;gap:6px;padding:8px;border-top:1px solid rgba(255,255,255,.1)}
  #fcw-in input{flex:1;background:rgba(255,255,255,.08);border:1px solid rgba(255,255,255,.15);border-radius:16px;color:#fff;padding:6px 12px;font:14px inherit;outline:none}
  #fcw-mini{position:fixed;right:16px;bottom:96px;z-index:2147483000;display:none}
  #fcw-mini input{width:300px;background:rgba(14,13,18,.8);border:1px solid rgba(255,210,122,.4);border-radius:16px;color:#fff;padding:6px 12px;font:14px "Microsoft YaHei",sans-serif;outline:none}
  .fcw-overlay{position:fixed;pointer-events:none;z-index:2147482000}
  .fcw-m.stale{opacity:.7}
  .fcw-m .fcw-late{color:#888;font-size:11px;margin-left:4px}
  #fcw-all{font-size:12px;color:#bbb;margin-left:auto;cursor:pointer}
  .fcw-locked{color:#777;font-size:12px;margin:4px 0}
  `;

  const st = document.createElement('style');
  st.textContent = css;
  document.head.appendChild(st);

  let cur = null;

  const hms = (s) => {
    s = Math.max(0, Math.round(s));
    const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), x = s % 60;
    return (h ? h + ':' + String(m).padStart(2, '0') : String(m).padStart(2, '0')) + ':' + String(x).padStart(2, '0');
  };
  const parseHms = (t) => t.split(':').reduce((a, b) => a * 60 + Number(b), 0);
  const esc = (s) => String(s).replace(/[&<>]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));
  async function api(path, body) {
    const r = await fetch(BASE + path, body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {});
    const d = await r.json().catch(() => ({}));
    if (!r.ok || d.error) throw new Error(d.error || ('HTTP ' + r.status));
    return d;
  }

  function loadLib() {
    if (window.Danmaku) return Promise.resolve();
    return new Promise((ok, bad) => {
      const s = document.createElement('script');
      s.src = BASE + '/danmaku.min.js';
      s.onload = ok;
      s.onerror = bad;
      document.head.appendChild(s);
    });
  }

  function itemIdOf(video) {
    const m = (video.currentSrc || video.src || '').match(/\/videos\/([0-9a-f]{32})\//i);
    return m ? m[1] : null;
  }
  async function itemIdFallback() {
    try {
      const ss = await window.ApiClient.getSessions({ deviceId: window.ApiClient.deviceId() });
      return ss && ss[0] && ss[0].NowPlayingItem && ss[0].NowPlayingItem.Id;
    } catch (e) { return null; }
  }

  // 影片时间 = video.currentTime + off（转码重启时 video 时间从偏移处重新计）。测不到返回 null，保留原偏移。
  function measureOffset(video) {
    const el = document.querySelector('.osdPositionText');
    const txt = el && el.textContent.trim();
    if (!txt || !/^\d+(:\d+)+$/.test(txt)) return null;
    const off = parseHms(txt) - video.currentTime;
    return Math.abs(off) > 3 ? Math.round(off) : 0;
  }
  const filmT = () => cur.video.currentTime + cur.off;
  const seek = (t) => { cur.video.currentTime = Math.max(0, t - cur.off); };

  // 弹幕层只盖视频实际画面（去掉黑边），下面留四分之一给字幕
  function fit() {
    if (!cur || !cur.overlay) return;
    const v = cur.video, r = v.getBoundingClientRect();
    const vw = v.videoWidth || 16, vh = v.videoHeight || 9;
    const s = Math.min(r.width / vw, r.height / vh), w = vw * s, h = vh * s;
    const box = [r.left + (r.width - w) / 2, r.top + (r.height - h) / 2, w, h * 0.75].map(Math.round);
    if (box.join() === cur.box) return;
    cur.box = box.join();
    Object.assign(cur.overlay.style, { left: box[0] + 'px', top: box[1] + 'px', width: box[2] + 'px', height: box[3] + 'px' });
    cur.dm && cur.dm.resize();
  }

  // 一条消息该在哪个影片时刻出现：独立观影按它指的时刻，一起看按它实际说出的时刻（保留当时的迟到与顺序）
  const replayT = (s, m) => (s.kind === 'live' ? (m.said_at != null ? m.said_at : m.t) : (m.t != null ? m.t : m.said_at));

  function buildDanmaku() {
    if (!cur) return;
    if (cur.dm) cur.dm.destroy();
    const comments = [];
    for (const s of cur.pastSessions) {
      for (const m of s.messages || []) {
        const t = replayT(s, m);
        if (t == null || m.stale || m.bad_time) continue;
        if (m.sender === 'fable' && m.kind === 'danmaku')
          comments.push({ text: m.text.split('\n')[0].slice(0, 80), time: t - cur.off, mode: 'rtl', style: PAST_STYLE });
      }
    }
    if (cur.biliOn) {
      for (const b of cur.bili) comments.push({ text: b.text, time: b.time - cur.off, mode: { 1: 'rtl', 4: 'bottom', 5: 'top' }[b.mode] || 'rtl', style: BILI_STYLE });
    }
    cur.dm = new window.Danmaku({ container: cur.overlay, media: cur.video, comments, engine: 'canvas', speed: 130 });
  }

  function msgHtml(m, past, when) {
    const cls = ['fcw-m', m.sender, m.kind, past ? 'past' : '', m.stale ? 'stale' : ''].join(' ');
    const kind = { danmaku: '弹幕', note: '笔记', review: '影评', chat: '' }[m.kind] || '';
    const who = m.sender === 'her' ? '你' : m.sender === 'fable' ? 'Fable' : '';
    const t = when != null ? `<span class="fcw-t" data-t="${when}">${hms(when)}</span>` : '';
    const late = !past && m.lag ? `<span class="fcw-late">${m.stale ? '迟到 · ' : ''}${m.lag}s</span>` : '';
    return `<div class="${cls}" data-t="${when}">${t}<span class="fcw-k">${who}${kind ? '·' + kind : ''}</span>${esc(m.text)}${late}</div>`;
  }

  // 往期场次只露出播放头之前的部分（防剧透）；「查看整场」才全部展开
  function renderList() {
    if (!cur || !cur.panel) return;
    const L = cur.panel.querySelector('#fcw-list');
    const now = filmT();
    let html = '', unlocked = 0;
    for (const s of cur.pastSessions) {
      const label = s.kind === 'solo' ? 'Fable 独立观影' : '一起看';
      const rating = cur.showAll && s.rating != null ? ' · ' + '★'.repeat(Math.floor(s.rating)) + (s.rating % 1 ? '½' : '') + ' ' + s.rating + '/5' : '';
      html += `<div class="fcw-sec">往期 · ${label} · ${s.started || ''}${rating}</div>`;
      const ms = (s.messages || []).filter((m) => m.kind !== 'quiet' && m.kind !== 'error')
        .map((m) => [replayT(s, m), m]).filter(([t]) => t != null).sort((a, b) => a[0] - b[0]);
      const shown = cur.showAll ? ms : ms.filter(([t]) => t <= now + 0.5);
      unlocked += shown.length;
      html += shown.map(([t, m]) => msgHtml(m, true, t)).join('');
      if (shown.length < ms.length) html += `<div class="fcw-locked">后面还有 ${ms.length - shown.length} 条，放到那里才出现</div>`;
    }
    if (cur.live) {
      html += `<div class="fcw-sec">本场 · 一起看</div>` +
        cur.liveMsgs.filter((m) => m.kind !== 'quiet').map((m) => msgHtml(m, false, m.sender === 'her' ? m.t : (m.said_at != null ? m.said_at : m.t))).join('');
    }
    const atBottom = L.scrollHeight - L.scrollTop - L.clientHeight < 40;
    L.innerHTML = html || '<div class="fcw-sec">还没有记录。点「一起看」开始。</div>';
    if (atBottom || cur.live) L.scrollTop = L.scrollHeight;
    cur.unlocked = unlocked;
  }

  const setStatus = (txt) => { if (cur && cur.panel) cur.panel.querySelector('#fcw-status').textContent = txt; };

  async function loadHistory() {
    const sel = [...cur.panel.querySelectorAll('#fcw-hist input[data-id]:checked')].map((x) => x.dataset.id);
    cur.pastSessions = [];
    for (const id of sel) {
      if (cur.live && cur.live.id === id) continue;
      try { cur.pastSessions.push(await api(`/api/session?itemId=${cur.itemId}&id=${encodeURIComponent(id)}`)); } catch (e) { /* 忽略坏场次 */ }
    }
    cur.biliOn = !!(cur.panel.querySelector('#fcw-bili') || {}).checked;
    if (cur.biliOn && !cur.bili.length) cur.bili = await api(`/api/bili?itemId=${cur.itemId}`).catch(() => []);
    buildDanmaku();
    renderList();
  }

  function renderHist() {
    const H = cur.panel.querySelector('#fcw-hist');
    const rows = cur.state.history.filter((h) => h.count > 0 && !(cur.live && h.id === cur.live.id)).map((h) => {
      const label = (h.kind === 'solo' ? '独立观影' : '一起看') + ' · ' + (h.started || '').slice(5, 16) + ' · ' + (h.variant || '') +
        (h.model && !h.model.startsWith('claude-fable') ? ' · ' + h.model : '');
      const on = h.kind === 'solo' && h.model && h.model.startsWith('claude-fable');
      return `<label><input type="checkbox" data-id="${h.id}" ${on ? 'checked' : ''}> ${esc(label)}</label>`;
    });
    if (cur.state.hasBili) rows.push(`<label><input type="checkbox" id="fcw-bili"> B 站原弹幕</label>`);
    H.innerHTML = rows.join('') || '没有往期场次';
    H.querySelectorAll('input').forEach((x) => x.addEventListener('change', loadHistory));
  }

  // ---- 一起看 ----
  const report = (extra) => cur && cur.live && api('/api/progress', Object.assign({ itemId: cur.itemId, t: filmT(), paused: cur.video.paused, rate: cur.video.playbackRate }, extra || {})).catch(() => {});

  function connectLive(live) {
    cur.live = live;
    cur.liveMsgs = [];
    cur.since = 0;
    cur.queue = [];
    const btn = cur.panel.querySelector('#fcw-live');
    btn.textContent = '结束这场';
    btn.classList.add('off');
    report();
    cur.liveTimers.push(setInterval(() => report(), 2000));
    cur.liveTimers.push(setInterval(pollLive, 1500));
    cur.liveTimers.push(setInterval(drainQueue, 1200));
    renderHist();
    renderList();
  }

  async function startLive() {
    try {
      const r = await api('/api/live/start', { itemId: cur.itemId });
      connectLive({ id: r.id, variant: r.variant });
    } catch (e) { setStatus('开不了：' + e.message); }
  }

  async function stopLive() {
    await api('/api/live/stop', { itemId: cur.itemId }).catch(() => {});
    cur.liveTimers.forEach(clearInterval);
    cur.liveTimers = [];
    cur.live = null;
    const btn = cur.panel.querySelector('#fcw-live');
    btn.textContent = '一起看';
    btn.classList.remove('off');
    cur.state = await api(`/api/state?itemId=${cur.itemId}`).catch(() => cur.state);
    renderHist();
    renderList();
    setStatus('这场已存进往期');
  }

  // Fable 的弹幕排队飘，不一次倒出来；迟到的（stale）只进侧栏
  function drainQueue() {
    if (!cur || !cur.dm || !cur.queue || !cur.queue.length || cur.video.paused) return;
    const m = cur.queue.shift();
    cur.dm.emit({ text: m.text.split('\n')[0].slice(0, 90), mode: 'rtl', style: FABLE_STYLE });
  }

  let polling = false;
  async function pollLive() {
    if (!cur || !cur.live || polling) return;
    polling = true;
    try {
      const r = await api(`/api/live/events?itemId=${cur.itemId}&since=${cur.since}`);
      let fresh = 0;
      for (const m of r.messages) {
        if (m.n < cur.since) continue;
        cur.since = m.n + 1;
        cur.liveMsgs.push(m);
        fresh++;
        if (m.sender === 'fable' && m.kind === 'danmaku' && !m.stale) cur.queue.push(m);
      }
      if (fresh) renderList();
      setStatus(r.failed ? '出错了，你再说一句就会重试：' + r.error : r.busy ? 'Fable 在看材料 / 在想…' :
        `Fable 在旁边（材料已读到 ${r.cursor != null ? hms(r.cursor) : '—'}）`);
    } catch (e) {
      setStatus('连不上共影服务（127.0.0.1:8791）');
    } finally { polling = false; }
  }

  async function send(inp) {
    const text = inp.value.trim();
    if (!text) return;
    try {
      if (!cur.live) await startLive();
      await api('/api/chat', { itemId: cur.itemId, t: filmT(), paused: cur.video.paused, text });
      inp.value = '';
      pollLive();
    } catch (e) {
      setStatus('没发出去（字还在框里）：' + e.message);
    }
  }

  function bindInput(inp) {
    ['keydown', 'keyup', 'keypress'].forEach((ev) => inp.addEventListener(ev, (e) => {
      e.stopPropagation();
      if (ev === 'keydown' && e.key === 'Enter' && !e.isComposing) send(inp);
    }, true));
  }

  async function attach(video) {
    const itemId = itemIdOf(video) || (await itemIdFallback());
    if (!itemId) return;
    const state = await api(`/api/state?itemId=${itemId}`).catch(() => null);
    if (!state || !state.known) { cur = { video, itemId, inert: true, timers: [], liveTimers: [] }; return; }
    await loadLib();
    const overlay = document.createElement('div');
    overlay.className = 'fcw-overlay';
    document.body.appendChild(overlay);
    const pill = document.createElement('div');
    pill.id = 'fcw-pill';
    pill.textContent = 'Fable ◂';
    const panel = document.createElement('div');
    panel.id = 'fcw-panel';
    panel.innerHTML = `<div id="fcw-head"><div id="fcw-title"></div><div id="fcw-status"></div>
      <div id="fcw-ctrl"><button id="fcw-live">一起看</button><span id="fcw-all">查看整场</span></div></div>
      <div id="fcw-hist"></div><div id="fcw-list"></div>
      <div id="fcw-in"><input placeholder="跟 Fable 说点什么（回车）" maxlength="500"></div>`;
    const mini = document.createElement('div');
    mini.id = 'fcw-mini';
    mini.innerHTML = '<input placeholder="对 Fable 说…（回车）" maxlength="500">';
    document.body.append(pill, panel, mini);
    cur = { video, itemId, state, overlay, pill, panel, mini, dm: null, off: 0, pastSessions: [], bili: [], biliOn: false,
            live: null, liveMsgs: [], since: 0, queue: [], timers: [], liveTimers: [], showAll: false, unlocked: 0 };
    panel.querySelector('#fcw-title').textContent = state.title;
    setStatus(`准备好了 · 反应模型 ${state.model}`);
    pill.onclick = () => {
      const hidden = panel.classList.toggle('hide');
      mini.style.display = hidden ? 'block' : 'none';
      pill.textContent = hidden ? 'Fable ▸' : 'Fable ◂';
    };
    panel.querySelector('#fcw-live').onclick = () => (cur.live ? stopLive() : startLive());
    panel.querySelector('#fcw-all').onclick = (e) => {
      cur.showAll = !cur.showAll;
      e.target.textContent = cur.showAll ? '只看到当前' : '查看整场';
      renderList();
    };
    panel.querySelector('#fcw-list').addEventListener('click', (e) => {
      const t = e.target.closest('.fcw-t');
      if (t) seek(Number(t.dataset.t));
    });
    bindInput(panel.querySelector('#fcw-in input'));
    bindInput(mini.querySelector('input'));
    cur.ro = new ResizeObserver(fit);
    cur.ro.observe(video);
    fit();
    renderHist();
    setTimeout(() => {
      if (!cur || cur.video !== video) return;
      const off = measureOffset(video);
      if (off !== null) cur.off = off;
      loadHistory();
    }, 1500);
    const onSeeked = () => {
      if (!cur || cur.video !== video) return;
      const off = measureOffset(video);
      if (off !== null && off !== cur.off) { cur.off = off; buildDanmaku(); }
      if (cur.queue) cur.queue.length = 0;
      report({ seek: true });
      renderList();
    };
    video.addEventListener('seeked', onSeeked);
    video.addEventListener('pause', () => report());
    video.addEventListener('play', () => report());
    video.addEventListener('ratechange', () => report());
    video.addEventListener('ended', () => report({ ended: true, paused: true }));
    cur.timers.push(setInterval(() => {   // 往期条目按播放头解锁；当前附近高亮；校正弹幕层位置
      if (!cur || !cur.panel) return;
      fit();
      if (!cur.showAll && cur.pastSessions.length) {
        const now = filmT();
        let n = 0;
        for (const s of cur.pastSessions) for (const m of s.messages || []) {
          const t = replayT(s, m);
          if (t != null && t <= now + 0.5 && m.kind !== 'quiet' && m.kind !== 'error') n++;
        }
        if (n !== cur.unlocked) renderList();   // 只有新解锁（或拖回去）时才重画
      }
      const t = filmT();
      cur.panel.querySelectorAll('.fcw-m.past').forEach((el) => el.classList.toggle('lit', Math.abs(Number(el.dataset.t) - t) < 4));
    }, 1000));
    if (state.live) connectLive(state.live);   // 刷新页面后接回还开着的这一场
  }

  function detach() {
    if (!cur) return;
    if (cur.live) api('/api/live/stop', { itemId: cur.itemId }).catch(() => {});
    (cur.timers || []).forEach(clearInterval);
    (cur.liveTimers || []).forEach(clearInterval);
    if (cur.ro) cur.ro.disconnect();
    if (cur.dm) cur.dm.destroy();
    ['overlay', 'pill', 'panel', 'mini'].forEach((k) => cur[k] && cur[k].remove());
    cur = null;
  }

  let attaching = false;
  setInterval(() => {
    if (attaching) return;
    const v = document.querySelector('video.htmlvideoplayer');
    if (!v) { if (cur) detach(); return; }
    if (cur && cur.video === v && (cur.inert || itemIdOf(v) === cur.itemId || !itemIdOf(v))) return;
    if (cur) detach();
    attaching = true;
    attach(v).catch((e) => console.warn('[co-watch]', e)).finally(() => { attaching = false; });
  }, 1000);
})();

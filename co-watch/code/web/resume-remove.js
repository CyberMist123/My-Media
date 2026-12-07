/* 继续观看 · 移除：首页「继续观看」那排卡片，悬停时右下角那排原生按钮（✓ ♥ ⋮）最左边多一个 ✕，
 * 点了只把这部的播放进度清零（POST /UserItems/{id}/UserData {PlaybackPositionTicks:0}）——不标已看、不删文件、不动观看次数。
 * 按钮直接用 Jellyfin 自己的 cardOverlayButton 类和 material 图标，尺寸、间距、悬停效果与原生一致。
 * 由 JavaScript Injector 的「继续观看移除」条目内联注入（不依赖共影服务，外网访问也能用）。 */
(function () {
  if (window.__resumeRemove) return;
  window.__resumeRemove = true;

  const isResume = (sec) => {
    const h = sec && sec.querySelector('.sectionTitle, h2');
    return !!h && /继续观看|Continue Watching|繼續觀看/i.test(h.textContent);
  };

  async function onClick(e) {
    e.preventDefault();
    e.stopPropagation();
    const b = e.currentTarget, card = b.closest('.card[data-id]');
    if (!card) return;
    const id = card.getAttribute('data-id'), api = window.ApiClient, icon = b.querySelector('.material-icons');
    const fade = () => {
      card.style.transition = 'opacity .2s';
      card.style.opacity = '0';
      setTimeout(() => card.remove(), 220);
    };
    try {
      await api.ajax({ type: 'POST', url: api.getUrl(`UserItems/${id}/UserData`, { userId: api.getCurrentUserId() }),
        data: JSON.stringify({ PlaybackPositionTicks: 0 }), contentType: 'application/json' });
      fade();
    } catch (err) {
      if (err && err.status === 404) {   // 这一集已不在库里（重新入库/被替换/删掉后首页没刷新）：没有进度可清，拿掉旧卡
        fade();
        return;
      }
      icon.classList.replace('close', 'error_outline');
      b.title = '没清掉：' + ((err && (err.status + ' ' + err.statusText)) || err) + '（刷新页面再试）';
      console.warn('[resume-remove]', err);
    }
  }

  function decorate(root) {
    (root || document).querySelectorAll('.cardOverlayButton-br').forEach((br) => {
      if (br.querySelector('.rr-x')) return;
      const card = br.closest('.card[data-id]');
      if (!card || !isResume(card.closest('.verticalSection, .section'))) return;
      const b = document.createElement('button');
      b.type = 'button';
      b.setAttribute('is', 'paper-icon-button-light');
      b.className = 'cardOverlayButton cardOverlayButton-hover paper-icon-button-light rr-x';
      b.title = '从继续观看移除（只清进度，不删文件）';
      b.innerHTML = '<span class="material-icons cardOverlayButtonIcon cardOverlayButtonIcon-hover close" aria-hidden="true"></span>';
      b.addEventListener('click', onClick, true);
      br.insertBefore(b, br.firstChild);
    });
  }

  // 那排按钮是悬停时才生成的：卡片上一有鼠标就补，DOM 变化时也补一次（只在首页）
  document.addEventListener('mouseover', (e) => {
    const card = e.target.closest && e.target.closest('.card[data-id]');
    if (card && /#\/home/.test(location.hash)) setTimeout(() => decorate(card), 0);
  }, true);
  let queued = false;
  new MutationObserver(() => {
    if (queued || !/#\/home/.test(location.hash)) return;
    queued = true;
    setTimeout(() => { queued = false; decorate(); }, 150);
  }).observe(document.body, { childList: true, subtree: true });
  decorate();
})();

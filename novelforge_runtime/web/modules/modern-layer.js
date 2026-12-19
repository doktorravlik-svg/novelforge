/* NovelForge · Modern layer (аддитивный слой, подключать ПОСЛЕ /app.js).
   Только наблюдение за DOM и публичный API; редактор не мутируется. */
(() => {
  if (window.__nfModern) return;
  window.__nfModern = true;

  /* Local i18n/focus helpers (same pattern as companion.js): the layer
     must not throw at load when NF_I18N is absent or a key is missing. */
  const nfT3 = (key) => {
    const v = window.NF_I18N?.t?.(key);
    return (typeof v === 'string' && v && v !== key) ? v : key;
  };
  const focusBack = (node) => {
    try { node?.focus?.({ preventScroll: true }); } catch { node?.focus?.(); }
  };

  /* ---------- Тосты: единый стек, персональные таймеры, доступные действия ---------- */
  const stack = document.createElement('div');
  stack.className = 'nf-toast-stack';
  stack.setAttribute('role', 'region');
  stack.setAttribute('aria-live', 'polite');
  stack.setAttribute('aria-label', nfT3('toasts.region'));
  document.body.append(stack);

  const timers = new WeakMap();
  let lastToast = null;

  const clearTimer = (t) => { const id = timers.get(t); if (id) { clearTimeout(id); timers.delete(t); } };
  function dismiss(t) {
    if (!t.isConnected) return;
    clearTimer(t);
    t.classList.add('nf-toast-out');
    t.addEventListener('animationend', () => t.remove(), { once: true });
    setTimeout(() => t.remove(), 350);
  }
  function arm(t, ms = 5000) { clearTimer(t); timers.set(t, setTimeout(() => dismiss(t), ms)); }

  function toast(text, kind = 'info', action = null) {
    const msgText = String(text || '').trim();
    if (!msgText) return;
    if (lastToast && lastToast.isConnected && lastToast.dataset.text === msgText) { arm(lastToast, action ? 9000 : 5000); return; }
    const t = document.createElement('div');
    t.className = 'nf-toast nf-toast--' + kind;
    t.dataset.text = msgText;

    const msg = document.createElement('span');
    msg.className = 'nf-toast-msg';
    msg.textContent = msgText;
    t.append(msg);

    if (action && action.label && typeof action.onClick === 'function') {
      const act = document.createElement('button');
      act.type = 'button';
      act.className = 'nf-toast-act secondary';
      act.textContent = action.label;
      act.addEventListener('click', () => { action.onClick(); dismiss(t); });
      t.append(act);
    }
    const x = document.createElement('button');
    x.type = 'button';
    x.className = 'nf-toast-x secondary';
    x.textContent = '×';
    x.setAttribute('aria-label', nfT3('toasts.dismiss'));
    x.addEventListener('click', () => dismiss(t));
    t.append(x);

    stack.append(t);
    while (stack.children.length > 3) { const first = stack.firstElementChild; clearTimer(first); first.remove(); }
    lastToast = t;
    arm(t, action ? 9000 : 5000);
    t.addEventListener('mouseenter', () => clearTimer(t));
    t.addEventListener('mouseleave', () => arm(t, action ? 9000 : 5000));
    t.addEventListener('focusin', () => clearTimer(t));
    t.addEventListener('focusout', (e) => { if (!t.contains(e.relatedTarget)) arm(t, action ? 9000 : 5000); });
  }
  window.NF_TOAST = (msg, kind = 'info', action) => toast(msg, kind, action);

  /* ---------- Справка хоткеев ---------- */
  const ROW_HINT_KEYS = [
    ['Ctrl / ⌘ + K', 'shortcuts.rows.search'],
    ['Esc', 'shortcuts.rows.close'],
    ['?', 'shortcuts.rows.help'],
    ['@', 'shortcuts.rows.mention'],
    ['↑ ↓ · Enter', 'shortcuts.rows.navigate'],
    ['Ctrl / ⌘ + P', 'shortcuts.rows.print'],
    ['Alt + ↑', 'shortcuts.rows.prevScene'],
    ['Alt + ↓', 'shortcuts.rows.nextScene'],
    ['Ctrl / ⌘ + \\', 'commands.quickPulse'],
    ['Alt / ⌥ + L', 'commands.quickLens'],
  ];
  const dlg = document.createElement('dialog');
  dlg.id = 'nfShortcutsDialog';
  dlg.className = 'prompt-dialog nf-shortcuts';
  dlg.setAttribute('aria-labelledby', 'nfShortcutsTitle');
  dlg.setAttribute('closedby', 'any');
  dlg.innerHTML =
    '<form method="dialog">' +
    '<h2 id="nfShortcutsTitle"></h2>' +
    '<table><tbody></tbody></table>' +
    '<div class="toolbar prompt-dialog-actions"><button class="secondary" id="nfShortcutsClose"></button></div>' +
    '</form>';
  document.body.append(dlg);

  let helpReturnFocus = null;
  const helpBtn = document.createElement('button');
  helpBtn.type = 'button';
  helpBtn.id = 'nfShortcutsBtn';
  helpBtn.className = 'secondary icon-btn';
  helpBtn.textContent = '⌘';
  const controls = document.querySelector('.header-controls');
  if (controls) {
    const anchor = controls.querySelector('.header-diagnostics');
    anchor ? controls.insertBefore(helpBtn, anchor) : controls.append(helpBtn);
  }

  function closeNeighbors() {
    if (window.NF_PALETTE?.close) window.NF_PALETTE.close();
    else { const pal = document.getElementById('commandPalette'); if (pal && !pal.hidden) pal.hidden = true; }
    const pop = document.getElementById('entityPopover');
    if (pop && !pop.hidden) pop.hidden = true;
    const pin = document.getElementById('entityPinCard');
    if (pin && !pin.hidden) pin.hidden = true;
    const dlg2 = document.getElementById('promptDialog');
    if (dlg2 && dlg2.open) dlg2.close();
    window.NF_COMPANION?.close?.();
  }
  function localizeHelp() {
    const title = nfT3('shortcuts.title');
    helpBtn.setAttribute('aria-label', title);
    helpBtn.title = title + ' (?)';
    dlg.querySelector('#nfShortcutsTitle').textContent = title;
    dlg.querySelector('#nfShortcutsClose').textContent = nfT3('shortcuts.close');
    const tbody = dlg.querySelector('tbody');
    tbody.textContent = '';
    for (const [k, vKey] of ROW_HINT_KEYS) {
      const tr = document.createElement('tr');
      const th = document.createElement('th');
      th.scope = 'row';
      const kbd = document.createElement('kbd');
      kbd.translate = false;
      kbd.textContent = k;
      th.append(kbd);
      const td = document.createElement('td');
      td.textContent = nfT3(vKey);
      tr.append(th, td);
      tbody.append(tr);
    }
  }
  function openHelp() {
    closeNeighbors();
    localizeHelp();
    helpReturnFocus = document.activeElement;
    if (!dlg.open) dlg.showModal();
  }
  dlg.addEventListener('close', () => {
    const back = helpReturnFocus && helpReturnFocus.isConnected && !helpReturnFocus.closest('[hidden]') ? helpReturnFocus : helpBtn;
    focusBack(back);
  });
  /* Light-dismiss fallback for engines without closedby="any"
     (Chrome 109 / Firefox 115 ESR / Safari 16 per the skill's legacy
     core): a click landing on the dialog element itself is a backdrop
     click, so close. In engines that honor closedby the native dismiss
     fires on the same gesture and this close() is a no-op (the dialog
     is already closed); the 'close' listener above still returns focus. */
  dlg.addEventListener('click', (e) => { if (e.target === dlg) dlg.close(); });
  helpBtn.addEventListener('click', openHelp);

  const isTyping = (el) =>
    el instanceof Element &&
    !!el.closest('input, textarea, select, [contenteditable="true"], [contenteditable=""], .an-editable');

  document.addEventListener('keydown', (e) => {
    if (e.isComposing || e.keyCode === 229 || e.key !== '?' || e.ctrlKey || e.metaKey || e.altKey) return;
    if (isTyping(e.target)) return;
    if (document.querySelector('dialog[open]')) return;
    const pal = document.getElementById('commandPalette');
    if (pal && !pal.hidden) return;
    e.preventDefault();
    openHelp();
  });

  new MutationObserver(() => {
    stack.setAttribute('aria-label', nfT3('toasts.region'));
    if (dlg.open) localizeHelp();
    else { helpBtn.setAttribute('aria-label', nfT3('shortcuts.title')); helpBtn.title = nfT3('shortcuts.title') + ' (?)'; }
  }).observe(document.documentElement, { attributes: true, attributeFilter: ['lang'] });

  localizeHelp();
  window.NF_MODERN_LAYER = { openShortcuts: openHelp };
  window.NF_SHORTCUTS = { open: openHelp };
})();
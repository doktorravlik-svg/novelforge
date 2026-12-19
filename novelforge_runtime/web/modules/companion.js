/* NovelForge · Writing companion (Pulse + Text Lens + TTS listen).
   Additive module: observes DOM + public NF_I18N only; reads editor
   buffer, never mutates the editor or app.js state. */
(() => {
  if (window.__nfCompanion) return;
  window.__nfCompanion = true;

  const PKEY = 'nf-pulse-v1';
  const LKEY = 'nf-lens-v1';
  const $ = (s, r = document) => r.querySelector(s);

  const copyTextSafe = window.NF_DOM?.copyTextSafe ?? (async (text) => {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
      return;
    }
    const area = document.createElement("textarea");
    area.value = text;
    area.style.position = "fixed";
    area.style.opacity = "0";
    area.readOnly = true;
    document.body.appendChild(area);
    area.focus();
    area.select();
    area.setSelectionRange(0, text.length);
    document.execCommand("copy");
    area.remove();
  });
  const pad = (n) => String(n).padStart(2, '0');
  const dkey = (d = new Date()) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const NS = 'http://www.w3.org/2000/svg';
  const el = (tag, cls, text) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  };
  const svgEl = (tag, attrs) => {
    const n = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs || {})) n.setAttribute(k, v);
    return n;
  };

  const nl = () => new Intl.NumberFormat(document.documentElement.lang || 'en');
  const fmtInt = (n) => nl().format(Math.round(n));
  const fmtTime = (s) => {
    const m = Math.floor(s / 60), sec = s % 60;
    return m >= 60 ? `${Math.floor(m / 60)}:${pad(m % 60)}:${pad(sec)}` : `${m}:${pad(sec)}`;
  };
  /* Fallback labels when NF_I18N has no companion.* keys yet: never throw
     at call time (previously FB/baseLang were referenced but undefined). */
  const FB = { en: {}, ru: {} };
  const baseLang = () => (document.documentElement.lang || 'en').toLowerCase().split('-')[0];
  const T = (key) => {
    const full = `companion.${key}`;
    const v = window.NF_I18N?.t?.(full);
    if (typeof v === 'string' && v && v !== full) return v;
    return FB[baseLang()]?.[key] ?? FB.en[key] ?? key;
  };
  const toast = (msg, kind = 'info', action) => {
    /* NF_TOAST (modern-layer) returns undefined, so gate on existence,
       not on the return value — otherwise every toast also overwrites
       the #appAlert fallback below. */
    if (typeof window.NF_TOAST === 'function') { window.NF_TOAST(msg, kind, action); return; }
    const alertBox = $('#appAlert');
    if (alertBox) alertBox.textContent = msg;
  };
  const focusBack = (node) => { try { node?.focus?.({ preventScroll: true }); } catch { node?.focus?.(); } };
  const usable = (n) => !!n && n.isConnected && !n.closest('[hidden]') && !n.disabled;

  const loadJSON = (key) => {
    try { const r = JSON.parse(localStorage.getItem(key) || 'null'); return r && typeof r === 'object' ? r : null; } catch { return null; }
  };
  const saveJSON = (key, v) => { try { localStorage.setItem(key, JSON.stringify(v)); } catch {} };

  const pulse0 = loadJSON(PKEY) || {};
  const lens0 = loadJSON(LKEY) || {};
  const P = Object.assign(
    { goal: 500, paused: false, tab: 'pulse', range: 14, metric: 'words', mode: 0, days: {}, sessions: [] },
    pulse0,
    { days: pulse0.days || {}, sessions: Array.isArray(pulse0.sessions) ? pulse0.sessions : [] },
  );
  const L = Object.assign(
    { topN: 8, minLen: 4, stop: 'auto', marker: 'auto', tw: false, twPos: 0.5, voice: '', rate: 1, readAlong: true },
    lens0,
  );
  /* Журнал не растёт бесконечно */
  (() => {
    const keys = Object.keys(P.days).sort();
    while (keys.length > 400) delete P.days[keys.shift()];
  })();

  let pDirty = false, lDirty = false;
  const persistPulse = () => { pDirty = true; };
  const persistLens = () => { lDirty = true; };
  const flush = () => {
    if (pDirty) { saveJSON(PKEY, P); pDirty = false; }
    if (lDirty) { saveJSON(LKEY, L); lDirty = false; }
  };
  setInterval(flush, 8000);

  const today = () => P.days[dkey()] || (P.days[dkey()] = { w: 0, m: 0, g: false });
  const sess = { written: 0, net: 0, active: 0, done: false };
  const pace = () => (sess.active > 60 ? Math.round(sess.written / (sess.active / 60)) : 0);
  const timerText = () => (P.mode > 0 ? fmtTime(Math.max(0, P.mode * 60 - sess.active)) : fmtTime(sess.active));

  let lastAct = Date.now();
  ['keydown', 'pointerdown', 'input'].forEach((ev) =>
    addEventListener(ev, () => { lastAct = Date.now(); }, { passive: true, capture: true }));

  const finishSession = () => {
    if (sess.written > 0 || sess.active >= 60) {
      P.sessions.push({ d: new Date().toISOString(), w: sess.written, s: sess.active });
      P.sessions = P.sessions.slice(-12);
      persistPulse();
    }
    sess.written = 0; sess.net = 0; sess.active = 0; sess.done = false;
  };

  const editable = () => $('#editor + .an-container .an-editable') || $('#editor .an-editable') || $('#editor');
  const editorText = () => (editable()?.innerText || '').trim();
  /* Single word-count standard shared with the editor status bar
     (modules/editor.js updateEditorWordCount: trim + split(/\s+/) +
     filter(Boolean)): hyphenated tokens («кто-то», «из-за») count as
     ONE word, and so does a standalone punctuation token («—» typed
     with spaces) — exactly like the status bar, so Pulse's daily
     total and the Lens word tile agree with it. */
  const wordTokens = (s) => {
    const t = (s || '').trim();
    return t ? t.split(/\s+/).filter(Boolean) : [];
  };
  const wordCount = (s) => wordTokens(s).length;

  /* Counted from real `input` in the editor only: switching Candidate
     or pasting a whole buffer just re-baselines, never inflates today. */
  let baseWords = null;
  let composing = false;
  const onEditorInput = (e) => {
    if (e.isComposing || composing) return;
    const n = wordCount(editorText());
    if (baseWords === null) { baseWords = n; return; }
    const d = n - baseWords;
    if (d === 0) return;
    baseWords = n;
    /* A jump larger than what typing can produce (paste / candidate
       switch replaces the whole buffer) is a re-baseline, not writing. */
    if (Math.abs(d) > 200) return;
    sess.net += d;
    if (d > 0) {
      sess.written += d;
      const rec = today();
      rec.w += d;
      if (rec.w >= P.goal && !rec.g) { rec.g = true; toast(T('goalHit'), 'good'); }
      persistPulse();
    }
    renderNums(); renderChip();
    if (!lensBody.hidden) scheduleLens();
  };
  document.addEventListener('input', (e) => {
    const ed = editable();
    if (ed && e.target instanceof Node && ed.contains(e.target)) onEditorInput(e);
  }, true);
  document.addEventListener('compositionstart', () => { composing = true; });
  document.addEventListener('compositionend', () => { composing = false; });

  /* ---------- DOM: status-bar chip + dock ---------- */
  const chip = el('button', 'nf-companion-chip secondary');
  chip.type = 'button';
  chip.id = 'nfCompanionChip';
  chip.setAttribute('aria-controls', 'nfCompanionDock');
  chip.setAttribute('aria-expanded', 'false');
  const chipSvg = svgEl('svg', { width: '20', height: '20', viewBox: '0 0 20 20', 'aria-hidden': 'true' });
  const chipTrack = svgEl('circle', { cx: '10', cy: '10', r: '8', fill: 'none', stroke: 'var(--line)', 'stroke-width': '2.5' });
  const chipRing = svgEl('circle', { cx: '10', cy: '10', r: '8', fill: 'none', stroke: 'var(--accent)', 'stroke-width': '2.5', 'stroke-linecap': 'round', transform: 'rotate(-90 10 10)' });
  chipSvg.append(chipTrack, chipRing);
  const chipLabel = el('span', 'nf-companion-chip-label');
  const chipSpark = svgEl('svg', { class: 'nf-companion-chip-spark', width: '34', height: '13', viewBox: '0 0 34 13', 'aria-hidden': 'true' });
  chip.append(chipSvg, chipLabel, chipSpark);
  const footer = $('.workspace-status');
  if (footer) footer.insertBefore(chip, footer.lastElementChild);

  const dock = el('aside', 'nf-companion-dock');
  dock.id = 'nfCompanionDock';
  dock.tabIndex = -1;
  dock.setAttribute('role', 'dialog');
  dock.setAttribute('aria-modal', 'false');
  dock.setAttribute('aria-labelledby', 'nfCompanionTitle');
  dock.hidden = true;

  const head = el('div', 'nf-companion-head');
  const title = el('h2', '', '');
  title.id = 'nfCompanionTitle';
  const streakEl = el('span', 'nf-companion-streak');
  const pauseBtn = el('button', 'nf-companion-iconbtn', '❚❚');
  pauseBtn.type = 'button'; pauseBtn.id = 'nfCompanionPause'; pauseBtn.setAttribute('aria-pressed', 'false');
  const closeBtn = el('button', 'nf-companion-iconbtn', '✕');
  closeBtn.type = 'button'; closeBtn.id = 'nfCompanionClose';
  const tabs = el('div', 'nf-companion-tabs');
  tabs.setAttribute('role', 'tablist');
  const tabPulse = el('button', '', '');
  tabPulse.type = 'button'; tabPulse.id = 'nfCompanionTabPulse'; tabPulse.setAttribute('role', 'tab');
  tabPulse.setAttribute('aria-controls', 'nfCompanionBodyPulse');
  const tabLens = el('button', '', '');
  tabLens.type = 'button'; tabLens.id = 'nfCompanionTabLens'; tabLens.setAttribute('role', 'tab');
  tabLens.setAttribute('aria-controls', 'nfCompanionBodyLens');
  tabs.append(tabPulse, tabLens);
  head.append(title, streakEl, tabs, pauseBtn, closeBtn);
  dock.append(head);

  const pulseBody = el('div', 'nf-companion-body');
  pulseBody.id = 'nfCompanionBodyPulse';
  pulseBody.setAttribute('role', 'tabpanel');
  pulseBody.setAttribute('aria-labelledby', 'nfCompanionTabPulse');
  const lensBody = el('div', 'nf-companion-body');
  lensBody.id = 'nfCompanionBodyLens';
  lensBody.setAttribute('role', 'tabpanel');
  lensBody.setAttribute('aria-labelledby', 'nfCompanionTabLens');
  lensBody.hidden = true;
  dock.append(pulseBody, lensBody);
  document.body.append(dock);
  const byId = (id) => document.getElementById(id);

  /* ---------- Pulse: renders ---------- */
  const streak = () => {
    let n = 0;
    const d = new Date();
    if ((P.days[dkey(d)]?.w || 0) === 0) d.setDate(d.getDate() - 1);
    while ((P.days[dkey(d)]?.w || 0) > 0) { n++; d.setDate(d.getDate() - 1); }
    return n;
  };
  const renderNums = () => {
    const d = today();
    const set = (id, v) => { const n = byId(id); if (n) n.textContent = v; };
    set('nfCompanionToday', `${fmtInt(d.w)}/${fmtInt(P.goal)}`);
    set('nfCompanionWritten', (sess.net >= 0 ? '+' : '') + fmtInt(sess.net));
    set('nfCompanionTime', timerText());
    set('nfCompanionPace', fmtInt(pace()));
    streakEl.textContent = `${T('streak')}: ${fmtInt(streak())}`;
  };
  let chipKey = '';
  const renderChip = () => {
    const d = today();
    const key = `${d.w}|${P.goal}|${dkey()}`;
    chip.setAttribute('aria-label', `${T('title')}: ${fmtInt(d.w)} / ${fmtInt(P.goal)} ${T('unitWords')}`);
    chip.title = T('title');
    if (key === chipKey) return;
    chipKey = key;
    const pct = clamp(P.goal > 0 ? d.w / P.goal : 0, 0, 1);
    const C = 2 * Math.PI * 8;
    chipRing.setAttribute('stroke-dasharray', `${pct * C} ${C}`);
    chipRing.setAttribute('stroke', pct >= 1 ? 'var(--good)' : 'var(--accent)');
    chipLabel.textContent = `${fmtInt(d.w)}/${fmtInt(P.goal)} · ${T('goalToday')}`;
    const rects = [];
    for (let i = 0; i < 7; i++) {
      const dd = new Date();
      dd.setDate(dd.getDate() - (6 - i));
      const v = P.days[dkey(dd)]?.w || 0;
      const h = Math.max(1.5, Math.min(12, (v / Math.max(P.goal, 1)) * 12));
      rects.push(svgEl('rect', {
        x: String(i * 5), y: String(13 - h), width: '3', height: String(h), rx: '1',
        fill: v >= P.goal && v > 0 ? 'var(--good)' : 'var(--accent)',
        opacity: i === 6 ? '1' : '.55',
      }));
    }
    chipSpark.replaceChildren(...rects);
  };
  const renderChart = () => {
    const box = byId('nfCompanionChart');
    const legend = byId('nfCompanionLegend');
    if (!box || !legend) return;
    const N = P.range;
    const rows = [];
    for (let i = 0; i < N; i++) {
      const d = new Date();
      d.setDate(d.getDate() - (N - 1 - i));
      const rec = P.days[dkey(d)] || { w: 0, m: 0 };
      rows.push({ d, w: rec.w || 0, m: Math.round(rec.m || 0), today: i === N - 1, we: d.getDay() === 0 || d.getDay() === 6 });
    }
    const wordsMetric = P.metric === 'words';
    const val = (r) => (wordsMetric ? r.w : r.m);
    const goalV = wordsMetric ? P.goal : 60;
    const max = Math.max(goalV, ...rows.map(val), 1);
    const maxM = Math.max(...rows.map((r) => r.m), 1);
    const W = 336, H = 132, pT = 14, pB = 18, slot = (W - 12) / N, bw = Math.max(4, slot - 4);
    const yOf = (v) => H - pB - (v / max) * (H - pB - pT);
    const svg = svgEl('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img' });
    svg.setAttribute('aria-label', `${T('chart')}: ${rows.map(val).join(', ')}`);
    const defs = svgEl('defs', {});
    const pat = svgEl('pattern', { id: 'nfCompanionStripe', width: '4', height: '4', patternUnits: 'userSpaceOnUse', patternTransform: 'rotate(45)' });
    pat.append(
      svgEl('rect', { width: '4', height: '4', fill: 'color-mix(in srgb,var(--accent) 22%,transparent)' }),
      svgEl('rect', { width: '1.6', height: '4', fill: 'var(--accent)' }),
    );
    defs.append(pat);
    svg.append(defs);
    const gy = yOf(goalV);
    svg.append(svgEl('line', { x1: '6', y1: String(gy), x2: String(W - 6), y2: String(gy), stroke: 'var(--warn,#d6a34a)', 'stroke-width': '1', 'stroke-dasharray': '4 3' }));
    rows.forEach((r, i) => {
      if (r.we) svg.append(svgEl('rect', {
        x: String(6 + i * slot), y: String(pT - 4), width: String(slot), height: String(H - pB - pT + 8),
        fill: 'var(--panel)', opacity: '.55',
      }));
      const v = val(r);
      const x = 6 + i * slot + (slot - bw) / 2;
      const y = yOf(v);
      const h = H - pB - y;
      const met = v >= goalV;
      const fill = r.today ? (met ? 'var(--good)' : 'url(#nfCompanionStripe)') : met ? 'var(--good)' : v > 0 ? 'var(--accent-2,#8fd6c0)' : 'var(--line)';
      const rect = svgEl('rect', {
        x: String(x), y: String(y), width: String(bw), height: String(Math.max(h, v > 0 ? 2 : 1)),
        rx: '2', fill, opacity: '1',
      });
      if (r.today && !met) { rect.setAttribute('stroke', 'var(--accent)'); rect.setAttribute('stroke-width', '.8'); }
      const tt = svgEl('title', {});
      tt.textContent = `${dkey(r.d)}: ${fmtInt(v)} ${wordsMetric ? T('unitWords') : T('unitMin')}`;
      rect.append(tt);
      svg.append(rect);
      if (v > 0 && h > 9) {
        const vt = svgEl('text', { x: String(x + bw / 2), y: String(y - 3), 'text-anchor': 'middle', 'font-size': '7', fill: 'var(--muted)' });
        vt.textContent = fmtInt(v);
        svg.append(vt);
      }
      if (i % Math.ceil(N / 7) === 0 || r.today) {
        const dt = svgEl('text', {
          x: String(6 + i * slot + slot / 2), y: String(H - 6), 'text-anchor': 'middle', 'font-size': '7',
          fill: r.today ? 'var(--accent)' : 'var(--muted)',
        });
        dt.textContent = String(r.d.getDate());
        svg.append(dt);
      }
    });
    if (wordsMetric) {
      const pts = rows.map((r, i) => `${6 + i * slot + slot / 2},${H - pB - (r.m / maxM) * (H - pB - pT) * 0.8}`).join(' ');
      svg.append(svgEl('polyline', {
        points: pts, fill: 'none', stroke: 'var(--info,#7fa8ff)', 'stroke-width': '1.4',
        'stroke-linejoin': 'round', opacity: '.9',
      }));
      rows.forEach((r, i) => {
        const c = svgEl('circle', { cx: String(6 + i * slot + slot / 2), cy: String(H - pB - (r.m / maxM) * (H - pB - pT) * 0.8), r: '1.8', fill: 'var(--info,#7fa8ff)' });
        const tt = svgEl('title', {});
        tt.textContent = `${dkey(r.d)}: ${fmtInt(r.m)} ${T('unitMin')}`;
        c.append(tt);
        svg.append(c);
      });
    }
    box.replaceChildren(svg);
    const items = [
      ['var(--good)', T('legendMet'), false],
      ['var(--accent-2,#8fd6c0)', T('legendPart'), false],
      ['var(--accent)', T('legendToday'), false],
      ['var(--warn,#d6a34a)', T('legendGoal'), true],
      ['var(--info,#7fa8ff)', T('legendMin'), true],
      ['var(--line)', T('legendZero'), false],
    ];
    legend.replaceChildren(...items.map(([c, label, line]) => {
      const span = el('span', line ? 'nf-companion-lg-line' : '');
      const dot = el('i', '');
      dot.style.setProperty('--nf-dot-c', c);
      span.append(dot, document.createTextNode(label));
      return span;
    }));
  };
  const renderSessions = () => {
    const box = byId('nfCompanionSessions');
    if (!box) return;
    if (!P.sessions.length) {
      box.replaceChildren(el('div', 'nf-companion-empty', T('noSessions')));
      return;
    }
    const rows = P.sessions.slice(-8).reverse().map((r) => {
      const d = new Date(r.d);
      const row = el('div', 'nf-companion-session');
      const time = el('time', '', `${pad(d.getDate())}.${pad(d.getMonth() + 1)} ${pad(d.getHours())}:${pad(d.getMinutes())}`);
      time.setAttribute('datetime', r.d);
      row.append(time, el('b', '', `+${fmtInt(r.w)} ${T('unitWords')}`), el('span', '', `${fmtInt(Math.round(r.s / 60))} ${T('unitMin')}`));
      return row;
    });
    box.replaceChildren(...rows);
  };
  const renderAll = () => { renderNums(); renderChip(); renderChart(); renderSessions(); };

  /* ---------- Pulse DOM ---------- */
  const mkField = (labelText, key) => {
    const wrap = el('div', 'nf-companion-field');
    const lab = el('label', '', labelText);
    lab.setAttribute('data-nf-companion', key);
    wrap.append(lab);
    return { wrap, lab };
  };
  const tiles = el('div', 'nf-companion-tiles');
  const tile = (id, labelKey) => {
    const t = el('div', 'nf-companion-tile');
    const b = el('b', '', '0');
    b.id = id;
    const s = el('span', '', '');
    s.setAttribute('data-nf-companion', labelKey);
    t.append(b, s);
    return t;
  };
  tiles.append(
    tile('nfCompanionToday', 'goalToday'),
    tile('nfCompanionWritten', 'sessionNet'),
    tile('nfCompanionTime', 'time'),
    tile('nfCompanionPace', 'pace'),
  );
  const controls = el('div', 'nf-companion-controls');
  const fGoal = mkField('', 'goal');
  const goalInput = el('input', '', '');
  goalInput.type = 'number'; goalInput.id = 'nfCompanionGoal'; goalInput.min = '50'; goalInput.max = '20000'; goalInput.step = '50';
  goalInput.value = String(P.goal);
  fGoal.lab.htmlFor = 'nfCompanionGoal';
  fGoal.wrap.append(goalInput);
  const fRange = mkField('', 'range');
  const rangeSel = el('select', '', '');
  rangeSel.id = 'nfCompanionRange';
  fRange.lab.htmlFor = 'nfCompanionRange';
  for (const v of ['7', '14', '30']) { const o = el('option', '', v); o.value = v; rangeSel.append(o); }
  rangeSel.value = String(P.range);
  fRange.wrap.append(rangeSel);
  const fMetric = mkField('', 'metric');
  const metricSel = el('select', '', '');
  metricSel.id = 'nfCompanionMetric';
  fMetric.lab.htmlFor = 'nfCompanionMetric';
  const mWords = el('option', '', ''); mWords.value = 'words'; mWords.setAttribute('data-nf-companion', 'words');
  const mMinutes = el('option', '', ''); mMinutes.value = 'minutes'; mMinutes.setAttribute('data-nf-companion', 'minutes');
  metricSel.append(mWords, mMinutes);
  metricSel.value = P.metric;
  fMetric.wrap.append(metricSel);
  const fMode = mkField('', 'mode');
  const modeSel = el('select', '', '');
  modeSel.id = 'nfCompanionMode';
  fMode.lab.htmlFor = 'nfCompanionMode';
  const modeFree = el('option', '', ''); modeFree.value = '0'; modeFree.setAttribute('data-nf-companion', 'free');
  modeSel.append(modeFree);
  for (const v of ['25', '50']) { const o = el('option', '', v); o.value = v; modeSel.append(o); }
  modeSel.value = String(P.mode);
  fMode.wrap.append(modeSel);
  controls.append(fGoal.wrap, fRange.wrap, fMetric.wrap, fMode.wrap);

  const chartHead = el('div', 'nf-companion-chart-head');
  const chartTitle = el('h3', '', '');
  chartTitle.setAttribute('data-nf-companion', 'chart');
  chartHead.append(chartTitle);
  const chartBox = el('div', 'nf-companion-chart');
  const chartInner = el('div', '', ''); chartInner.id = 'nfCompanionChart';
  const legendBox = el('div', 'nf-companion-legend', ''); legendBox.id = 'nfCompanionLegend';
  chartBox.append(chartInner, legendBox);
  const sessionsBox = el('div', 'nf-companion-sessions');
  const sessionsTitle = el('h3', '', '');
  sessionsTitle.setAttribute('data-nf-companion', 'sessions');
  const sessionsInner = el('div', '', ''); sessionsInner.id = 'nfCompanionSessions';
  sessionsBox.append(sessionsTitle, sessionsInner);
  const pulseActions = el('div', 'nf-companion-actions');
  const exportMdBtn = el('button', '', '');
  exportMdBtn.type = 'button'; exportMdBtn.id = 'nfCompanionExportMd';
  exportMdBtn.setAttribute('data-nf-companion', 'exportMd');
  const copySummaryBtn = el('button', '', '');
  copySummaryBtn.type = 'button'; copySummaryBtn.id = 'nfCompanionCopySummary';
  copySummaryBtn.setAttribute('data-nf-companion', 'copySummary');
  const resetBtn = el('button', 'nf-companion-danger', '');
  resetBtn.type = 'button'; resetBtn.id = 'nfCompanionReset';
  resetBtn.setAttribute('data-nf-companion', 'reset');
  pulseActions.append(exportMdBtn, copySummaryBtn, resetBtn);
  pulseBody.append(tiles, controls, chartHead, chartBox, sessionsBox, pulseActions);
  /* ---------- Lens: analysis (stop-lists pooled from prototype) ---------- */
  const STOP = {
    ru: new Set('и в во не что он на я с со как а то все она так его но да ты к у же вы за бы по только ее мне было вот от меня еще нет о из ему теперь когда даже ну вдруг ли если уже или ни быть был него до вас нибудь опять уж вам ведь там потом себя ничего ей может они тут где есть надо ней для мы тебя их чем была сам чтоб без будто чего раз тоже себе под будет ж тогда кто этот того потому этого какой совсем ним здесь этом один почти мой тем чтобы нее сейчас были куда зачем всех никогда можно при наконец два об другой хоть после над больше тот через эти нас про всего них какая много разве три эту моя впрочем хорошо свою этой перед иногда лучше чуть том нельзя такой им более всегда конечно всю между это б'.split(/\s+/)),
    en: new Set('the a an and or but if then so of to in on at by for with about as into through during before after above below from up down out off over under again further once here there all any both each few more most other some such no nor not only own same than too very can will just don should now i you he she it we they them his her its our their my me us him was were been being have has had having do does did doing would could might must shall may let lets that this these those am is are be'.split(/\s+/)),
    uk: new Set('і в у не що на я з со як а то все вона так його але та ти до ви за бу по ще ні від ось де є ми вас нам був була було були це цей ця ці чого коли якщо вже ж чи ніж бо тому отже от тут там теж також дуже досить майже тільки лише навіть зараз потім після перед через під над при без про для між коло навколо проти окрім попри уздовж впоперек близько поблизу'.split(/\s+/)),
  };
  const uiLangFull = () => (document.documentElement.lang || 'en').toLowerCase();
  const stopSet = () => STOP[L.stop === 'auto' ? (uiLangFull().startsWith('ru') ? 'ru' : uiLangFull().startsWith('uk') ? 'uk' : 'en') : L.stop] || STOP.en;
  const MARKS = { auto: ['—', '–', '"', '«'], '—': ['—'], '–': ['–'], '-': ['-'], '"': ['"', '«'] };
  const analyze = () => {
    const raw = editorText();
    const lines = raw.split(/\r?\n/);
    const marks = MARKS[L.marker] || MARKS.auto;
    let dlgWords = 0, narWords = 0;
    const sentences = [];
    const counts = new Map();
    const stops = stopSet();
    for (const line of lines) {
      const t = line.trim();
      if (!t) continue;
      const isDlg = marks.some((m) => t.startsWith(m));
      const words = wordTokens(t);
      if (isDlg) dlgWords += words.length; else narWords += words.length;
      for (const s of (t.match(/[^.!?…]+[.!?…]+|[^.!?…]+$/g) || [t])) {
        const sw = wordTokens(s);
        if (sw.length) sentences.push({ text: s, n: sw.length });
      }
      for (let w of words) {
        w = w.replace(/[^\p{L}\p{N}'’-]/gu, '').toLowerCase();
        const norm = w.replace(/ё/g, 'е');
        if (w.length < L.minLen || stops.has(norm) || /^\d+$/.test(w)) continue;
        counts.set(w, (counts.get(w) || 0) + 1);
      }
    }
    const words = dlgWords + narWords;
    const buckets = [0, 0, 0, 0, 0];
    for (const s of sentences) buckets[s.n <= 10 ? 0 : s.n <= 20 ? 1 : s.n <= 30 ? 2 : s.n <= 40 ? 3 : 4]++;
    const top = [...counts.entries()].sort((a, b) => b[1] - a[1]).slice(0, L.topN);
    const longest = [...sentences].sort((a, b) => b.n - a.n).slice(0, 3);
    const uniq = counts.size;
    return {
      words, sentences: sentences.length,
      avg: sentences.length ? words / sentences.length : 0,
      dlgWords, narWords, buckets, top, longest, uniq,
      ttr: words ? (uniq / words) * 100 : 0,
      dlgPct: words ? (dlgWords / words) * 100 : 0,
    };
  };
  let lastLens = null;
  const HUES = ['var(--accent-2,#8fd6c0)', 'var(--info,#7fa8ff)', 'var(--good)', 'var(--warn,#d6a34a)', 'var(--danger)'];
  const BUCKETS = ['1–10', '11–20', '21–30', '31–40', '41+'];
  const renderLensTiles = (a) => {
    const set = (id, v) => { const n = byId(id); if (n) n.textContent = v; };
    set('nfCompanionLWords', fmtInt(a.words));
    set('nfCompanionLSent', fmtInt(a.sentences));
    set('nfCompanionLAvg', a.avg ? a.avg.toFixed(1) : '0');
    set('nfCompanionLDlg', `${fmtInt(a.dlgPct)}%`);
    set('nfCompanionLUniq', fmtInt(a.uniq));
    set('nfCompanionLTtr', `${fmtInt(a.ttr)}%`);
  };
  const renderLens = () => {
    const a = (lastLens = analyze());
    renderLensTiles(a);
    const histBox = byId('nfCompanionLensHist');
    const histLegend = byId('nfCompanionLensHistLegend');
    const shareBox = byId('nfCompanionLensShare');
    const topBox = byId('nfCompanionLensTop');
    const longBox = byId('nfCompanionLensLong');
    if (!histBox || !shareBox || !topBox || !longBox) return;
    if (!a.words) {
      const empty = el('div', 'nf-companion-empty', T('lensEmpty'));
      histBox.replaceChildren(empty.cloneNode(true));
      if (histLegend) histLegend.replaceChildren();
      shareBox.replaceChildren(empty.cloneNode(true));
      topBox.replaceChildren(empty.cloneNode(true));
      longBox.replaceChildren(empty.cloneNode(true));
      return;
    }
    const maxB = Math.max(...a.buckets, 1);
    const W = 336, H = 108, pB = 16, pT = 12, slot = (W - 12) / 5, bw = slot - 14;
    const svg = svgEl('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img' });
    svg.setAttribute('aria-label', T('hist'));
    a.buckets.forEach((v, i) => {
      const h = (v / maxB) * (H - pB - pT);
      const x = 6 + i * slot + 7;
      const y = H - pB - h;
      const rect = svgEl('rect', { x: String(x), y: String(y), width: String(bw), height: String(Math.max(h, v ? 2 : 1)), rx: '3', fill: HUES[i] });
      const tt = svgEl('title', {});
      tt.textContent = `${BUCKETS[i]}: ${fmtInt(v)}`;
      rect.append(tt);
      svg.append(rect);
      if (v > 0) {
        const vt = svgEl('text', { x: String(x + bw / 2), y: String(y - 3), 'text-anchor': 'middle', 'font-size': '8', fill: 'var(--muted)' });
        vt.textContent = fmtInt(v);
        svg.append(vt);
      }
      const bt = svgEl('text', { x: String(x + bw / 2), y: String(H - 5), 'text-anchor': 'middle', 'font-size': '7.5', fill: 'var(--muted)' });
      bt.textContent = BUCKETS[i];
      svg.append(bt);
    });
    histBox.replaceChildren(svg);
    if (histLegend) histLegend.replaceChildren(...BUCKETS.map((b, i) => {
      const span = el('span', '');
      const dot = el('i', '');
      dot.style.setProperty('--nf-dot-c', HUES[i]);
      span.append(dot, document.createTextNode(`${b} ${T('unitWords')}`));
      return span;
    }));
    const dP = a.dlgPct, nP = 100 - dP;
    const share = el('div', 'nf-companion-share');
    const dlgBar = el('i', '', '');
    dlgBar.style.setProperty('--nf-bar-w', `${dP}%`);
    dlgBar.style.setProperty('--nf-bar-c', 'var(--accent)');
    dlgBar.title = `${T('dlgLabel')} ${fmtInt(dP)}%`;
    const narBar = el('i', '', '');
    narBar.style.setProperty('--nf-bar-w', `${nP}%`);
    narBar.style.setProperty('--nf-bar-c', 'var(--muted)');
    narBar.title = `${T('narLabel')} ${fmtInt(nP)}%`;
    share.append(dlgBar, narBar);
    const labels = el('div', 'nf-companion-share-labels');
    labels.append(
      el('span', '', `${T('dlgLabel')} · ${fmtInt(dP)}%`),
      el('span', '', `${T('narLabel')} · ${fmtInt(nP)}%`),
    );
    shareBox.replaceChildren(share, labels);
    const maxC = a.top[0]?.[1] || 1;
    topBox.replaceChildren(...a.top.map(([w, c]) => {
      const row = el('div', 'nf-companion-word');
      row.title = w;
      const b = el('b', '', w);
      const bar = el('i', '', '');
      bar.style.setProperty('--nf-bar-w', `${(c / maxC) * 100}%`);
      row.append(b, bar, el('span', '', fmtInt(c)));
      return row;
    }));
    if (!a.longest.length) {
      longBox.replaceChildren(el('div', 'nf-companion-empty', T('lensEmpty')));
    } else {
      const ul = el('ul', 'nf-companion-long');
      for (const s of a.longest) {
        const li = el('li', '');
        li.append(el('b', '', fmtInt(s.n)), document.createTextNode(s.text.length > 96 ? `${s.text.slice(0, 96)}…` : s.text));
        ul.append(li);
      }
      longBox.replaceChildren(ul);
    }
  };
  const lensReport = () => {
    const a = lastLens || analyze();
    return [
      `# ${T('title')} — ${T('lens')}`, '',
      `- ${T('lWords')}: ${fmtInt(a.words)}`,
      `- ${T('lSentences')}: ${fmtInt(a.sentences)}`,
      `- ${T('lAvg')}: ${a.avg.toFixed(1)}`,
      `- ${T('lDialogue')}: ${fmtInt(a.dlgPct)}%`,
      `- ${T('lUnique')}: ${fmtInt(a.uniq)} (${fmtInt(a.ttr)}%)`, '',
      `## ${T('topWords')}`,
      ...a.top.map(([w, c]) => `- ${w}: ${c}`), '',
      `## ${T('longest')}`,
      ...a.longest.map((s) => `- [${s.n}] ${s.text}`), '',
    ].join('\n');
  };

  /* ---------- Lens DOM ---------- */
  const lensTiles = el('div', 'nf-companion-tiles');
  const lensTile = (id, labelKey) => {
    const t = el('div', 'nf-companion-tile');
    const b = el('b', '', '0'); b.id = id;
    const s = el('span', '', ''); s.setAttribute('data-nf-companion', labelKey);
    t.append(b, s);
    return t;
  };
  lensTiles.append(
    lensTile('nfCompanionLWords', 'lWords'),
    lensTile('nfCompanionLSent', 'lSentences'),
    lensTile('nfCompanionLAvg', 'lAvg'),
    lensTile('nfCompanionLDlg', 'lDialogue'),
    lensTile('nfCompanionLUniq', 'lUnique'),
    lensTile('nfCompanionLTtr', 'lDiversity'),
  );
  const lensControls = el('div', 'nf-companion-controls');
  const mkSelField = (id, key, options) => {
    const f = mkField('', key);
    f.lab.htmlFor = id;
    const sel = el('select', '', '');
    sel.id = id;
    for (const [value, labelKey] of options) {
      const o = el('option', '', '');
      o.value = value;
      if (labelKey) o.setAttribute('data-nf-companion', labelKey);
      else o.textContent = value;
      sel.append(o);
    }
    f.wrap.append(sel);
    lensControls.append(f.wrap);
    return sel;
  };
  const stopSel = mkSelField('nfCompanionLStop', 'stoplist', [['auto', 'auto'], ['ru', null], ['en', null], ['uk', null]]);
  stopSel.value = L.stop;
  const markerSel = mkSelField('nfCompanionLMarker', 'marker', [['auto', 'auto'], ['—', null], ['–', null], ['-', null], ['"', null]]);
  markerSel.value = L.marker;
  const fTopN = mkField('', 'topN');
  fTopN.lab.htmlFor = 'nfCompanionLTopN';
  const topNRange = el('input', '', '');
  topNRange.type = 'range'; topNRange.id = 'nfCompanionLTopN';
  topNRange.min = '5'; topNRange.max = '15'; topNRange.step = '1';
  topNRange.value = String(L.topN);
  const topNOut = el('output', '', String(L.topN));
  topNOut.id = 'nfCompanionLTopNOut';
  topNOut.htmlFor = 'nfCompanionLTopN';
  fTopN.wrap.append(topNRange, topNOut);
  lensControls.append(fTopN.wrap);
  const fMinLen = mkField('', 'minLen');
  const minLenInput = el('input', '', '');
  minLenInput.type = 'number'; minLenInput.id = 'nfCompanionLMinLen';
  minLenInput.min = '2'; minLenInput.max = '8'; minLenInput.step = '1';
  minLenInput.value = String(L.minLen);
  fMinLen.lab.htmlFor = 'nfCompanionLMinLen';
  fMinLen.wrap.append(minLenInput);
  lensControls.append(fMinLen.wrap);
  const twSel = mkSelField('nfCompanionLTw', 'typewriter', [['0', 'off'], ['1', 'on']]);
  twSel.value = L.tw ? '1' : '0';
  const twPosSel = mkSelField('nfCompanionLTwPos', 'caretLine', [['0.33', 'upperThird'], ['0.5', 'center'], ['0.66', 'lowerThird']]);
  twPosSel.value = String(L.twPos);
  twPosSel.disabled = !L.tw;
  const lensBlock = (key, boxId, legendId) => {
    const b = el('div', 'nf-companion-block');
    const h = el('h3', '', '');
    h.setAttribute('data-nf-companion', key);
    const box = el('div', '', '');
    box.id = boxId;
    b.append(h, box);
    if (legendId) { const leg = el('div', 'nf-companion-legend', ''); leg.id = legendId; b.append(leg); }
    return b;
  };
  const lensActions = el('div', 'nf-companion-actions');
  const lensRecomputeBtn = el('button', '', '');
  lensRecomputeBtn.type = 'button'; lensRecomputeBtn.id = 'nfCompanionLRecompute';
  lensRecomputeBtn.setAttribute('data-nf-companion', 'recompute');
  const lensCopyBtn = el('button', '', '');
  lensCopyBtn.type = 'button'; lensCopyBtn.id = 'nfCompanionLCopy';
  lensCopyBtn.setAttribute('data-nf-companion', 'copyReport');
  const lensExportBtn = el('button', '', '');
  lensExportBtn.type = 'button'; lensExportBtn.id = 'nfCompanionLExport';
  lensExportBtn.setAttribute('data-nf-companion', 'exportMdShort');
  lensActions.append(lensRecomputeBtn, lensCopyBtn, lensExportBtn);
  lensBody.append(
    lensTiles, lensControls,
    lensBlock('hist', 'nfCompanionLensHist', 'nfCompanionLensHistLegend'),
    lensBlock('shareD', 'nfCompanionLensShare', null),
    lensBlock('topWords', 'nfCompanionLensTop', null),
    lensBlock('longest', 'nfCompanionLensLong', null),
    lensActions,
  );

  /* ---------- TTS listen ---------- */
  const tts = 'speechSynthesis' in window ? window.speechSynthesis : null;
  let voices = [];
  let speakToken = 0;
  let speaking = false;
  let pausedSpeak = false;
  let speakList = [];
  let speakIdx = 0;

  const ttsPanel = el('div', 'nf-companion-tts');
  const ttsTransport = el('div', 'nf-companion-tts-transport');
  const playBtn = el('button', 'nf-companion-iconbtn', '▶');
  playBtn.type = 'button'; playBtn.id = 'nfCompanionPlay';
  const pauseSpeakBtn = el('button', 'nf-companion-iconbtn', '❚❚');
  pauseSpeakBtn.type = 'button'; pauseSpeakBtn.id = 'nfCompanionPauseSpeak';
  const stopSpeakBtn = el('button', 'nf-companion-iconbtn', '⏹');
  stopSpeakBtn.type = 'button'; stopSpeakBtn.id = 'nfCompanionStopSpeak';
  ttsTransport.append(playBtn, pauseSpeakBtn, stopSpeakBtn);
  const fVoice = mkField('', 'voice');
  const voiceSel = el('select', '', '');
  voiceSel.id = 'nfCompanionVoice';
  fVoice.lab.htmlFor = 'nfCompanionVoice';
  fVoice.wrap.append(voiceSel);
  const fRate = mkField('', 'rate');
  const rateRange = el('input', '', '');
  rateRange.type = 'range'; rateRange.id = 'nfCompanionRate';
  rateRange.min = '0.5'; rateRange.max = '2'; rateRange.step = '0.05';
  rateRange.value = String(L.rate);
  const rateOut = el('output', '', `${Number(L.rate).toFixed(2)}×`);
  rateOut.id = 'nfCompanionRateOut';
  rateOut.htmlFor = 'nfCompanionRate';
  fRate.lab.htmlFor = 'nfCompanionRate';
  fRate.wrap.append(rateRange, rateOut);
  const fReadAlong = mkField('', 'readAlong');
  const readAlongCheck = el('input', '', '');
  readAlongCheck.type = 'checkbox';
  readAlongCheck.id = 'nfCompanionReadAlong';
  readAlongCheck.checked = !!L.readAlong;
  fReadAlong.lab.htmlFor = 'nfCompanionReadAlong';
  fReadAlong.wrap.append(readAlongCheck);
  ttsPanel.append(ttsTransport, fVoice.wrap, fRate.wrap, fReadAlong.wrap);
  const ttsNote = el('p', 'nf-companion-empty', '');
  ttsNote.hidden = true;
  ttsPanel.append(ttsNote);
  lensBody.insertBefore(ttsPanel, lensTiles);

  const segmentSentences = (p) => {
    if (typeof Intl !== 'undefined' && Intl.Segmenter) {
      try {
        return [...new Intl.Segmenter(document.documentElement.lang || 'en', { granularity: 'sentence' }).segment(p)]
          .map((s) => s.segment).filter((s) => s.trim());
      } catch {}
    }
    return (p.match(/[^.!?…]+[.!?…]+|[^.!?…]+$/g) || []).filter((s) => s.trim());
  };
  const buildSentences = () => {
    const out = [];
    for (const p of editorText().split(/\n+/)) {
      const t = p.trim();
      if (!t) continue;
      for (const s of segmentSentences(t)) out.push(s.trim());
    }
    return out;
  };
  const chunksOf = (sentence) => {
    if (sentence.length <= 180) return [sentence];
    const parts = sentence.match(/[^,;:—]+[,;:—]+|[^,;:—]+$/gu) || [sentence];
    const out = [];
    let cur = '';
    for (const p of parts) {
      if ((cur + ' ' + p).trim().length > 180 && cur) { out.push(cur.trim()); cur = p; }
      else cur = (cur + ' ' + p).trim();
    }
    if (cur) out.push(cur.trim());
    return out.length ? out : [sentence];
  };

  /* ---- Read-along sentence highlighting (merged from modules/ttsreadalong.js) ---- */
  let readAlongPos = 0;
  const READALONG_TAG = 'nf-tts-readalong';
  const clearReadAlongHighlight = () => {
    if (typeof CSS === 'undefined' || !CSS.highlights) return;
    try { CSS.highlights.delete(READALONG_TAG); } catch {}
  };
  const collectTextNodes = (root) => {
    const segments = [];
    let flat = '';
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
      acceptNode(node) {
        return node.nodeValue && node.nodeValue.length ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT;
      },
    });
    let node;
    while ((node = walker.nextNode())) {
      const parent = node.parentElement;
      const atBlockStart = parent && parent !== root && parent.firstChild === node;
      if (atBlockStart && flat && !flat.endsWith('\n')) flat += '\n';
      const start = flat.length;
      flat += node.nodeValue;
      segments.push({ node, start, end: flat.length });
    }
    return { flat, segments };
  };
  const rangeForSegments = (segments, start, end) => {
    const range = document.createRange();
    let placed = false;
    for (const seg of segments) {
      if (end <= seg.start || start >= seg.end) continue;
      const from = Math.max(start, seg.start) - seg.start;
      const to = Math.min(end, seg.end) - seg.start;
      if (!placed) { range.setStart(seg.node, from); placed = true; }
      range.setEnd(seg.node, to);
    }
    return placed ? range : null;
  };
  const highlightReadAlongSentence = (sentence) => {
    clearReadAlongHighlight();
    if (!L.readAlong || !sentence) return;
    const root = editable();
    if (!root) return;
    const { flat, segments } = collectTextNodes(root);
    const pos = flat.indexOf(sentence, readAlongPos);
    if (pos < 0) return;
    readAlongPos = pos + sentence.length;
    const clampedStart = Math.max(0, Math.min(pos, flat.length));
    const clampedEnd = Math.max(clampedStart, Math.min(pos + sentence.length, flat.length));
    const range = rangeForSegments(segments, clampedStart, clampedEnd);
    if (!range) return;
    if (typeof CSS !== 'undefined' && CSS.highlights) {
      try { CSS.highlights.set(READALONG_TAG, new Highlight(range)); } catch {}
    }
    try {
      const n = range.startContainer;
      const el = n.nodeType === 1 ? n : n.parentElement;
      if (el && typeof el.scrollIntoView === 'function') el.scrollIntoView({ block: 'nearest' });
    } catch {}
  };

  const pickVoice = () => voices.find((v) => v.voiceURI === L.voice) || voices.find((v) => /^ru/i.test(v.lang)) || voices[0] || null;
  const cancelSpeech = () => { speakToken++; try { tts?.cancel(); } catch {} };
  const speakChunk = (my, i, c) => {
    if (my !== speakToken || !tts) return;
    const chunks = chunksOf(speakList[i] || '');
    if (c >= chunks.length) {
      if (i + 1 < speakList.length) { speakIdx = i + 1; speakChunk(my, i + 1, 0); return; }
      speaking = false; pausedSpeak = false; speakIdx = 0;
      clearReadAlongHighlight();
      syncTtsButtons();
      return;
    }
    const u = new SpeechSynthesisUtterance(chunks[c]);
    const v = pickVoice();
    if (v) { u.voice = v; u.lang = v.lang; }
    u.rate = L.rate;
    if (c === 0) highlightReadAlongSentence(speakList[i] || '');
    u.onend = () => speakChunk(my, i, c + 1);
    u.onerror = () => speakChunk(my, i, c + 1);
    try { tts.speak(u); } catch { speaking = false; syncTtsButtons(); }
  };
  const syncTtsButtons = () => {
    const running = speaking && !pausedSpeak;
    playBtn.textContent = running ? '❚❚' : '▶';
    playBtn.setAttribute('aria-label', running ? T('pause') : T('play'));
    playBtn.title = running ? T('pause') : T('play');
    pauseSpeakBtn.disabled = !speaking;
    pauseSpeakBtn.setAttribute('aria-label', pausedSpeak ? T('play') : T('pause'));
    pauseSpeakBtn.title = pausedSpeak ? T('play') : T('pause');
    stopSpeakBtn.disabled = !speaking && !pausedSpeak;
    stopSpeakBtn.setAttribute('aria-label', T('stop'));
    stopSpeakBtn.title = T('stop');
  };
  const startSpeak = (from = 0) => {
    if (!tts) { toast(T('ttsNone'), 'bad'); return; }
    if (!editable()) { toast(T('noEditor'), 'bad'); return; }
    if (!speakList.length || from === 0) speakList = buildSentences();
    if (!speakList.length) { toast(T('emptyBuffer'), 'bad'); return; }
    cancelSpeech();
    speaking = true; pausedSpeak = false;
    readAlongPos = 0;
    speakIdx = clamp(from, 0, speakList.length - 1);
    const my = ++speakToken;
    syncTtsButtons();
    speakChunk(my, speakIdx, 0);
  };
  /* pause/resume через cancel + повтор предложения: tts.pause() ненадёжен
     в Chrome/Android, а индекс хранится у нас — состояние всегда синхронно. */
  const pauseSpeak = () => {
    if (!tts || !speaking || pausedSpeak) return;
    cancelSpeech();
    pausedSpeak = true;
    clearReadAlongHighlight();
    syncTtsButtons();
  };
  const resumeSpeak = () => {
    if (!tts || !speaking || !pausedSpeak) return;
    pausedSpeak = false;
    const my = ++speakToken;
    syncTtsButtons();
    speakChunk(my, speakIdx, 0);
  };
  const stopSpeak = () => {
    cancelSpeech();
    speaking = false; pausedSpeak = false; speakIdx = 0; speakList = [];
    clearReadAlongHighlight();
    syncTtsButtons();
  };
  const loadVoices = () => {
    if (!tts) return;
    voices = tts.getVoices().slice().sort((a, b) =>
      (/^(ru|uk|en)/i.test(b.lang) ? 1 : 0) - (/^(ru|uk|en)/i.test(a.lang) ? 1 : 0) || a.lang.localeCompare(b.lang));
    voiceSel.replaceChildren(...voices.map((v) => {
      const o = el('option', '', `${v.name} · ${v.lang}`);
      o.value = v.voiceURI;
      return o;
    }));
    if (!voices.length) { const o = el('option', '', '—'); o.value = ''; voiceSel.append(o); }
    if (!L.voice && voices[0]) { L.voice = pickVoice()?.voiceURI || ''; persistLens(); }
    voiceSel.value = L.voice;
  };
  if (tts) { loadVoices(); tts.addEventListener?.('voiceschanged', loadVoices); }
  else {
    [playBtn, pauseSpeakBtn, stopSpeakBtn, voiceSel, rateRange].forEach((n) => { n.disabled = true; });
    ttsNote.hidden = false;
    ttsNote.textContent = T('ttsNone');
  }
  document.addEventListener('visibilitychange', () => {
    if (document.hidden && speaking && !pausedSpeak) pauseSpeak();
  });

  /* ---------- Typewriter scroll ---------- */
  let twRaf = 0;
  document.addEventListener('selectionchange', () => {
    if (!L.tw || twRaf) return;
    twRaf = requestAnimationFrame(() => {
      twRaf = 0;
      const ed = editable();
      const sel = getSelection();
      if (!ed || !sel || !sel.rangeCount) return;
      const node = sel.anchorNode;
      const host = node && (node.nodeType === 1 ? node : node.parentElement);
      if (!host || !ed.contains(host)) return;
      const r = sel.getRangeAt(0).getBoundingClientRect();
      if (!r || (!r.height && !r.top)) return;
      const er = ed.getBoundingClientRect();
      const delta = r.top - er.top - er.height * L.twPos;
      if (Math.abs(delta) < 8) return;
      ed.scrollTo({ top: ed.scrollTop + delta, behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
    });
  });

  /* ---------- Dock open/close, tabs, single overlay ---------- */
  const closeNeighbors = () => {
    if (window.NF_PALETTE?.close) window.NF_PALETTE.close();
    else { const n = byId('commandPalette'); if (n && !n.hidden) n.hidden = true; }
    for (const id of ['mentionMenu', 'entityPopover', 'entityPinCard']) {
      const n = byId(id);
      if (n && !n.hidden) n.hidden = true;
    }
    const dlg2 = byId('promptDialog');
    if (dlg2?.open) dlg2.close();
    const shortDlg = byId('nfShortcutsDialog');
    if (shortDlg?.open) shortDlg.close();
  };
  let returnFocus = null;
  const setTab = (name) => {
    P.tab = name === 'lens' ? 'lens' : 'pulse';
    persistPulse();
    const isLens = P.tab === 'lens';
    pulseBody.hidden = isLens;
    lensBody.hidden = !isLens;
    tabPulse.setAttribute('aria-selected', String(!isLens));
    tabPulse.tabIndex = !isLens ? 0 : -1;
    tabLens.setAttribute('aria-selected', String(isLens));
    tabLens.tabIndex = isLens ? 0 : -1;
    title.textContent = T(isLens ? 'lens' : 'pulse');
    if (isLens) renderLens();
  };
  const setOpen = (v) => {
    dock.hidden = !v;
    chip.setAttribute('aria-expanded', String(v));
    if (v) {
      closeNeighbors();
      setTab(P.tab);
      renderAll();
      if (!lensBody.hidden) renderLens();
      focusBack(dock);
    } else {
      stopSpeak();
      focusBack(usable(returnFocus) ? returnFocus : chip);
    }
  };
  const toggleTab = (name) => {
    const want = name === 'lens' ? 'lens' : name === 'pulse' ? 'pulse' : P.tab;
    if (!dock.hidden && want === P.tab) { setOpen(false); return; }
    if (dock.hidden) {
      returnFocus = document.activeElement;
      P.tab = want;
      setOpen(true);
      return;
    }
    setTab(want);
    focusBack(dock);
  };
  chip.addEventListener('click', () => {
    returnFocus = chip;
    setOpen(dock.hidden);
  });
  closeBtn.addEventListener('click', () => setOpen(false));
  tabPulse.addEventListener('click', () => setTab('pulse'));
  tabLens.addEventListener('click', () => setTab('lens'));
  tabs.addEventListener('keydown', (e) => {
    if (e.isComposing || e.keyCode === 229) return;
    if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
    e.preventDefault();
    const next = P.tab === 'pulse' ? 'lens' : 'pulse';
    setTab(next);
    focusBack(next === 'lens' ? tabLens : tabPulse);
  });
  dock.addEventListener('keydown', (e) => {
    if (e.isComposing || e.keyCode === 229) return;
    if (e.key === 'Escape' && !document.querySelector('dialog[open]')) {
      e.preventDefault();
      e.stopPropagation();
      setOpen(false);
    }
  });

  /* Advertised hotkeys: Ctrl/⌘+\ → Pulse, Alt/⌥+L → Lens.
     Bubble-фаза и defaultPrevented-гард: если app.js уже обработал — молчим. */
  addEventListener('keydown', (e) => {
    if (e.defaultPrevented || e.isComposing || e.keyCode === 229) return;
    const pulseKey = (e.ctrlKey || e.metaKey) && !e.altKey && (e.code === 'Backslash' || e.key === '\\');
    const lensKey = e.altKey && !e.ctrlKey && !e.metaKey && e.code === 'KeyL';
    if (!pulseKey && !lensKey) return;
    if (document.querySelector('dialog[open]')) return;
    e.preventDefault();
    returnFocus = document.activeElement;
    toggleTab(pulseKey ? 'pulse' : 'lens');
  });

  /* ---------- Controls ---------- */
  const download = (name, mime, text) => {
    const u = URL.createObjectURL(new Blob([text], { type: mime }));
    const a = el('a', '', '');
    a.href = u; a.download = name;
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(u), 1500);
  };
  const syncPauseBtn = () => {
    pauseBtn.textContent = P.paused ? '▶' : '❚❚';
    pauseBtn.setAttribute('aria-pressed', String(P.paused));
    const label = P.paused ? T('resumeTracking') : T('pauseTracking');
    pauseBtn.setAttribute('aria-label', label);
    pauseBtn.title = label;
  };
  pauseBtn.addEventListener('click', () => {
    P.paused = !P.paused;
    persistPulse();
    syncPauseBtn();
  });
  goalInput.addEventListener('input', (e) => {
    P.goal = clamp(parseInt(e.target.value, 10) || 500, 50, 20000);
    persistPulse();
    renderNums(); renderChip(); renderChart();
  });
  rangeSel.addEventListener('change', (e) => {
    P.range = parseInt(e.target.value, 10) || 14;
    persistPulse();
    renderChart();
  });
  metricSel.addEventListener('change', (e) => {
    P.metric = e.target.value === 'minutes' ? 'minutes' : 'words';
    persistPulse();
    renderChart();
  });
  modeSel.addEventListener('change', (e) => {
    P.mode = parseInt(e.target.value, 10) || 0;
    sess.active = 0; sess.done = false;
    P.paused = false;
    persistPulse(); syncPauseBtn();
    renderNums();
  });
  exportMdBtn.addEventListener('click', () => {
    const text = editorText();
    if (!text) { toast(T('mdEmpty'), 'bad'); return; }
    const crumbs = ($('#breadcrumb')?.textContent || '').trim();
    const docTitle = crumbs ? crumbs.split(/[›»]/).pop().trim() : 'Manuscript';
    download(`novelforge-${dkey()}.md`, 'text/markdown', `# ${docTitle}\n\n${text}\n`);
  });
  copySummaryBtn.addEventListener('click', async () => {
    const d = today();
    const mins = Math.round(sess.active / 60);
    const msg = `${T('title')}: ${T('goalToday')} ${fmtInt(d.w)}/${fmtInt(P.goal)} ${T('unitWords')} · ${T('sessionNet')} ${fmtInt(sess.written)} ${T('unitWords')} · ${T('time')} ${fmtInt(mins)} ${T('unitMin')} · ${fmtInt(pace())} ${T('pace')}`;
    try { await copyTextSafe(msg); toast(T('copied'), 'good'); }
    catch { toast(T('copyFail'), 'bad'); }
  });

  const confirmDlg = el('dialog', 'prompt-dialog');
  confirmDlg.id = 'nfCompanionConfirm';
  const confirmForm = el('form', '', '');
  confirmForm.method = 'dialog';
  const confirmTitle = el('h2', '', '');
  confirmTitle.id = 'nfCompanionConfirmTitle';
  confirmDlg.setAttribute('aria-labelledby', 'nfCompanionConfirmTitle');
  const confirmMsg = el('p', 'muted', '');
  const confirmActions = el('div', 'toolbar prompt-dialog-actions');
  const confirmCancel = el('button', 'secondary', '');
  confirmCancel.type = 'submit'; confirmCancel.value = 'cancel';
  const confirmOk = el('button', 'primary', '');
  confirmOk.type = 'button'; confirmOk.id = 'nfCompanionResetOk';
  confirmActions.append(confirmCancel, confirmOk);
  confirmForm.append(confirmTitle, confirmMsg, confirmActions);
  confirmDlg.append(confirmForm);
  document.body.append(confirmDlg);
  let confirmReturnFocus = null;
  confirmDlg.addEventListener('close', () => focusBack(usable(confirmReturnFocus) ? confirmReturnFocus : resetBtn));
  resetBtn.addEventListener('click', () => {
    if (confirmDlg.open) return;
    confirmReturnFocus = resetBtn;
    confirmTitle.textContent = T('resetTitle');
    confirmMsg.textContent = T('resetMsg');
    confirmCancel.textContent = T('cancel');
    confirmOk.textContent = T('confirm');
    confirmDlg.showModal();
    confirmCancel.focus();
  });
  confirmOk.addEventListener('click', () => {
    const snap = { days: JSON.parse(JSON.stringify(P.days)), sessions: JSON.parse(JSON.stringify(P.sessions)) };
    P.days = {}; P.sessions = [];
    chipKey = '';
    persistPulse(); flush();
    if (confirmDlg.open) confirmDlg.close();
    renderAll();
    toast(T('resetDone'), 'info', {
      label: T('undo'),
      onClick: () => {
        P.days = snap.days; P.sessions = snap.sessions;
        chipKey = '';
        persistPulse(); flush();
        renderAll();
        toast(T('restored'), 'good');
      },
    });
  });

  let lensDebounce = 0;
  const scheduleLens = () => { clearTimeout(lensDebounce); lensDebounce = setTimeout(renderLens, 800); };
  stopSel.addEventListener('change', (e) => { L.stop = e.target.value; persistLens(); renderLens(); });
  markerSel.addEventListener('change', (e) => { L.marker = e.target.value; persistLens(); renderLens(); });
  topNRange.addEventListener('input', (e) => {
    L.topN = parseInt(e.target.value, 10) || 8;
    topNOut.textContent = String(L.topN);
    persistLens();
    scheduleLens();
  });
  minLenInput.addEventListener('input', (e) => {
    L.minLen = clamp(parseInt(e.target.value, 10) || 4, 2, 8);
    persistLens();
    scheduleLens();
  });
  twSel.addEventListener('change', (e) => {
    L.tw = e.target.value === '1';
    persistLens();
    twPosSel.disabled = !L.tw;
  });
  twPosSel.addEventListener('change', (e) => {
    L.twPos = parseFloat(e.target.value) || 0.5;
    persistLens();
  });
  lensRecomputeBtn.addEventListener('click', renderLens);
  lensCopyBtn.addEventListener('click', async () => {
    try { await copyTextSafe(lensReport()); toast(T('lensCopied'), 'good'); }
    catch { toast(T('copyFail'), 'bad'); }
  });
  lensExportBtn.addEventListener('click', () => {
    download('novelforge-lens-report.md', 'text/markdown', lensReport());
    toast(T('exported'), 'good');
  });
  playBtn.addEventListener('click', () => {
    if (!speaking) startSpeak(0);
    else if (pausedSpeak) resumeSpeak();
    else pauseSpeak();
  });
  pauseSpeakBtn.addEventListener('click', () => { pausedSpeak ? resumeSpeak() : pauseSpeak(); });
  stopSpeakBtn.addEventListener('click', stopSpeak);
  voiceSel.addEventListener('change', (e) => {
    L.voice = e.target.value; persistLens();
    if (speaking && !pausedSpeak) startSpeak(speakIdx);
  });
  rateRange.addEventListener('input', (e) => {
    L.rate = clamp(parseFloat(e.target.value) || 1, 0.5, 2);
    rateOut.textContent = `${Number(L.rate).toFixed(2)}×`;
    persistLens();
    if (speaking && !pausedSpeak) startSpeak(speakIdx);
  });

  readAlongCheck.addEventListener('change', (e) => {
    L.readAlong = e.target.checked;
    persistLens();
    if (!L.readAlong) clearReadAlongHighlight();
  });

  /* ---------- Localization ---------- */
  const applyLang = () => {
    title.textContent = T(P.tab === 'lens' ? 'lens' : 'pulse');
    tabPulse.textContent = T('pulse');
    tabLens.textContent = T('lens');
    closeBtn.setAttribute('aria-label', T('close'));
    closeBtn.title = T('close');
    dock.querySelectorAll('[data-nf-companion]').forEach((n) => {
      const k = n.getAttribute('data-nf-companion');
      if (k) n.textContent = T(k);
    });
    chipKey = '';
    syncPauseBtn();
    syncTtsButtons();
    if (!tts) ttsNote.textContent = T('ttsNone');
    renderAll();
    if (!lensBody.hidden) renderLens();
  };
  new MutationObserver(applyLang).observe(document.documentElement, { attributes: true, attributeFilter: ['lang'] });

  /* ---------- Tick / lifecycle ---------- */
  setInterval(() => {
    const active = !P.paused && document.visibilityState === 'visible' && Date.now() - lastAct < 90000;
    if (active) {
      sess.active++;
      today().m += 1 / 60;
      persistPulse();
      if (P.mode > 0 && !sess.done && sess.active >= P.mode * 60) {
        sess.done = true;
        P.paused = true;
        persistPulse(); syncPauseBtn();
        toast(T('done'), 'good');
        finishSession();
        renderSessions();
      }
    }
    renderNums(); renderChip();
  }, 1000);
  /* Session safety on mobile/background tabs: on hidden we cannot know
     whether pagehide will ever fire (the OS may freeze/evict the tab
     silently), so checkpoint the live session into P.sessions instead of
     only flushing day counters. finishSession() zeroes sess, so a later
     pagehide cannot record the same stretch twice; typing after return
     simply starts a fresh session segment. */
  addEventListener('pagehide', () => { finishSession(); flush(); stopSpeak(); });
  document.addEventListener('visibilitychange', () => { if (document.hidden) { finishSession(); flush(); } });
  /* Editor content replaced (draft switch / navigation) invalidates any
     current read-along highlight range. */
  document.addEventListener('nf-editor-content-replaced', clearReadAlongHighlight);

  const attachEditorObserver = () => {
    const ed = editable();
    if (!ed) { setTimeout(attachEditorObserver, 2000); return; }
    let timer = 0;
    new MutationObserver(() => {
      baseWords = wordCount(editorText());
      if (lensBody.hidden) return;
      clearTimeout(timer);
      timer = setTimeout(renderLens, 900);
    }).observe(ed, { childList: true, characterData: true, subtree: true });
  };
  attachEditorObserver();

  /* ---------- Start ---------- */
  dock.hidden = true;
  syncPauseBtn();
  syncTtsButtons();
  applyLang();
  renderAll();

  window.NF_COMPANION = {
    toggleTab: (name) => toggleTab(name),
    open: (name) => { returnFocus = document.activeElement; if (name) P.tab = name === 'lens' ? 'lens' : 'pulse'; setOpen(true); },
    close: () => setOpen(false),
    isOpen: () => !dock.hidden,
  };
})();


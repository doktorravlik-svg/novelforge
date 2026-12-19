// modules/tensioncurve.js — Phase 4 Tension Curve overlay.
// Read-only per-scene tension curve rendered as SVG (CSS-variable colors,
// text fallback when no scenes). Tension is derived deterministically from
// scene beats (rising_tension / climax / conflict / turn) and beat status.
// No model calls, no writes.
export function createTensionCurveFeature(deps) {
  const { $, api, state, status, esc } = deps;

  function t(key, fallback, params) {
    const text = window.NF_I18N?.t?.(key, params);
    return text && text !== key ? text : fallback;
  }

  let container = null;
  let svg = null;
  let statusEl = null;
  let branchUid = null;
  let bookUid = null;

  function setStatus(msg, bad) {
    if (statusEl) {
      statusEl.textContent = msg || "";
      statusEl.classList.toggle("bad", !!bad);
      statusEl.classList.toggle("good", !bad && !!msg);
    }
  }

  function clear() {
    if (svg) svg.replaceChildren();
    setStatus("");
  }

  function renderCurve(data) {
    if (!svg) return;
    svg.replaceChildren();
    const curve = Array.isArray(data.curve) ? data.curve : [];
    if (!curve.length) {
      svg.appendChild(document.createTextNode(t("tensionCurve.empty", "No scenes to plot.")));
      return;
    }
    const width = svg.clientWidth || 560;
    const height = svg.clientHeight || 140;
    const pad = 32;
    const plotW = Math.max(60, width - pad * 2);
    const plotH = Math.max(60, height - pad * 2);
    const maxT = Math.max(1, ...curve.map(p => Number(p.tension || 0)));
    const ns = "http://www.w3.org/2000/svg";
    const points = curve.map((p, i) => pad + (i / Math.max(1, curve.length - 1)) * plotW);
    // polyline
    const poly = document.createElementNS(ns, "polyline");
    const pts = curve.map((p, i) => {
      const x = pad + (i / Math.max(1, curve.length - 1)) * plotW;
      const y = pad + plotH - (Number(p.tension || 0) / maxT) * plotH;
      return x + "," + y;
    }).join(" ");
    poly.setAttribute("points", pts);
    poly.setAttribute("fill", "none");
    poly.setAttribute("stroke", "var(--accent)");
    poly.setAttribute("stroke-width", "2.5");
    poly.setAttribute("stroke-linejoin", "round");
    svg.appendChild(poly);
    // dots + labels
    curve.forEach((p, i) => {
      const x = pad + (i / Math.max(1, curve.length - 1)) * plotW;
      const y = pad + plotH - (Number(p.tension || 0) / maxT) * plotH;
      const circle = document.createElementNS(ns, "circle");
      circle.setAttribute("cx", x);
      circle.setAttribute("cy", y);
      circle.setAttribute("r", "4");
      circle.setAttribute("fill", "var(--accent)");
      circle.setAttribute("title", esc((p.title || p.scene_uid || "") + " · tension " + (p.tension || 0)));
      svg.appendChild(circle);
      const label = document.createElementNS(ns, "text");
      label.setAttribute("x", x);
      label.setAttribute("y", height - 6);
      label.setAttribute("text-anchor", "middle");
      label.setAttribute("font-size", "10");
      label.setAttribute("fill", "var(--muted)");
      label.textContent = (p.scene_number != null ? String(p.scene_number) : "");
      svg.appendChild(label);
    });
    setStatus(t("tensionCurve.loaded", "Tension curve plotted ({n} scenes).", { n: curve.length }), false);
  }

  async function load() {
    if (!branchUid) { setStatus(t("tensionCurve.selectBranch", "Select a branch first.")); return; }
    clear();
    setStatus(t("tensionCurve.loading", "Loading tension curve…"), false);
    let url = "/api/tension/curve?branch_uid=" + encodeURIComponent(branchUid);
    if (bookUid) url += "&book_uid=" + encodeURIComponent(bookUid);
    try {
      const data = await api(url);
      if (data && data.ok) {
        renderCurve(data);
      } else {
        setStatus(t("tensionCurve.error", "Failed to load tension curve."), true);
      }
    } catch (e) {
      setStatus(e.message || t("tensionCurve.error", "Failed to load tension curve."), true);
    }
  }

  function bind() {
    container = $("tensionCurvePanel");
    if (!container) return;
    svg = $("tensionCurveSvg");
    statusEl = $("tensionCurveStatus");
    const btn = $("refreshTensionCurve");
    if (btn) btn.addEventListener("click", () => load());
    const branchSel = $("tensionCurveBranch");
    if (branchSel) {
      branchSel.addEventListener("change", (ev) => { branchUid = ev.target.value || null; load(); });
    } else {
      branchUid = (state && state.branch) || null;
    }
    const bookSel = $("tensionCurveBook");
    if (bookSel) {
      bookSel.addEventListener("change", (ev) => { bookUid = ev.target.value || null; load(); });
    }
    load();
  }

  return { bind, load };
}

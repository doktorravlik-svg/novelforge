// modules/chronology.js — Phase 5 chronology jump warning.
// Read-only: for the selected chapter, fetches the scene timeline and flags
// story-time anchor jumps (time going backward between adjacent scenes, or
// gaps exceeding a threshold). No writes, no model calls.
export function createChronologyFeature(deps) {
  const { $, api, state, status } = deps;

  function t(key, fallback, params) {
    const text = window.NF_I18N?.t?.(key, params);
    return typeof text === "string" && text && text !== key ? text : fallback;
  }

  let container = null;
  let chapterSel = null;
  let listEl = null;
  let verdictEl = null;
  let statusEl = null;
  let branchUid = null;
  let chapterUid = null;

  const GAP_DAYS = 30; // threshold above which a time gap is flagged

  function setStatus(msg, bad) {
    if (statusEl) {
      statusEl.textContent = msg || "";
      statusEl.classList.toggle("bad", !!bad);
      statusEl.classList.toggle("good", !bad && !!msg);
    }
  }

  function parseTime(v) {
    if (!v) return null;
    const d = new Date(String(v));
    return isNaN(d.getTime()) ? null : d;
  }

  function daysBetween(a, b) {
    return Math.abs((a - b) / 86400000);
  }

  function itemEl(icon, label, detail, ok) {
    const li = document.createElement("li");
    li.className = "chronology-item " + (ok ? "ok" : "bad");
    const ic = document.createElement("span");
    ic.className = "chronology-icon";
    ic.textContent = ok ? "✓" : "⚠";
    ic.setAttribute("aria-hidden", "true");
    const body = document.createElement("span");
    body.className = "chronology-body";
    const strong = document.createElement("strong");
    strong.textContent = label;
    body.appendChild(strong);
    if (detail) {
      const d = document.createElement("span");
      d.className = "chronology-detail muted";
      d.textContent = " — " + detail;
      body.appendChild(d);
    }
    li.appendChild(ic);
    li.appendChild(body);
    return li;
  }

  async function run() {
    if (!listEl) return;
    listEl.replaceChildren();
    verdictEl && (verdictEl.textContent = "");
    setStatus(t("chronology.checking", "Checking chronology…"), false);
    branchUid = (state && state.branch) || null;
    if (!branchUid) {
      listEl.appendChild(itemEl("✗", t("chronology.noBranch", "No branch selected"), t("chronology.noBranchDetail", "Open a branch first."), false));
      verdict(t("chronology.notReady", "Cannot check"), true);
      setStatus(t("chronology.noBranch", "No branch selected."), true);
      return;
    }
    chapterUid = chapterSel ? chapterSel.value || null : ((state && state.targetType === "chapter" && state.targetUid) || null);
    if (!chapterUid) {
      listEl.appendChild(itemEl("✗", t("chronology.noChapter", "No chapter selected"), t("chronology.noChapterDetail", "Select a chapter to inspect its scene chronology."), false));
      verdict(t("chronology.notReady", "Cannot check"), true);
      setStatus(t("chronology.noChapter", "No chapter selected."), true);
      return;
    }
    try {
      const data = await api("/api/writing/timeline?branch_uid=" + encodeURIComponent(branchUid) + "&chapter_uid=" + encodeURIComponent(chapterUid));
      const scenes = Array.isArray(data && data.timeline) ? data.timeline : [];
      let issues = 0;
      for (let i = 1; i < scenes.length; i++) {
        const prev = scenes[i - 1];
        const cur = scenes[i];
        const pt = parseTime(prev && prev.story_time_anchor);
        const ct = parseTime(cur && cur.story_time_anchor);
        if (!pt || !ct) continue;
        if (ct < pt) {
          issues++;
          listEl.appendChild(itemEl("⚠", t("chronology.backward", "Time jumps backward"), t("chronology.backwardDetail", "{prev} → {cur}", { prev: prev.story_time_anchor, cur: cur.story_time_anchor }), false));
        } else {
          const gap = daysBetween(pt, ct);
          if (gap > GAP_DAYS) {
            issues++;
            listEl.appendChild(itemEl("⚠", t("chronology.gap", "Large time gap"), t("chronology.gapDetail", "{n} day(s) between scenes", { n: Math.round(gap) }), false));
          }
        }
      }
      if (!scenes.length) {
        listEl.appendChild(itemEl("✓", t("chronology.empty", "No scenes"), t("chronology.emptyDetail", "This chapter has no scenes."), true));
        verdict(t("chronology.ok", "No chronology issues"), false);
        setStatus(t("chronology.empty", "No scenes in chapter."), false);
      } else if (issues === 0) {
        listEl.appendChild(itemEl("✓", t("chronology.okLabel", "Chronology consistent"), t("chronology.okDetail", "All {n} scenes progress in story-time order.", { n: scenes.length }), true));
        verdict(t("chronology.ok", "Chronology consistent"), false);
        setStatus(t("chronology.checked", "Chronology checked ({n} scenes).", { n: scenes.length }), false);
      } else {
        verdict(t("chronology.issues", "{n} chronology issue(s) found.", { n: issues }), true);
        setStatus(t("chronology.issuesStatus", "{n} chronology issue(s).", { n: issues }), true);
      }
    } catch (e) {
      setStatus(e.message || t("chronology.error", "Chronology check failed."), true);
    }
  }

  function verdict(text, bad) {
    if (!verdictEl) return;
    verdictEl.textContent = text;
    verdictEl.className = "chronology-verdict " + (bad ? "bad" : "ok");
  }

  function bind() {
    container = $("chronologyPanel");
    if (!container) return;
    chapterSel = $("chronologyChapter");
    listEl = $("chronologyList");
    verdictEl = $("chronologyVerdict");
    statusEl = $("chronologyStatus");
    const btn = $("chronologyRun");
    if (btn) btn.addEventListener("click", run);
    if (chapterSel) chapterSel.addEventListener("change", run);
    run();
  }

  return { bind, run };
}

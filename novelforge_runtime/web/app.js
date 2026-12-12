import { api } from "./modules/api.js";
import { state as uiState, UI_STORAGE_KEY, readUIPreferences, writeUIPreferences, captureNavigationContext, isNavigationContextCurrent, advanceNavigationContext } from "./modules/state.js";
import { createNavigator } from "./modules/navigator.js";
import { createEditor } from "./modules/editor.js";
import { createAgentFeature } from "./modules/agents.js";
import { createEntityFeature } from "./modules/entities.js";
import { createMentionFeature } from "./modules/mentions.js";
import { createLoreFeature } from "./modules/lore.js";
import { createCanonFeature } from "./modules/canon.js";
import { createWorkspaceFeature } from "./modules/workspace.js";
import { createPaletteFeature } from "./modules/palette.js";
import { createContinuityFeature } from "./modules/continuity.js";
import { createDetailsFeature } from "./modules/details.js";
import { createStatusBoardFeature } from "./modules/statusboard.js";
import { createI18n } from "./modules/i18n.js";
import { handleWorkspaceShortcut } from "./modules/shortcuts.js";
import { $, $$, esc, status, notify, askText, askConfirm, findingTone, findingCards, canonRecordMarkup, withLock, withButtonBusy } from "./modules/dom.js";
import "./diff.js";

/** @type {any} */
let editorInstance=null;
let editorStyleApply;
function getEditorContent(){return editorInstance?editorInstance.getMarkdown():""}
function readEditorStyleLang(){
  try{const cfg=JSON.parse(localStorage.getItem("nf_editor_style")||"{}");return typeof cfg.lang==="string"&&cfg.lang?cfg.lang:null}catch{return null}
}
// Single source of truth for AutumnNote toolbar-language resolution: the
// offered codes come from #cfgEditorLang (the HTML select is the registry),
// regional UI codes (en-GB, ...) normalize to their base, anything else
// falls back to "en" so an unregistered code never reaches AutumnNote.create.
// Adding a 12th toolbar language means adding one <option> in index.html —
// app.js initEditor(), setLang() and modules/editor.js all resolve through
// this helper (editor.js receives it via deps), never via a second copy.
const EDITOR_LANG_FALLBACK = ["en", "ru", "uk", "de", "fr", "es", "id", "ja", "ko", "vi", "zh"];
function toolbarLangFor(code){
  const el = $("cfgEditorLang");
  const offered = el ? [...el.options].map(o => o.value) : EDITOR_LANG_FALLBACK;
  if (offered.includes(code)) return code;
  const base = (code || "").split("-")[0].toLowerCase();
  return offered.includes(base) ? base : "en";
}
window.addEventListener("beforeunload", e => {
  if (!uiState.editorDirty) return;
  e.preventDefault();
  e.returnValue = "";
});
function setEditorContent(markdown){
  // Lazy-retry: a failed/late AutumnNote load must not brick the editor forever.
  if (!editorInstance && window.AutumnNote) initEditor();
  if(editorInstance){
    editorInstance.setMarkdown(markdown||"");
    // Baseline is what the editor actually holds after normalization, so a
    // trailing-newline difference does not flip editorDirty spuriously.
    uiState.editorOriginalContent = getEditorContent();
    uiState.editorDirty = false;
  }
}
function initEditor() {
  if (editorInstance) return;
  try {
    const AutumnNote = window.AutumnNote;
    // initEditor must never pass an unregistered regional code (en-GB, ...)
    // to AutumnNote: normalize to an offered toolbar lang.
    const rawLang = readEditorStyleLang() || i18n.getLang();
    const lang = toolbarLangFor(rawLang);
    if (lang === "uk" && window.AutumnNoteLocale_uk) AutumnNote.registerLocale("uk", window.AutumnNoteLocale_uk);
    if (lang === "ru" && window.AutumnNoteLocale_ru) AutumnNote.registerLocale("ru", window.AutumnNoteLocale_ru);
    if (lang === "de" && window.AutumnNoteLocale_de) AutumnNote.registerLocale("de", window.AutumnNoteLocale_de);
    if (lang === "fr" && window.AutumnNoteLocale_fr) {
      // Upstream fr.umd.js (4.3.1) omits five en keys; fill them from English
      // so no raw key or empty label leaks into the toolbar/icon dialog.
      const fr = { ...window.AutumnNoteLocale_fr };
      fr.toolbar = { ...fr.toolbar, paragraphStylePlaceholder: fr.toolbar?.paragraphStylePlaceholder ?? "Style" };
      fr.iconDialog = { ...fr.iconDialog, style: fr.iconDialog?.style ?? "Style", categories: { ...fr.iconDialog?.categories, interface: fr.iconDialog?.categories?.interface ?? "Interface", communication: fr.iconDialog?.categories?.communication ?? "Communication" } };
      fr.tooltips = { ...fr.tooltips, image: { ...fr.tooltips?.image, label: fr.tooltips?.image?.label ?? "Image" } };
      AutumnNote.registerLocale("fr", fr);
    }
    if (lang === "es" && window.AutumnNoteLocale_es) {
      // Upstream es.umd.js (4.3.1) omits iconDialog.color and
      // iconDialog.categories.popular; fill them from English (see fr above).
      const es = { ...window.AutumnNoteLocale_es };
      es.iconDialog = { ...es.iconDialog, color: es.iconDialog?.color ?? "Color", categories: { ...es.iconDialog?.categories, popular: es.iconDialog?.categories?.popular ?? "Popular" } };
      AutumnNote.registerLocale("es", es);
    }
    if (lang === "id" && window.AutumnNoteLocale_id) {
      // Upstream id.umd.js (4.3.1) omits iconDialog.categories.media.
      const id = { ...window.AutumnNoteLocale_id };
      id.iconDialog = { ...id.iconDialog, categories: { ...id.iconDialog?.categories, media: id.iconDialog?.categories?.media ?? "Media" } };
      AutumnNote.registerLocale("id", id);
    }
    if (lang === "ja" && window.AutumnNoteLocale_ja) AutumnNote.registerLocale("ja", window.AutumnNoteLocale_ja);
    if (lang === "ko" && window.AutumnNoteLocale_ko) AutumnNote.registerLocale("ko", window.AutumnNoteLocale_ko);
    if (lang === "vi" && window.AutumnNoteLocale_vi) AutumnNote.registerLocale("vi", window.AutumnNoteLocale_vi);
    if (lang === "zh" && window.AutumnNoteLocale_zh) AutumnNote.registerLocale("zh", window.AutumnNoteLocale_zh);
    editorInstance = AutumnNote.create("#editor", {
      placeholder: window.NF_I18N?.t("app.editorPlaceholder") || "Select a Candidate to inspect or edit its text…",
      height: 300,
      // NovelForge renders its own localized word/char counter (#editorWordCount,
      // region-aware via regions.json); AutumnNote's built-in statusbar would
      // duplicate it with non-localized figures, so keep it off.
      statusbar: false,
      // Explicit vendor options (bundle defaults are already wrap + this
      // centered bubble set; stating them pins the UX against bundle changes).
      // Vendor theme class is re-derived from the sheet preset in editor.js
      // apply(); here we only seed the initial value from data-theme so the
      // first paint matches before apply() runs.
      theme: document.documentElement.dataset.theme === "obsidian" ? "dark" : "light",
      toolbarOverflow: "wrap",
      bubbleToolbarItems: ["bold", "italic", "underline", "strikethrough", "link", "foreColor", "hiliteColor", "inlineCode", "removeFormat"],
      bubbleToolbar: true,
      codeHighlight: false,
      useFontAwesome: false,
      fontAwesomeAutoInject: false,
      lang,
      mention: {
        trigger: "@",
        minChars: 0,
        maxResults: 10,
        debounce: 80,
        onSearch: (query) => {
          const q = query.toLowerCase();
          return mentions.getItems()
            .filter(x => (x.id + " " + x.label).toLowerCase().includes(q))
            .map(x => ({ id: x.id, label: x.label + " (" + x.kind + ")" }));
        },
        onInsert: (item) => "@" + item.id + " ",
      },
      onChange: () => updateEditorWordCount(true),
    });
    // Sheet style (#btnEditorStyle) lives statically at the right end of
    // .writing-view-tabs — never inside the vendor toolbar: the toolbar
    // wraps to two rows, so an auto-margin button got stranded in a
    // near-empty right strip and stole a full row of editor width.
  } catch (e) {
    editorInstance = null;
    // Never clobber the word counter with an error: the failure belongs in
    // the app-wide live region (footer alert), the counter keeps counting.
    notify("Editor unavailable: " + e.message, true);
  }
}
async function cancelActiveRoleForNavigation() {
  const generationUid = uiState.activeRequestUid;
  uiState.activeRequestUid = null;
  if (generationUid) { try { await api("/api/generate/cancel", { request_uid: generationUid }); } catch (e) { } }
  uiState.pipelineCancelRequested = true;
  const pipelineUid = uiState.activePipelineRequestUid;
  if (pipelineUid) { try { await api("/api/agent-roles/cancel", { request_uid: pipelineUid }); } catch (e) { } }
  const uid = uiState.activeRoleRequestUid;
  uiState.activeRoleRequestUid = null;
  if (uid) { try { await api("/api/agent-roles/cancel", { request_uid: uid }); } catch (e) { } }
  $("runAgentRole").disabled = false;
  $("cancelAgentRole").disabled = true;
  $("agentRoleProgress").classList.add("hidden");
  uiState.currentAgentRequestUid = null;
  $("saveAgentReport").hidden = true;
  $("agentRoleOutput").innerHTML = '<div class="empty">Select a branch and target, then run a role.</div>';
  status("agentRoleStatus", window.NF_I18N?.t("app.agentRoleStatus.cleared") || "Agent output cleared for the new writing context");
}
const i18n=createI18n({$,state:uiState});
try { await i18n.init(); } catch (e) { console.warn("[i18n] init failed:", e.message); }
window.NF_I18N=i18n;

const editor=createEditor({api,$,$$,esc,status,notify,state:uiState,captureNavigationContext,isNavigationContextCurrent,diff:window.NovelForgeDiff,getEditorContent,setEditorContent,showEditor:()=>setWritingView("editor"),loadTimeline:()=>details.loadTimeline(),toolbarLangFor,getEditorInstance:()=>editorInstance,withLock,askConfirm,onEditorLangChange:(lang)=>{if(!editorInstance&&window.AutumnNote)initEditor();if(!editorInstance||uiState.editorDirty)return false;const m=$("editor");const c=getEditorContent();try{editorInstance.destroy?.()}catch{/*noop*/}editorInstance=null;if(m)m.innerHTML="";initEditor();editorStyleApply?.();setEditorContent(c);return true;}});
const {loadDrafts,draftAction,renderCandidateDiff,updateEditorWordCount,initEditorStyleCustomizer}=editor;
editorStyleApply = initEditorStyleCustomizer();
editor.bind();
function clearEditorSelection(){editor.clearSelection()}

const uiKey=UI_STORAGE_KEY;
const workspace=createWorkspaceFeature({$,state:uiState,uiKey,readUIPreferences,writeUIPreferences});
let continuityDefinitions = {};
const continuity=createContinuityFeature({$,$$,api,state:uiState,esc,status,i18n,getDefinitions:()=>continuityDefinitions,setDefinitions:(d)=>{continuityDefinitions=d;},withLock,withButtonBusy,findingCards,captureNavigationContext,isNavigationContextCurrent});
continuityDefinitions = continuity.buildContinuityDefinitions();
const details=createDetailsFeature({$,$$,api,state:uiState,esc,status,i18n,withLock,withButtonBusy,continuity,loadBranches:()=>loadBranches(),captureNavigationContext,isNavigationContextCurrent,findingCards,mentionItems:()=>mentions?.getItems?.()||[]});
const {bind:detailsBind,loadDetails,saveWriting,clearTargetDetails}=details;
const statusboard=createStatusBoardFeature({$,api,state:uiState,esc,status,saveUIPrefs:()=>workspace.saveUIPrefs()});
const {getRuntimeProfileOverride}=statusboard;
const palette=createPaletteFeature({$,$$,api,state:uiState,esc,setWritingView,setInspectorTab:workspace.setInspectorTab,selectHierarchyTarget:(t,u)=>selectHierarchyTarget(t,u),selectDocument:(u)=>selectDocument(u),loadDetails,loadDrafts,loadCanonProposals:()=>canon.loadCanonProposals(),loadTimeline:()=>details.loadTimeline(),loadChapterBoard:()=>details.loadChapterBoard(),editor,openDraft:editor.openDraft});
const canon=createCanonFeature({$,$$,api,state:uiState,esc,status,notify,i18n,editor,loadBranches:()=>loadBranches(),canonRecordMarkup,askText,askConfirm,withButtonBusy});
const navigatorFeature=createNavigator({api,$,$$,esc,status,notify,state:uiState,selectBranch,saveUIPrefs:()=>workspace.saveUIPrefs(),clearTargetDetails,clearEditorSelection,updateEditorWordCount,cancelActiveRoleForNavigation,loadDrafts,loadDetails,loadCanonProposals:()=>canon.loadCanonProposals(),loadTimeline:()=>details.loadTimeline(),loadChapterBoard:()=>details.loadChapterBoard(),advanceNavigationContext,setEditorContent,askConfirm,askText});
const {loadBranches,loadHierarchy,addHierarchy,selectHierarchyTarget,loadDocuments,selectDocument,renderTarget,renderBreadcrumb}=navigatorFeature;
details.bindBoardNavigation(selectHierarchyTarget);
details.bindTargetProgressRefresh(updateEditorWordCount);
const agents=createAgentFeature({api,$,$$,esc,status,state:uiState,captureNavigationContext,isNavigationContextCurrent,loadDrafts,loadDetails,loadCanonProposals:()=>canon.loadCanonProposals(),openDraft:editor.openDraft,showEditor:()=>setWritingView("editor"),getRuntimeProfileOverride});
const {loadAgentReports}=agents;
agents.bind();

// Lore (left Navigator tab) and the entity popover reference each other:
// lore cards reuse entities.show(), the popover's "Open in Lore" calls back
// lore.openInLore(). Resolve the cycle with a late-bound delegate.
let loreFeature=null;
const entities=createEntityFeature({$,esc,openInLore:(entity)=>loreFeature?.openInLore(entity)});
const mentions=createMentionFeature({$,api,state:uiState,esc,status,entities,captureNavigationContext,isNavigationContextCurrent});
loreFeature=createLoreFeature({$,esc,mentions,entities,setNavTab:(name)=>workspace.setNavTab(name),ensureNavigatorVisible:()=>{
  const w=$("workspace");
  if(w && !w.classList.contains("zen-mode") && w.classList.contains("nav-collapsed")){
    w.classList.remove("nav-collapsed");
    syncPaneToggleButtons();
    workspace.saveUIPrefs();
  }
}});
loreFeature.bind();
entities.bind();
mentions.bind();
canon.bind();
statusboard.bind();
workspace.bind();
palette.bind();
continuity.bind();
details.bind();
document.addEventListener("keydown", e => handleWorkspaceShortcut(e, {
  openCommandPalette: () => palette.openCommandPalette(),
  closeCommandPalette: () => palette.closeCommandPalette(),
  isCommandPaletteOpen: () => $("commandPalette") && !$("commandPalette").hidden,
  exitZen: () => {
    const w = $("workspace");
    if (!w?.classList.contains("zen-mode")) return;
    w.classList.remove("zen-mode");
    syncPaneToggleButtons();
    workspace.saveUIPrefs();
    $("zenToggle")?.focus?.();
  },
  saveCandidate: () => editor.saveRevision(),
  generateCandidate: () => $("generate")?.click(),
}));
async function setLang(lang) {
  if (!(await i18n.setLang(lang))) {
    $("langSelect").value = i18n.getLang();
    return;
  }
  i18n.refresh();
  continuityDefinitions = continuity.buildContinuityDefinitions();
  if (uiState.details) {
    // Re-render from the live form so unsaved rows survive a language switch.
    continuity.renderContinuityForm(continuity.collectContinuityForm());
  }
  updateEditorWordCount();
  editor.refreshCompareHint();
  renderTarget();
  loadBranches(); // dynamic #branches label/placeholder must follow the new language
  statusboard.health();
  if (uiState.branch) {
    // Localized dynamic chrome (tree, documents, details labels) refreshes now;
    // notes/beats are re-read from server state by loadDetails.
    loadHierarchy();
    loadDocuments();
    loreFeature?.render();
    if (uiState.targetType === "chapter" || uiState.targetType === "scene") {
      // loadDetails() rewrites the form from server state — preserve unsaved
      // metadata/outline text across the language switch.
      // 1. В setLang(): не перезатирать поля, если пользователь начал их править после запуска loadDetails()
      const formIds = ["metaTitle", "metaPov", "metaLocation", "metaTime", "metaTargetWords", "metaTargetChars", "outline"];
      const savedForm = Object.fromEntries(formIds.map(id => [id, $(id)?.value ?? ""]));
      const touchedIds = new Set();
      for (const id of formIds) {
        const el = $(id);
        if (el) el.addEventListener("input", () => touchedIds.add(id), { once: true });
      }
      const langContext = captureNavigationContext(uiState);
      loadDetails().finally(() => {
        if (!isNavigationContextCurrent(uiState, langContext)) return;
        for (const [id, v] of Object.entries(savedForm)) {
          if ($(id) && !touchedIds.has(id)) $(id).value = v;
        }
      });
    }
    loadDrafts();
    canon.loadCanonProposals();
    loadAgentReports();
    if (uiState.targetType === "chapter" || uiState.targetType === "scene") {
      details.loadTimeline();
      details.loadChapterBoard();
    }
  }
  // AutumnNote has no live setLang: recreate a clean editor in the new UI language.
  // A dirty editor is left untouched so unsaved text is never lost on a language switch.
  // A manual #cfgEditorLang choice (cfg.langManual) is the user's own setting and
  // is never overwritten by the UI language — sync only while it is not set.
  const savedStyleCfg = (() => { try { return JSON.parse(localStorage.getItem("nf_editor_style") || "{}"); } catch { return {}; } })();
  if (editorInstance && !savedStyleCfg.langManual) {
    const uiLang = toolbarLangFor(i18n.getLang());
    if (uiState.editorDirty) {
      // Deferred like the manual #cfgEditorLang path in editor.js: tell the user
      // the toolbar language follows once the unsaved text is saved/discarded —
      // but only when the UI language would actually change the toolbar lang,
      // so switching between two UI locales that normalize to the same toolbar
      // language stays silent. nf_editor_style.lang is deliberately NOT updated
      // here: the live editor still uses the old language, and a reload must
      // restore exactly that.
      if (toolbarLangFor(savedStyleCfg.lang || uiLang) !== uiLang) {
        notify(window.NF_I18N?.t("editor.sheetStyle.langDeferred") || "Editor language applies after the unsaved changes are saved or discarded.");
      }
    } else {
      const content = getEditorContent();
      const mount = $("editor"); // initEditor() mounts AutumnNote on #editor itself.
      try { editorInstance.destroy?.(); } catch { /* recreate fallback below */ }
      editorInstance = null;
      if (mount) mount.innerHTML = "";
      // Keep the sheet-style popover select + stored cfg in sync with the UI
      // language (toolbarLangFor only ever returns an offered code, so the
      // select can never be blanked by an unknown value).
      const styleLang = $("cfgEditorLang");
      if (styleLang) styleLang.value = uiLang;
      try {
        const cfg = JSON.parse(localStorage.getItem("nf_editor_style") || "{}");
        cfg.lang = uiLang;
        localStorage.setItem("nf_editor_style", JSON.stringify(cfg));
      } catch { /* style sync is best-effort */ }
      initEditor();
      editorStyleApply?.();
      setEditorContent(content);
    }
  }
  workspace.saveUIPrefs();
}

async function selectBranch(uid, opts = {}) {
  if (uid !== uiState.branch && uiState.editorDirty && !opts.assumeDirtyConfirmed) {
    const confirmed = await askConfirm({
      title: window.NF_I18N?.t("editor.unsavedChangesTitle"),
      message: window.NF_I18N?.t("editor.unsavedChangesWarning") || "You have unsaved changes. Discard them?",
      confirmText: window.NF_I18N?.t("editor.discardChanges"),
    });
    if (!confirmed) {
      const sel = $("branchSelector");
      if (sel) sel.value = uiState.branch || "";
      return;
    }
  }
  if (uid !== uiState.branch || uiState.targetUid !== null || uiState.activeRequestUid || uiState.activeRoleRequestUid || uiState.activePipelineRequestUid) {
    const navigationEpoch = advanceNavigationContext(uiState);
    await cancelActiveRoleForNavigation();
    if (uiState.navigationEpoch !== navigationEpoch) return;
  }
  uiState.branch = uid;
  uiState.documentUid = null;
  uiState.targetType = "freeform";
  uiState.targetUid = null;
  if (!opts.deferPrefsSave) workspace.saveUIPrefs();
  editor.resetForBranch();
  uiState.currentAgentRequestUid = null;
  clearTargetDetails();
  setEditorContent("");
  updateEditorWordCount();
  $("drafts").innerHTML = '<div class="empty">' + esc(window.NF_I18N?.t("inspector.candidates.empty") || "Select a document to view its Candidates.") + "</div>";
  $("draftCount").textContent = window.NF_I18N ? window.NF_I18N.t("inspector.candidates.count", { count: 0 }) : "0 versions";
  $("agentSourceDraft").innerHTML = '<option value="">' + esc(window.NF_I18N?.t("inspector.agents.roles.run.selectSource") || "Select source Candidate…") + "</option>";
  $("revision").innerHTML = '<option value="">' + esc(window.NF_I18N?.t("editor.generate.newGeneration") || "New generation (no revision source)") + "</option>";
  $("compareA").innerHTML = "";
  $("compareB").innerHTML = "";
  $("diffOutput").innerHTML = '<div class="empty">' + esc(window.NF_I18N?.t("app.writingViews.diff.empty") || "Choose two Candidates to compare.") + "</div>";
  $("agentRoleOutput").innerHTML = '<div class="empty">' + esc(window.NF_I18N?.t("inspector.agents.roles.run.empty") || "Select a branch and target, then run a role.") + "</div>";
  $("saveAgentReport").hidden = true;
  renderTarget();
  await loadBranches();
  await loadHierarchy();
  await mentions.loadContinuityIndex();
  loreFeature?.render();
  await loadDocuments();
  await canon.loadCanonProposals();
  await loadAgentReports();
}

const platform = window.navigator.platform || "";
const uaPlatform = (/** @type {any} */ (window.navigator).userAgentData?.platform) || "";
const isMac = /Mac|iPhone|iPad|iPod/.test(platform) || /mac/i.test(uaPlatform);
if (isMac) {
  const kbd = $("openSearchPalette")?.querySelector("kbd");
  if (kbd) kbd.textContent = "⌘K";
}
function setWritingView(name) {
  if (!["editor", "diff", "timeline"].includes(name)) return;
  workspace.setWritingView(name);
  if (name === "timeline") details.loadChapterBoard();
  if (name === "diff") try { $("compare").click(); } catch (e) { }
}
$("viewEditor").onclick = () => setWritingView("editor");
$("viewDiff").onclick = () => setWritingView("diff");
$("viewTimeline").onclick = () => setWritingView("timeline");

$("refresh").onclick = async () => {
  try {
    await loadBranches();
    if (uiState.branch) {
      await loadHierarchy();
      await loadDocuments();
      if (uiState.targetType === "chapter" || uiState.targetType === "scene") await details.loadDetails();
    }
    await statusboard.health();
  } catch (e) { notify(e.message, true); }
};
$("refreshDocs").onclick = () => loadDocuments().catch(e => notify(e.message, true));
$("refreshHierarchy").onclick = () => loadHierarchy().catch(e => notify(e.message, true));
$("createBranch").onclick = () => withLock("createBranch", async () => {
  try {
    const body = { branch_uid: $("newBranch").value.trim(), story_uid: $("newStory").value.trim(), chat_uid: $("newChat").value.trim() || "standalone" };
    await api("/api/branches", body);
    await selectBranch(body.branch_uid);
    notify(window.NF_I18N?.t("forms.branchCreated") || "Branch created");
  } catch (e) { notify(e.message, true); }
});
$("createDocument").onclick = () => withLock("createDocument", async () => {
  try {
    if (!uiState.branch) throw new Error(window.NF_I18N?.t("forms.selectOrCreateBranch") || "Select or create a branch first");
    const d = await api("/api/documents", { branch_uid: uiState.branch, title: $("newDocument").value.trim() || window.NF_I18N?.t("app.untitledManuscript") || "Untitled manuscript" });
    $("newDocument").value = "";
    await selectDocument(d.document.document_uid);
    notify(window.NF_I18N?.t("forms.documentCreated"));
  } catch (e) { notify(e.message, true); }
});
$("generate").onclick=async()=>{
 let requestUid=null,context=null;
 try{
  if(!uiState.branch||!uiState.targetUid)throw new Error(window.NF_I18N?.t("forms.selectOrCreateBranch") || "Select a branch and a Freeform document, Chapter or Scene first");
  const prompt=$("prompt").value.trim();if(!prompt)throw new Error(window.NF_I18N?.t("forms.enterGenerationInstruction") || "Enter a generation instruction");
  context=captureNavigationContext(uiState);
  $("generate").disabled=true;$("cancelGenerate").disabled=false;
  requestUid="ui-"+Date.now()+"-"+Math.random().toString(16).slice(2);uiState.activeRequestUid=requestUid;
  status("genStatus", window.NF_I18N?.t("app.generating") || "Generating…");
  const selectedDraft=$("revision").value;
  const d=await api("/api/generate",{branch_uid:context.branch,target_type:context.targetType,target_uid:context.targetUid,prompt,mode:$("mode").value,selected_draft_uid:selectedDraft||null,request_uid:requestUid,profile_override:getRuntimeProfileOverride()});
  if(!isNavigationContextCurrent(uiState,context)||uiState.activeRequestUid!==requestUid)return;
  status("genStatus",(window.NF_I18N?.t("forms.candidateCreated")||"Candidate created")+" · "+(d.generation.result?.draft_uid || (window.NF_I18N?.t("app.ready") || "ready")));
  await loadDrafts();await details.loadTimeline();
 }catch(e){
  if(requestUid&&uiState.activeRequestUid===requestUid&&isNavigationContextCurrent(uiState,context)){status("genStatus",e.message,true);notify(e.message,true);}
 }finally{
  if(!requestUid||uiState.activeRequestUid===requestUid){$("generate").disabled=false;$("cancelGenerate").disabled=true;}
  if(requestUid&&uiState.activeRequestUid===requestUid)uiState.activeRequestUid=null;
 }
};
$("cancelGenerate").onclick = async () => {
  if (!uiState.activeRequestUid) return;
  try {
    const r = await api("/api/generate/cancel", { request_uid: uiState.activeRequestUid });
    status("genStatus", r.cancelled ? (window.NF_I18N?.t("forms.cancellationRequested") || "Cancellation requested…") : (window.NF_I18N?.t("forms.requestNoLongerActive") || "Request is no longer active"));
  } catch (e) { status("genStatus", e.message, true); }
};
$("refreshTimeline").onclick=()=>details.loadTimeline();

workspace.applyWritingView();
if(uiState.writingView==="timeline")try{details.loadChapterBoard()}catch(e){}
function syncPaneToggleButtons() {
  const w = $("workspace");
  const zen = w.classList.contains("zen-mode");
  const navCollapsed = zen || w.classList.contains("nav-collapsed");
  const insCollapsed = zen || w.classList.contains("inspector-collapsed");
  // Collapsed panes are display:none; inert additionally keeps Tab focus and
  // AT navigation out of them (skills §3 Inert Collapsed Panes).
  const navPane = $("navigatorPane");
  if (navPane) navPane.inert = navCollapsed;
  const inspPane = $("inspectorPane");
  if (inspPane) inspPane.inert = insCollapsed;
  const syncOne = (toggleId, restoreId, collapsed, shift) => {
    const toggle = $(toggleId);
    if (toggle) {
      toggle.setAttribute("aria-expanded", String(!collapsed));
      const key = collapsed ? (toggleId === "toggleNavigator" ? "app.workspaceControls.expandNavigator" : "app.workspaceControls.expandInspector") : (toggleId === "toggleNavigator" ? "app.workspaceControls.collapseNavigator" : "app.workspaceControls.collapseInspector");
      const label = window.NF_I18N?.t(key);
      if (label && label !== key) { toggle.setAttribute("aria-label", label); toggle.title = label; }
      const glyph = toggle.querySelector("span");
      if (glyph) glyph.textContent = collapsed ? (shift > 0 ? "»" : "«") : (shift > 0 ? "«" : "»");
    }
    const restore = $(restoreId);
    if (restore) {
      restore.hidden = !collapsed;
      restore.setAttribute("aria-expanded", String(!collapsed));
    }
  };
  syncOne("toggleNavigator", "restoreNavigator", navCollapsed, 1);
  syncOne("toggleInspector", "restoreInspector", insCollapsed, -1);
}
$("toggleNavigator").onclick = () => {
  $("workspace").classList.toggle("nav-collapsed");
  syncPaneToggleButtons();
  workspace.saveUIPrefs();
};
$("toggleInspector").onclick = () => {
  $("workspace").classList.toggle("inspector-collapsed");
  syncPaneToggleButtons();
  workspace.saveUIPrefs();
};
$("restoreNavigator").onclick = () => {
  $("workspace").classList.remove("nav-collapsed");
  syncPaneToggleButtons();
  workspace.saveUIPrefs();
};
$("restoreInspector").onclick = () => {
  $("workspace").classList.remove("inspector-collapsed");
  syncPaneToggleButtons();
  workspace.saveUIPrefs();
};
$("zenToggle").onclick = () => {
  $("workspace").classList.toggle("zen-mode");
  syncPaneToggleButtons(); // zen hides both panes: inert must follow
  workspace.saveUIPrefs();
};
$("themeSelect").onchange = () => {
  document.documentElement.dataset.theme = $("themeSelect").value;
  editorStyleApply?.();
  workspace.saveUIPrefs();
};
$("langSelect").onchange = async () => { await setLang($("langSelect").value); };
workspace.loadUIPrefs();
syncPaneToggleButtons();
(function positionEditorStylePopover() {
  const stylePop = $("editorStylePopover");
  const styleBtn = /** @type {HTMLElement | null} */ (document.querySelector('[popovertarget="editorStylePopover"]'));
  if (!stylePop || !styleBtn) return;
  stylePop.addEventListener("toggle", e => {
    if (/** @type {any} */ (e).newState !== "open") return;
    const r = styleBtn.getBoundingClientRect();
    const w = stylePop.offsetWidth || 270;
    const top = Math.min(r.bottom + 6, window.innerHeight - (stylePop.offsetHeight || 320) - 8);
    stylePop.style.left = Math.max(8, Math.min(r.right - w, window.innerWidth - w - 8)) + "px";
    stylePop.style.top = Math.max(8, top) + "px";
  });
})();
(async () => {
  renderBreadcrumb();
  initEditor();
  await statusboard.health();
  await statusboard.loadRuntimeProfiles();
  try {
    await loadBranches();
    const saved = uiState.restoredSession || {};
    if (saved.branchUid) {
      try {
        // deferPrefsSave: don't clobber the saved target with null during restore
        // (selectHierarchyTarget/selectDocument save prefs again once re-selected).
        await selectBranch(saved.branchUid, { deferPrefsSave: true });
        if (saved.targetUid) {
          if (saved.targetType === "freeform") await selectDocument(saved.targetUid);
          else await selectHierarchyTarget(saved.targetType, saved.targetUid);
        }
      } catch (e) { console.warn("[restore] session restore failed:", e.message); }
    }
    await canon.loadCanonProposals();
  } catch (e) {
    $("branches").innerHTML = '<div class="empty">' + esc(e.message) + "</div>";
  }
})();

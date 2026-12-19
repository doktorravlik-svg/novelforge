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
import { copyTextSafe } from "./modules/dom.js";
import { createPaletteFeature } from "./modules/palette.js";
import { createContinuityFeature } from "./modules/continuity.js";
import { createExportFeature } from "./modules/export.js";
import { createImportFeature } from "./modules/import.js";
import { createWorldInfoFeature } from "./modules/worldinfo.js";
import { createPresetsFeature } from "./modules/presets.js";
import { createSettingsFeature } from "./modules/settings.js";
import { createDetailsFeature } from "./modules/details.js";
import { createStatusBoardFeature } from "./modules/statusboard.js";
import { createHighlightFeature } from "./modules/highlights.js";
import { createRewriteFeature } from "./modules/rewrite.js";
import { createSceneSplitMergeFeature } from "./modules/scenesplitmerge.js";
import { createBranchCompareFeature } from "./modules/branchcompare.js";
import { createCorkboardFeature } from "./modules/corkboard.js";
import { createPlotGridFeature } from "./modules/plotgrid.js";
import { createReceiptFeature } from "./modules/receipts.js";
import { createFindReplaceFeature } from "./modules/findreplace.js";
import { createBranchGraphFeature } from "./modules/branchgraph.js";
import { createHelpFeature } from "./modules/help.js";
import { createSceneBlueprintFeature } from "./modules/sceneblueprint.js";
import { createRelationshipMatrixFeature } from "./modules/relationshipmatrix.js";
import { createTensionCurveFeature } from "./modules/tensioncurve.js";
import { createSemanticSearchFeature } from "./modules/semanticsearch.js";
import { createExportReadinessFeature } from "./modules/exportreadiness.js";
import { createChronologyFeature } from "./modules/chronology.js";

const AUTHOR_VOICE_SAMPLE_MAX = 4000;
import { createSceneHudFeature } from "./modules/scenehud.js";
import { createRegexPostFeature } from "./modules/regexpost.js";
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
    // Phase 7 slice 2: range highlights point into the pre-replacement text
    // nodes, so listeners re-paint against the fresh DOM right away.
    document.dispatchEvent(new CustomEvent("nf-editor-content-replaced"));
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
      placeholder: window.NF_I18N?.t("app.editorPlaceholder") || "Select a Candidate to inspect or edit its text...",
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

const editor=createEditor({api,$,$$,esc,status,notify,state:uiState,captureNavigationContext,isNavigationContextCurrent,diff:window.NovelForgeDiff,getEditorContent,setEditorContent,showEditor:()=>setWritingView("editor"),loadTimeline:()=>details.loadTimeline(),toolbarLangFor,getEditorInstance:()=>editorInstance,withLock,askConfirm,onCandidateAccepted:(action,ce)=>canon.onCandidateAccepted(action,ce),onDraftsLoaded:()=>sceneHudFeature?.renderSwipe?.(),onEditorLangChange:(lang)=>{if(!editorInstance&&window.AutumnNote)initEditor();if(!editorInstance||uiState.editorDirty)return false;const m=$("editor");const c=getEditorContent();try{editorInstance.destroy?.()}catch{/*noop*/}editorInstance=null;if(m)m.innerHTML="";initEditor();editorStyleApply?.();setEditorContent(c);return true;}});
const {loadDrafts,draftAction,renderCandidateDiff,updateEditorWordCount,initEditorStyleCustomizer,attemptRestoreEditorBuffer,discardBufferForTarget}=editor;
editorStyleApply = initEditorStyleCustomizer();
editor.bind();
function clearEditorSelection(){editor.clearSelection()}

const uiKey=UI_STORAGE_KEY;
const workspace=createWorkspaceFeature({$,state:uiState,uiKey,readUIPreferences,writeUIPreferences});
let continuityDefinitions = {};
const continuity=createContinuityFeature({$,$$,api,state:uiState,esc,status,i18n,getDefinitions:()=>continuityDefinitions,setDefinitions:(d)=>{continuityDefinitions=d;},withLock,withButtonBusy,findingCards,captureNavigationContext,isNavigationContextCurrent});
continuityDefinitions = continuity.buildContinuityDefinitions();
const details=createDetailsFeature({$,$$,api,state:uiState,esc,status,i18n,withLock,withButtonBusy,continuity,loadBranches:()=>loadBranches(),captureNavigationContext,isNavigationContextCurrent,findingCards,askText,askConfirm,mentionItems:()=>mentions?.getItems?.()||[],onFindingsRendered:()=>receipts?.decorateFindingsOutput?.(),onDetailsLoaded:()=>{sceneHudFeature?.renderHud?.();sceneBlueprintFeature?.render?.();}});
const {bind:detailsBind,loadDetails,saveWriting,clearTargetDetails}=details;
const statusboard=createStatusBoardFeature({$,api,state:uiState,esc,status,saveUIPrefs:()=>workspace.saveUIPrefs()});
const {getRuntimeProfileOverride}=statusboard;
const palette=createPaletteFeature({$,$$,api,state:uiState,esc,setWritingView,setInspectorTab:workspace.setInspectorTab,selectHierarchyTarget:(t,u)=>selectHierarchyTarget(t,u),selectDocument:(u)=>selectDocument(u),loadDetails,loadDrafts,loadCanonProposals:()=>canon.loadCanonProposals(),loadTimeline:()=>details.loadTimeline(),loadChapterBoard:()=>details.loadChapterBoard(),editor,openDraft:editor.openDraft,getMentionItems:()=>mentions?.getItems?.()||[]});
editor.loadContinuityIndex = () => mentions.loadContinuityIndex();
const canon=createCanonFeature({$,$$,api,state:uiState,esc,status,notify,i18n,editor,loadBranches:()=>loadBranches(),canonRecordMarkup,askText,askConfirm,withButtonBusy,loadDrafts:()=>loadDrafts()});
const navigatorFeature=createNavigator({api,$,$$,esc,status,notify,state:uiState,selectBranch,saveUIPrefs:()=>workspace.saveUIPrefs(),clearTargetDetails,clearEditorSelection,updateEditorWordCount,cancelActiveRoleForNavigation,loadDrafts,loadDetails,loadCanonProposals:()=>canon.loadCanonProposals(),loadTimeline:()=>details.loadTimeline(),loadChapterBoard:()=>details.loadChapterBoard(),loadCorkboard:()=>corkboardFeature.loadCorkboard(),loadPlotGrid:()=>plotGridFeature.loadPlotGrid(),loadBranchGraph:()=>branchGraphFeature.loadBranchGraph(),advanceNavigationContext,setEditorContent,askConfirm,askText,attemptRestoreEditorBuffer,discardBufferForTarget,updateGenerateEffectiveHint:(targetType)=>updateGenerateEffectiveHint(targetType)});
const exportFeature=createExportFeature({$,api,state:uiState,status,notify,withButtonBusy,captureNavigationContext,isNavigationContextCurrent});
const importFeature=createImportFeature({$,api,state:uiState,status,notify,withButtonBusy,captureNavigationContext,isNavigationContextCurrent,askConfirm,loadDocuments:()=>loadDocuments()});
const worldInfoFeature=createWorldInfoFeature({$,api,state:uiState,status,notify,withButtonBusy,captureNavigationContext,isNavigationContextCurrent,askConfirm});
const presetsFeature=createPresetsFeature({$,api,state:uiState,status,notify,withButtonBusy,askConfirm,captureNavigationContext,isNavigationContextCurrent,loadHierarchy:()=>loadHierarchy()});
// §6.4 Stage B: provider/model settings moved out of the Generate panel
// into the settings dialog. Prompt presets live in their own settings
// window (#presetsDialog) via modules/presets.js.
const settingsFeature=createSettingsFeature({$,api,status,withButtonBusy,notify,onProviderChanged:(info)=>{void statusboard.refreshProviderStatus?.(info);}});
let {loadBranches,loadHierarchy,addHierarchy,selectHierarchyTarget,selectSiblingScene,findSiblingSceneUid,siblingSceneBoundary,loadDocuments,selectDocument,renderTarget,renderBreadcrumb,requestMove}=navigatorFeature;
const _selectHierarchyTarget=selectHierarchyTarget;
const _selectDocument=selectDocument;
selectHierarchyTarget=(t,u)=>{ _selectHierarchyTarget(t,u); plannerVectorsClear(); };
selectDocument=(u)=>{ _selectDocument(u); plannerVectorsClear(); };
details.bindBoardNavigation(selectHierarchyTarget);
details.bindTargetProgressRefresh(updateEditorWordCount);
const agents=createAgentFeature({api,$,$$,esc,status,state:uiState,captureNavigationContext,isNavigationContextCurrent,loadDrafts,loadDetails,loadCanonProposals:()=>canon.loadCanonProposals(),openDraft:editor.openDraft,showEditor:()=>setWritingView("editor"),getRuntimeProfileOverride,effectiveGenerateValues});
const {loadAgentReports}=agents;
agents.bind();

// Lore (left Navigator tab) and the entity popover reference each other:
// lore cards reuse entities.show(), the popover's "Open in Lore" calls back
// lore.openInLore(). Resolve the cycle with a late-bound delegate.
let loreFeature=null;
const entities=createEntityFeature({$,esc,api,state:uiState,selectHierarchyTarget,editor,openInLore:(entity)=>loreFeature?.openInLore(entity),openLoreEntityForm:(entity)=>loreFeature?.openLoreEntityForm(entity),onPinEntity:(entity)=>receipts?.pinEntity?.(entity)});
const mentions=createMentionFeature({$,api,state:uiState,esc,status,entities,captureNavigationContext,isNavigationContextCurrent});
// Phase 7 slice 2: CSS.highlights overlays (repeated phrases + Lore names).
// getEditorRoot resolves the live .an-editable sibling each call — AutumnNote
// recreates it on language switches, so a cached node would go stale.
const highlights=createHighlightFeature({$,api,state:uiState,status,esc,editor,getEditorRoot:()=>document.querySelector("#editor + .an-container .an-editable"),getItems:()=>mentions?.getItems?.()||[],captureNavigationContext,isNavigationContextCurrent});
loreFeature=createLoreFeature({$,esc,mentions,entities,api,state:uiState,status,notify,askConfirm,askText,getSelectedDraft:()=>editor.getSelectedDraft?.()||null,getDrafts:()=>editor.getDrafts?.(),loadDrafts,loadDocuments,getEditorText:()=>getEditorContent(),setNavTab:(name)=>workspace.setNavTab(name),ensureNavigatorVisible:()=>{
  const w=$("workspace");
  if(w && !w.classList.contains("zen-mode") && w.classList.contains("nav-collapsed")){
    w.classList.remove("nav-collapsed");
    syncPaneToggleButtons();
    workspace.saveUIPrefs();
  }
},loadCanonProposals:()=>canon.loadCanonProposals?.()});
canon.setOnApply(async () => { await mentions.loadContinuityIndex(); loreFeature?.render(); });
loreFeature.bind();
entities.bind();
mentions.bind();
highlights.bind();
editor.bindParagraphFocus();
createRewriteFeature({$,api,state:uiState,status,notify,esc,editor,loadDrafts,captureNavigationContext,isNavigationContextCurrent,withLock}).bind();
createSceneSplitMergeFeature({$,api,state:uiState,status,notify,esc,editor,loadDrafts,loadHierarchy,loadDetails,loadBranches,selectSceneFromBoard:selectHierarchyTarget,captureNavigationContext,isNavigationContextCurrent,askConfirm,askText,withLock}).bind();
createBranchCompareFeature({$,api,state:uiState,status,notify,loadDrafts,captureNavigationContext,isNavigationContextCurrent,askConfirm,askText,withLock}).bind();
const corkboardFeature = createCorkboardFeature({$,api,state:uiState,status,notify,captureNavigationContext,isNavigationContextCurrent,requestMove,openScene:(uid)=>selectHierarchyTarget("scene", uid),showEditor:()=>setWritingView("editor")});
const plotGridFeature = createPlotGridFeature({$,api,state:uiState,status,notify,captureNavigationContext,isNavigationContextCurrent,openScene:(uid)=>selectHierarchyTarget("scene", uid),showEditor:()=>setWritingView("editor")});
// Phase 8.4: contradiction receipts + Pinned Reference. `receipts` is
// declared before entities (onPinEntity late-binds), so details.js — created
// earlier — receives the decorate hook through this same late binding.
const receipts = createReceiptFeature({$,api,state:uiState,editor,mentions,selectSceneFromBoard:(uid)=>selectHierarchyTarget("scene", uid),openDraft:(uid)=>editor.openDraft(uid),captureNavigationContext,isNavigationContextCurrent});
receipts.bind();
// Phase 8.5: Global Find & Replace (Checks) + Branch/Knowledge graphs.
// `branchGraphFeature` is referenced by the Navigator deps above through a
// late-bound arrow, so creation order here is safe.
const findReplaceFeature = createFindReplaceFeature({$,api,state:uiState,esc,status,editor,loadDrafts,captureNavigationContext,isNavigationContextCurrent,askConfirm,selectHierarchyTarget,selectDocument,selectSceneFromBoard:(uid)=>selectHierarchyTarget("scene", uid)});
findReplaceFeature.bind();
const branchGraphFeature = createBranchGraphFeature({$,api,state:uiState,status,notify,captureNavigationContext,isNavigationContextCurrent,selectBranch:(uid)=>selectBranch(uid),showEntity:(entity,x,y)=>entities.show(entity,x,y)});
const helpFeature = createHelpFeature({$});
const sceneHudFeature = createSceneHudFeature({
  $, api, state: uiState, status, esc, editor,
  getMentionItems: () => mentions?.getItems?.() || [],
  captureNavigationContext, isNavigationContextCurrent,
});
sceneHudFeature.bind();
const sceneBlueprintFeature = createSceneBlueprintFeature({
  $, api, state: uiState, status, saveWriting,
  captureNavigationContext, isNavigationContextCurrent, withLock,
});
sceneBlueprintFeature.bind();
const regexPostFeature = createRegexPostFeature({ $, status });
regexPostFeature.bind();
// Phase 4: Relationship Matrix, Tension Curve, Semantic Search (read-only).
const relationshipMatrixFeature = createRelationshipMatrixFeature({ $, api, state: uiState, status, esc });
relationshipMatrixFeature.bind();
const tensionCurveFeature = createTensionCurveFeature({ $, api, state: uiState, status, esc });
tensionCurveFeature.bind();
const semanticSearchFeature = createSemanticSearchFeature({ $, api, state: uiState, status, esc });
semanticSearchFeature.bind();
// Phase 5: pre-export readiness checklist (read-only).
const exportReadinessFeature = createExportReadinessFeature({ $, api, state: uiState, status, esc });
exportReadinessFeature.bind();
// Phase 5: chronology jump warning (read-only).
const chronologyFeature = createChronologyFeature({ $, api, state: uiState, status, esc });
chronologyFeature.bind();
branchGraphFeature.bind();
// Built-in help («?» in the header): static copy from the help.*
// dictionary keys, rendered on first open; no backend involved.
helpFeature.bind();
canon.bind();
statusboard.bind();
workspace.bind();
corkboardFeature.bind();
plotGridFeature.bind();
palette.bind();
continuity.bind();
details.bind();
exportFeature.bind();
importFeature.bind();
worldInfoFeature.bind();
presetsFeature.bind();
settingsFeature.bind();
document.addEventListener("keydown", e => { if (e.isComposing || e.keyCode === 229) return; handleWorkspaceShortcut(e, {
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
  // Alt+↑/↓ neighbour-scene step: consumed when a neighbour exists (sync
  // lookup); the switch itself is fire-and-forget through
  // selectHierarchyTarget, which owns the unsaved-buffer confirm. At the
  // chapter boundary the keypress is consumed too and announced in the status
  // bar (first/last scene) instead of scrolling silently — never a wrap-around.
  selectSiblingScene: (delta) => {
    if (findSiblingSceneUid(delta)) {
      void selectSiblingScene(delta);
      return true;
    }
    const boundary = siblingSceneBoundary(delta);
    if (!boundary) return false;
    notify(window.NF_I18N?.t(boundary === "first" ? "shortcuts.rows.firstScene" : "shortcuts.rows.lastScene")
      || (boundary === "first" ? "First scene in chapter" : "Last scene in chapter"));
    return true;
  },
});});
async function setLang(lang) {
  if (!(await i18n.setLang(lang))) {
    $("langSelect").value = i18n.getLang();
    return;
  }
  i18n.refresh();
  document.documentElement.lang = i18n.getLang();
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
      const pendingListeners = [];
      for (const id of formIds) {
        const el = $(id);
        if (el) {
          const handler = () => touchedIds.add(id);
          el.addEventListener("input", handler);
          pendingListeners.push({ el, handler });
        }
      }
      const langContext = captureNavigationContext(uiState);
      loadDetails().finally(() => {
        for (const { el, handler } of pendingListeners) {
          el.removeEventListener("input", handler);
        }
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
    if (uiState.writingView === "corkboard") corkboardFeature.loadCorkboard();
    if (uiState.writingView === "plotgrid") plotGridFeature.loadPlotGrid();
    if (uiState.writingView === "branchgraph") branchGraphFeature.loadBranchGraph();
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
  sceneHudFeature?.setSplitOpen?.(false);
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
  $("agentSourceDraft").innerHTML = '<option value="">' + esc(window.NF_I18N?.t("inspector.agents.roles.run.selectSource") || "Select source Candidate...") + "</option>";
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
  if (uiState.writingView === "corkboard") corkboardFeature.loadCorkboard();
  if (uiState.writingView === "plotgrid") plotGridFeature.loadPlotGrid();
  if (uiState.writingView === "branchgraph") branchGraphFeature.loadBranchGraph();
  plannerVectorsClear();
}

const platform = window.navigator.platform || "";
const uaPlatform = (/** @type {any} */ (window.navigator).userAgentData?.platform) || "";
const isMac = /Mac|iPhone|iPad|iPod/.test(platform) || /mac/i.test(uaPlatform);
if (isMac) {
  const kbd = $("openSearchPalette")?.querySelector("kbd");
  if (kbd) kbd.textContent = "⌘K";
}
function setWritingView(name) {
  if (!["editor", "diff", "timeline", "corkboard", "plotgrid", "branchgraph"].includes(name)) return;
  workspace.setWritingView(name);
  if (name === "timeline") details.loadChapterBoard();
  if (name === "corkboard") corkboardFeature.loadCorkboard();
  if (name === "plotgrid") plotGridFeature.loadPlotGrid();
  if (name === "branchgraph") branchGraphFeature.loadBranchGraph();
  if (name === "diff") try { $("compare").click(); } catch (e) { }
}
const viewEditor = $("viewEditor"); if (viewEditor) viewEditor.onclick = () => setWritingView("editor");
const viewDiff = $("viewDiff"); if (viewDiff) viewDiff.onclick = () => setWritingView("diff");
const viewTimeline = $("viewTimeline"); if (viewTimeline) viewTimeline.onclick = () => setWritingView("timeline");
const viewCorkboard = $("viewCorkboard"); if (viewCorkboard) viewCorkboard.onclick = () => setWritingView("corkboard");
const viewPlotGrid = $("viewPlotGrid"); if (viewPlotGrid) viewPlotGrid.onclick = () => setWritingView("plotgrid");
const viewBranchGraph = $("viewBranchGraph"); if (viewBranchGraph) viewBranchGraph.onclick = () => setWritingView("branchgraph");

const refreshBtn = $("refresh"); if (refreshBtn) refreshBtn.onclick = async () => {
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
const refreshDocs = $("refreshDocs"); if (refreshDocs) refreshDocs.onclick = () => loadDocuments().catch(e => notify(e.message, true));
const refreshHierarchy = $("refreshHierarchy"); if (refreshHierarchy) refreshHierarchy.onclick = () => loadHierarchy().catch(e => notify(e.message, true));
const createBranchBtn = $("createBranch"); if (createBranchBtn) createBranchBtn.onclick = () => withLock("createBranch", async () => {
  try {
    const body = { branch_uid: $("newBranch").value.trim(), story_uid: $("newStory").value.trim(), chat_uid: $("newChat").value.trim() || "standalone" };
    await api("/api/branches", body);
    await selectBranch(body.branch_uid);
    notify(window.NF_I18N?.t("forms.branchCreated") || "Branch created");
  } catch (e) { notify(e.message, true); }
});
const createDocumentBtn = $("createDocument"); if (createDocumentBtn) createDocumentBtn.onclick = () => withLock("createDocument", async () => {
  try {
    if (!uiState.branch) throw new Error(window.NF_I18N?.t("forms.selectOrCreateBranch") || "Select or create a branch first");
    const d = await api("/api/documents", { branch_uid: uiState.branch, title: $("newDocument").value.trim() || window.NF_I18N?.t("app.untitledManuscript") || "Untitled manuscript" });
    $("newDocument").value = "";
    await selectDocument(d.document.document_uid);
    notify(window.NF_I18N?.t("forms.documentCreated"));
  } catch (e) { notify(e.message, true); }
});
function projectOutputLangDefault(){
  const metadata=uiState.hierarchyCache?.project?.metadata;
  let parsed={};
  try{ parsed=typeof metadata==="string"?JSON.parse(metadata||"{}"):(metadata||{}); }catch{ parsed={}; }
  return String(parsed.output_lang||"").trim()||null;
}
function projectAuthorVoiceSample(){
  const metadata=uiState.hierarchyCache?.project?.metadata;
  let parsed={};
  try{ parsed=typeof metadata==="string"?JSON.parse(metadata||"{}"):(metadata||{}); }catch{ parsed={}; }
  return String(parsed.author_voice_sample||"").trim();
}
function authorVoiceSampleCounter(){
  const el=$("authorVoiceSample"); if(!el) return;
  const limit=$("authorVoiceSampleLimit");
  if(limit) limit.textContent=(el.value.length||0)+" / "+AUTHOR_VOICE_SAMPLE_MAX+" symbols";
}
function refreshAuthorVoiceSample(){
  const el=$("authorVoiceSample"); if(!el) return;
  el.value=projectAuthorVoiceSample();
  authorVoiceSampleCounter();
}
async function saveAuthorVoiceSample(){
  if(!uiState.branch){ notify(window.NF_I18N?.t("forms.selectBranch")||"Select a branch first",true); return; }
  const value=$("authorVoiceSample").value.trim();
  if(value.length>AUTHOR_VOICE_SAMPLE_MAX){ notify(window.NF_I18N?.t("editor.generate.authorVoiceTooLong")||"Voice sample is too long",true); return; }
  const fields={}; if(value) fields.author_voice_sample=value;
  if(!Object.keys(fields).length){ notify(window.NF_I18N?.t("forms.nothingToSave")||"Nothing to save",true); return; }
  let version;try{
    const d=await api("/api/state/version?branch_uid="+encodeURIComponent(uiState.branch));
    version=d.state_version;
  }catch(e){ notify(e.message,true); return; }
  try{
    await api("/api/project/metadata",{branch_uid:uiState.branch,expected_version:version,fields:fields,reason:"author voice sample updated"});
    const st=$("authorVoiceSampleStatus");if(st){st.textContent=window.NF_I18N?.t("forms.saved")||"Saved";setTimeout(()=>{st.textContent="";},1500);}
  }catch(e){ notify(e.message,true); }
}
function effectiveGenerateValues(targetType){
  const pov=(targetType==="scene"||targetType==="chapter")?($("generatePov")?.value.trim()||$("metaPov")?.value.trim()||null):null;
  const outputLang=$("generateOutputLang")?.value.trim()||projectOutputLangDefault()||null;
  const presetUid=$("generatePreset")?.value?.trim()||null;
  const presetRole=$("presetRoleGenerate")?.value?.trim()||null;
  return {pov,outputLang,presetUid,presetRole};
}
function updateGenerateEffectiveHint(targetType,pov,outputLang){
  const el=$("generateEffective"); if(!el) return;
  const values=(pov!==undefined||outputLang!==undefined)?{pov,outputLang}:effectiveGenerateValues(targetType);
  const t=(key,fb,vars)=>window.NF_I18N?.t(key,vars)||fb;
  const povText=values.pov||t("editor.generate.povNone","Omniscient / none");
  const langText=values.outputLang||t("editor.generate.outputLangOutput","Project default");
  el.textContent=t("editor.generate.effective","Effective: POV {pov} · Language {lang}",{pov:povText,lang:langText});
}
$("generatePov")?.addEventListener("input",()=>updateGenerateEffectiveHint(uiState.targetType));
$("generateOutputLang")?.addEventListener("change",()=>updateGenerateEffectiveHint(uiState.targetType));
$("authorVoiceSample")?.addEventListener("input",authorVoiceSampleCounter);
$("saveAuthorVoiceSample")?.addEventListener("click",saveAuthorVoiceSample);
const generateBtn = $("generate"); if (generateBtn) generateBtn.onclick=async()=>{
  let requestUid=null,context=null;
  try{
   if(!uiState.branch||!uiState.targetUid)throw new Error(window.NF_I18N?.t("forms.selectOrCreateBranch") || "Select a branch and a Freeform document, Chapter or Scene first");
   const prompt=$("prompt").value.trim();if(!prompt)throw new Error(window.NF_I18N?.t("forms.enterGenerationInstruction") || "Enter a generation instruction");
   promptHistoryRecord(prompt);
   context=captureNavigationContext(uiState);
   generateBtn.disabled=true;const cancelBtn=$("cancelGenerate");if(cancelBtn)cancelBtn.disabled=false;
   requestUid="ui-"+Date.now()+"-"+Math.random().toString(16).slice(2);uiState.activeRequestUid=requestUid;
   status("genStatus", window.NF_I18N?.t("app.generating") || "Generating...");
   const selectedDraft=$("revision").value;
   const effectivePov=(context.targetType==="scene"||context.targetType==="chapter")?($("generatePov")?.value.trim()||$("metaPov")?.value.trim()||null):null;
   const effectiveOutputLang=$("generateOutputLang")?.value.trim()||projectOutputLangDefault()||null;
   updateGenerateEffectiveHint(context.targetType,effectivePov,effectiveOutputLang);
   const regexPostRules=regexPostFeature.getRulesForGenerate();
    if(regexPostRules===null){generateBtn.disabled=false;const cancelBtn=$("cancelGenerate");if(cancelBtn)cancelBtn.disabled=true;if(requestUid&&uiState.activeRequestUid===requestUid)uiState.activeRequestUid=null;return;}
    const effectiveValues=effectiveGenerateValues(context.targetType);
    const d=await api("/api/generate",{branch_uid:context.branch,target_type:context.targetType,target_uid:context.targetUid,prompt,mode:$("mode").value,pov_char:effectivePov,output_lang:effectiveOutputLang,preset_uid:effectiveValues.presetUid||null,preset_role:effectiveValues.presetRole||null,selected_draft_uid:selectedDraft||null,request_uid:requestUid,profile_override:getRuntimeProfileOverride(),regex_post_rules:regexPostRules});
   if(!isNavigationContextCurrent(uiState,context)||uiState.activeRequestUid!==requestUid)return;
   const regexApplied=d.generation.result?.regex_postprocessing?.applied_rule_indexes||[];
   status("genStatus",(window.NF_I18N?.t("forms.candidateCreated")||"Candidate created")+" · "+(d.generation.result?.draft_uid || (window.NF_I18N?.t("app.ready") || "ready"))+(regexApplied.length?" · "+(window.NF_I18N?.t("editor.regexPost.applied")||"Regex post-processing applied")+" (#"+regexApplied.map(i=>i+1).join(", #")+")":""));
    await loadDrafts();await details.loadTimeline();
    const gen=d.generation||{};const res=gen.result||{};
    lastGenDraftUid=res.draft_uid||null;lastGenText=gen.raw_response||"";lastGenTruncated=!!gen.truncated;
    showContinueButton(lastGenTruncated && !!lastGenDraftUid);
   }catch(e){
   if(requestUid&&uiState.activeRequestUid===requestUid&&isNavigationContextCurrent(uiState,context)){status("genStatus",e.message,true);notify(e.message,true);}
  }finally{
    if(!requestUid||uiState.activeRequestUid===requestUid){generateBtn.disabled=false;const cancelBtn=$("cancelGenerate");if(cancelBtn)cancelBtn.disabled=true;}
   if(requestUid&&uiState.activeRequestUid===requestUid)uiState.activeRequestUid=null;
  }
};

// ---- Multi-Variant Generation (3 takes) -----------------------------------
// Generates three variant Candidates in one go with different temperature
// overrides so the author can compare and swipe between them via the
// existing swipe picker. Each call creates its own immutable draft.
const TEMPERATURE_VARIANTS = [0.6, 1.0, 1.4];

async function runOneVariant(prompt, context, requestUid, temperature, index) {
  const effectiveValues = effectiveGenerateValues(context.targetType);
  const profileOverride = Object.assign({}, getRuntimeProfileOverride ? getRuntimeProfileOverride() : {}, { temperature });
  const d = await api("/api/generate", {
    branch_uid: context.branch, target_type: context.targetType, target_uid: context.targetUid,
    prompt: prompt + "\n\n[VARIANT " + String(index) + "]", mode: $("mode")?.value || "Novel",
    pov_char: (context.targetType === "scene" || context.targetType === "chapter")
      ? ($("generatePov")?.value.trim() || $("metaPov")?.value.trim() || null) : null,
    output_lang: $("generateOutputLang")?.value.trim() || projectOutputLangDefault() || null,
    preset_uid: effectiveValues.presetUid || null, preset_role: effectiveValues.presetRole || null,
    selected_draft_uid: null, request_uid: requestUid, profile_override: profileOverride,
  });
  return d;
}

const generateVariantsBtn = $("generateVariants");
if (generateVariantsBtn) generateVariantsBtn.onclick = async () => {
  let context = null;
  try {
    if (!uiState.branch || !uiState.targetUid) throw new Error(window.NF_I18N?.t("forms.selectOrCreateBranch") || "Select a branch and a Freeform document, Chapter or Scene first");
    const prompt = $("prompt")?.value.trim();
    if (!prompt) throw new Error(window.NF_I18N?.t("forms.enterGenerationInstruction") || "Enter a generation instruction");
    context = captureNavigationContext(uiState);
    const baseUid = "ui-" + Date.now() + "-" + Math.random().toString(16).slice(2);
    uiState.activeRequestUid = baseUid;
    const created = [];
    for (let i = 0; i < TEMPERATURE_VARIANTS.length; i += 1) {
      if (uiState.activeRequestUid !== baseUid) break; // cancelled
      status("genStatus", window.NF_I18N?.t("editor.generate.variantsRunning", { n: i + 1 }) || ("Generating variant " + String(i + 1) + " of 3…"));
      const d = await runOneVariant(prompt, context, baseUid + "-" + String(i), TEMPERATURE_VARIANTS[i], i + 1);
      if (!isNavigationContextCurrent(uiState, context)) return;
      const res = (d && d.generation && d.generation.result) || {};
      if (res.draft_uid) created.push(res.draft_uid);
    }
    if (!isNavigationContextCurrent(uiState, context)) return;
    await loadDrafts(); await details.loadTimeline();
    status("genStatus", (window.NF_I18N?.t("editor.generate.variantsDone", { n: created.length }) || String(created.length) + " variants created — swipe to compare"));
    notify((window.NF_I18N?.t("editor.generate.variantsDone", { n: created.length }) || String(created.length) + " variants created — swipe to compare"), false);
  } catch (e) {
    if (context && uiState.activeRequestUid && isNavigationContextCurrent(uiState, context)) { status("genStatus", e.message, true); notify(e.message, true); }
  } finally {
    uiState.activeRequestUid = null;
  }
};
const cancelGenerateBtn = $("cancelGenerate"); if (cancelGenerateBtn) cancelGenerateBtn.onclick = async () => {
  if (!uiState.activeRequestUid) return;
  try {
    const r = await api("/api/generate/cancel", { request_uid: uiState.activeRequestUid });
    status("genStatus", r.cancelled ? (window.NF_I18N?.t("forms.cancellationRequested") || "Cancellation requested...") : (window.NF_I18N?.t("forms.requestNoLongerActive") || "Request is no longer active"));
  } catch (e) { status("genStatus", e.message, true);    }
};

// Continue-on-truncation state (Phase 4 backlog #6): tracks the last
// generation so Continue can resend the tail as a prefix.
let lastGenDraftUid = null;
let lastGenText = "";
let lastGenTruncated = false;

// Tail of the previous generation sent as prefix on Continue. Takes the last
// N sentences so the provider continues mid-flow without repeating everything.
function generationTail(text, maxSentences = 3){
  if(!text) return "";
  const sentences = (text.match(/[^.!?…]+[.!?…]+|[^.!?…]+$/g) || [text]).map(s => s.trim()).filter(Boolean);
  return sentences.slice(-maxSentences).join(" ").trim();
}

function showContinueButton(show){
  const btn=$("continueGenerate"); if(!btn) return;
  btn.hidden=!show;
  if(show){ btn.textContent=window.NF_I18N?.t("editor.generate.continue")||"Continue (truncated)"; }
}

const continueGenerateBtn = $("continueGenerate"); if (continueGenerateBtn) continueGenerateBtn.onclick = async () => {
  if (!lastGenDraftUid || !lastGenTruncated) return;
  const prompt = $("prompt"); if (!prompt) return;
  const prefix = generationTail(lastGenText);
  if (!prefix) { status("genStatus", window.NF_I18N?.t("forms.cannotContinue") || "Nothing to continue from", true); return; }
  try{
    continueGenerateBtn.disabled=true;const cancelBtn=$("cancelGenerate");if(cancelBtn)cancelBtn.disabled=false;
    status("genStatus", window.NF_I18N?.t("app.continuing") || "Continuing...");
    const requestUid="ui-"+Date.now()+"-"+Math.random().toString(16).slice(2);uiState.activeRequestUid=requestUid;
    const d=await api("/api/generate",{branch_uid:uiState.branch,target_type:uiState.targetType,target_uid:uiState.targetUid,prompt:prompt.value.trim(),mode:$("mode").value,pov_char:$("generatePov")?.value.trim()||null,output_lang:$("generateOutputLang")?.value.trim()||projectOutputLangDefault()||null,preset_uid:effectiveGenerateValues(uiState.targetType).presetUid||null,preset_role:effectiveGenerateValues(uiState.targetType).presetRole||null,selected_draft_uid:null,request_uid:requestUid,profile_override:getRuntimeProfileOverride(),continue_from_draft_uid:lastGenDraftUid,continue_prefix:prefix});
    if(!isNavigationContextCurrent(uiState,{branch:uiState.branch,targetType:uiState.targetType,targetUid:uiState.targetUid})||uiState.activeRequestUid!==requestUid)return;
    const regexApplied=d.generation.result?.regex_postprocessing?.applied_rule_indexes||[];
    status("genStatus",(window.NF_I18N?.t("forms.candidateCreated")||"Candidate created")+" · "+(d.generation.result?.draft_uid || (window.NF_I18N?.t("app.ready") || "ready"))+(regexApplied.length?" · "+(window.NF_I18N?.t("editor.regexPost.applied")||"Regex post-processing applied")+" (#"+regexApplied.map(i=>i+1).join(", #")+")":""));
    await loadDrafts();await details.loadTimeline();
    lastGenDraftUid=null;lastGenText="";lastGenTruncated=false;showContinueButton(false);
  }catch(e){
    if(uiState.activeRequestUid===requestUid){status("genStatus",e.message,true);notify(e.message,true);}
  }finally{
    if(!requestUid||uiState.activeRequestUid===requestUid){continueGenerateBtn.disabled=false;const cancelBtn=$("cancelGenerate");if(cancelBtn)cancelBtn.disabled=true;uiState.activeRequestUid=null;}
  }
};

// Planner vectors (Phase 4 backlog #6): run the Planner agent role, parse its
// report into up to 4 one-line direction chips, clicking a chip inserts it into
// the generation instruction. Ephemeral — not persisted, resets on target/branch change.
function plannerVectorsClear(){
  const list=$("plannerVectorsList"); if(!list) return;
  list.replaceChildren();
  const panel=$("plannerVectors"); if(panel) panel.hidden=true;
  const st=$("plannerVectorsStatus"); if(st) st.textContent="";
}
function plannerVectorsRender(lines){
  const list=$("plannerVectorsList"); if(!list) return;
  list.replaceChildren();
  const panel=$("plannerVectors"); if(panel) panel.hidden=false;
  const count=Math.min(lines.length,4);
  if(!count){ const st=$("plannerVectorsStatus"); if(st) st.textContent=window.NF_I18N?.t("editor.generate.plannerVectors.empty")||"No directions returned"; return; }
  for(let i=0;i<count;i++){
    const text=String(lines[i]||"").trim(); if(!text) continue;
    const chip=document.createElement("button");
    chip.type="button"; chip.className="secondary planner-vector-chip";
    chip.textContent=text;
    chip.title=window.NF_I18N?.t("editor.generate.plannerVectors.insert")||"Insert into instruction";
    chip.addEventListener("click",()=>{
      const prompt=$("prompt"); if(!prompt) return;
      const val=prompt.value; const pos=prompt.selectionStart??0;
      prompt.value=val.slice(0,pos)+(pos?(" "):"")+text+(pos<val.length?(" "):"")+val.slice(pos);
      prompt.dispatchEvent(new Event("input",{bubbles:true}));
      prompt.focus();
    });
    list.append(chip);
  }
}
async function runPlannerVectors(){
  if(!uiState.branch){ notify(window.NF_I18N?.t("forms.selectBranch")||"Select a branch first",true); return; }
  const btn=$("plannerVectorsRun"); const st=$("plannerVectorsStatus"); const panel=$("plannerVectors");
  if(btn) btn.disabled=true; if(st) st.textContent=window.NF_I18N?.t("editor.generate.plannerVectors.running")||"Building scene directions…";
  plannerVectorsClear();
  const requestUid="planner-"+Date.now()+"-"+Math.random().toString(16).slice(2);
  try{
    const ctx=captureNavigationContext(uiState);
    const genValues=effectiveGenerateValues(ctx.targetType);
    await api("/api/agent-roles/run",{role_id:"planner",branch_uid:ctx.branch,prompt:"Propose 3–4 one-line directions for developing the current scene. Return only short direction lines, no prose, no structural tags.",target_type:ctx.targetType,target_uid:ctx.targetUid||null,source_draft_uid:null,mode:$("mode")?.value||"Universal",pov_char:genValues.pov||null,output_lang:genValues.outputLang||null,preset_uid:null,preset_role:genValues.presetRole||null,request_uid:requestUid,profile_override:getRuntimeProfileOverride(),include_notes:true,include_beats:false,stream:false});
    if(!isNavigationContextCurrent(uiState,ctx))return;
    let completed=false;
    for(let tick=0;tick<60 && !completed;tick++){
      await new Promise(resolve=>setTimeout(resolve,500));
      const d=await api("/api/agent-roles/status?request_uid="+encodeURIComponent(requestUid));
      if(!isNavigationContextCurrent(uiState,ctx))return;
      const job=d.job;
      if(job.state==="completed"){ completed=true; const result=job.agent_role||{}; const report=result.report||result.result?.report||""; const lines=String(report).split(/\r?\n/).map(s=>s.trim()).filter(Boolean); plannerVectorsRender(lines); if(st) st.textContent=lines.length?(""+lines.length+" "+(window.NF_I18N?.t("editor.generate.plannerVectors.insert")||"directions")):window.NF_I18N?.t("editor.generate.plannerVectors.empty")||"No directions returned"; }
      else if(job.state==="failed"||job.state==="cancelled"){ throw new Error(job.error?.message||(job.state==="cancelled"?(window.NF_I18N?.t("agents.roleExecutionCancelled")||"Role execution cancelled"):(window.NF_I18N?.t("agents.roleExecutionFailed")||"Role execution failed"))); }
    }
    if(!completed) throw new Error(window.NF_I18N?.t("editor.generate.plannerVectors.error")||"Planner vectors unavailable");
  }catch(e){ if(st) st.textContent=e.message; if(panel) panel.hidden=false; notify(e.message,true); }finally{ if(btn) btn.disabled=false; }
}
$("plannerVectorsRun")?.addEventListener("click",runPlannerVectors);

// Instruction history + quick directive chips (Phase 4 backlog #3): last up to
// 15 non-empty generation instructions stored in localStorage (dedupe adjacent
// repeats, recorded on launch, cleared per UI action, never persisted to
// server), plus localized quick directive chips inserted at caret.
const PROMPT_HISTORY_KEY = "nf_prompt_history";
const PROMPT_HISTORY_MAX = 15;
let promptHistory = [];
let promptHistoryIndex = -1;

function promptHistoryLoad(){
  try{
    const raw = localStorage.getItem(PROMPT_HISTORY_KEY);
    if(raw){ const parsed = JSON.parse(raw); promptHistory = Array.isArray(parsed) ? parsed : []; }
  }catch{ promptHistory = []; }
  promptHistoryIndex = promptHistory.length - 1;
  promptHistoryRender();
}
function promptHistorySave(){
  try{ localStorage.setItem(PROMPT_HISTORY_KEY, JSON.stringify(promptHistory.slice(0, PROMPT_HISTORY_MAX))); }catch{}
}
function promptHistoryRecord(text){
  if(!text || !text.trim()) return;
  text = text.trim();
  if(promptHistory.length && promptHistory[promptHistory.length - 1] === text) return;
  promptHistory.push(text);
  if(promptHistory.length > PROMPT_HISTORY_MAX) promptHistory = promptHistory.slice(-PROMPT_HISTORY_MAX);
  promptHistoryIndex = promptHistory.length - 1;
  promptHistorySave();
  promptHistoryRender();
}
function promptHistoryRender(){
  const container = $("promptHistory"); if(!container) return;
  container.replaceChildren();
  const row = $("promptHistoryRow"); if(row) row.hidden = !promptHistory.length;
  for(let i = promptHistory.length - 1; i >= 0; i--){
    const chip = document.createElement("button");
    chip.type = "button"; chip.className = "secondary prompt-history-chip";
    chip.textContent = promptHistory[i]; chip.title = promptHistory[i];
    chip.addEventListener("click", () => promptChipInsert(promptHistory[i]));
    container.appendChild(chip);
  }
}
function promptHistoryClear(){
  promptHistory = []; promptHistoryIndex = -1;
  promptHistorySave(); promptHistoryRender();
}
function promptChipInsert(text){
  const prompt = $("prompt"); if(!prompt) return;
  const val = prompt.value; const pos = prompt.selectionStart ?? 0;
  const before = val.slice(0, pos); const after = val.slice(pos);
  const sep1 = before.length && !/\s$/.test(before) ? " " : "";
  const sep2 = after.length && !/^\s/.test(after) ? " " : "";
  prompt.value = before + sep1 + text + sep2 + after;
  prompt.dispatchEvent(new Event("input", { bubbles: true }));
  prompt.focus();
}
function promptHistoryNavigate(delta){
  if(!promptHistory.length) return;
  promptHistoryIndex = Math.min(Math.max(promptHistoryIndex + delta, 0), promptHistory.length - 1);
  const prompt = $("prompt"); if(!prompt) return;
  prompt.value = promptHistory[promptHistoryIndex];
  prompt.dispatchEvent(new Event("input", { bubbles: true }));
  prompt.focus();
}

const PROMPT_QUICK = [
  { key: "editor.generate.quick.continue", text: "Continue the scene" },
  { key: "editor.generate.quick.conflict", text: "Strengthen the conflict" },
  { key: "editor.generate.quick.sensory", text: "Add sensory details" },
  { key: "editor.generate.quick.compress", text: "Compress the paragraph" }
];
function promptQuickRender(){
  const container = $("promptQuickChips"); if(!container) return;
  container.replaceChildren();
  for(const item of PROMPT_QUICK){
    const label = window.NF_I18N?.t(item.key, item.text) || item.text;
    const chip = document.createElement("button");
    chip.type = "button"; chip.className = "secondary prompt-quick-chip";
    chip.textContent = label; chip.title = label;
    chip.addEventListener("click", () => promptChipInsert(label));
    container.appendChild(chip);
  }
}

// Arrow Up/Down inside #prompt cycles history (does not grab editor shortcuts).
$("prompt")?.addEventListener("keydown", (e) => {
  if(e.key === "ArrowUp" && !e.ctrlKey && !e.metaKey && !e.shiftKey && !e.altKey){
    e.preventDefault(); promptHistoryNavigate(-1);
  } else if(e.key === "ArrowDown" && !e.ctrlKey && !e.metaKey && !e.shiftKey && !e.altKey){
    e.preventDefault(); promptHistoryNavigate(1);
  }
});

$("promptHistoryClear")?.addEventListener("click", promptHistoryClear);

// Context Inspector / Prompt X-Ray (Phase 4 backlog #2): per-launch ephemeral
// mutes of context source blocks, refresh, and a Dry-Run of the assembled
// system prompt. Nothing is persisted; mutes live in memory only.
const contextInspectorMuted = new Set();

function contextInspectorMutedBadge(){
  const el=$("contextInspectorMutedCount"); if(!el) return;
  const n=contextInspectorMuted.size;
  el.textContent=n?(window.NF_I18N?.t("inspector.checks.context.muted")||"{count} muted").replace("{count}",n):"";
}

async function contextInspectorFetch(){
  if(!uiState.branch){ notify(window.NF_I18N?.t("forms.selectBranch")||"Select a branch first",true); return null; }
  const ctx=captureNavigationContext(uiState);
  const qs=new URLSearchParams();
  qs.set("branch_uid",ctx.branch);
  qs.set("target_type",ctx.targetType);
  if(ctx.targetUid)qs.set("target_uid",ctx.targetUid);
  qs.set("mode",$("mode")?.value||"Universal");
  const muted=[...contextInspectorMuted].join(",");
  if(muted)qs.set("muted",muted);
  return api("/api/context/preview?"+qs.toString());
}

function contextInspectorKey(b){
  return String(b._source_id||b.record_uid||b.field_path||"");
}

function contextInspectorRender(d){
  const container=$("contextInspectorBlocks"); if(!container) return;
  container.replaceChildren();
  const blocks=d.blocks||[];
  if(!blocks.length){ const empty=document.createElement("div"); empty.className="muted"; empty.textContent=window.NF_I18N?.t("inspector.checks.context.empty")||"No context blocks returned"; container.append(empty); contextInspectorMutedBadge(); return; }
  for(const b of blocks){
    const row=document.createElement("div"); row.className="context-block-row";
    const key=contextInspectorKey(b); const muted=contextInspectorMuted.has(key);
    const layer=document.createElement("span"); layer.className="context-layer muted"; layer.textContent=String(b._layer||"");
    const source=document.createElement("span"); source.className="context-source muted"; source.textContent=esc(String(b.record_uid||b.field_path||""));
    const value=document.createElement("div"); value.className="context-value"; value.textContent=esc(String(b.now_value||""));
    const btn=document.createElement("button"); btn.type="button"; btn.className="secondary";
    btn.textContent=muted?(window.NF_I18N?.t("inspector.checks.context.unmute")||"Unmute"):(window.NF_I18N?.t("inspector.checks.context.mute")||"Mute this launch");
    btn.addEventListener("click",()=>{
      if(muted)contextInspectorMuted.delete(key); else contextInspectorMuted.add(key);
      contextInspectorMutedBadge(); void contextInspectorOpen();
    });
    row.append(layer,source,value,btn);
    container.append(row);
  }
  contextInspectorMutedBadge();
}

async function contextInspectorOpen(){
  const dlg=$("contextInspector"); if(!dlg) return;
  const blocksBox=$("contextInspectorBlocks"); if(blocksBox) blocksBox.replaceChildren();
  const details=$("contextInspectorDryRunDetails"); if(details) details.hidden=true;
  dlg.showModal?.();
  try{
    const res=await contextInspectorFetch();
    if(!res||!res.ok) return;
    contextInspectorRender(res.preview||res);
  }catch(e){ notify(e.message||window.NF_I18N?.t("inspector.checks.context.error")||"Context inspector unavailable",true); }
}

function contextInspectorDryRunToggle(show){
  const details=$("contextInspectorDryRunDetails"); if(!details) return;
  if(show===undefined)show=!details.hidden;
  details.hidden=!show;
}

async function contextInspectorDryRun(){
  const dlg=$("contextInspector"); if(!dlg||!dlg.open) return;
  try{
    const res=await contextInspectorFetch();
    if(!res||!res.ok) return;
    const out=$("contextInspectorDryRunOutput"); if(out) out.textContent=(res.preview||res).full||"";
    contextInspectorDryRunToggle(true);
  }catch(e){ notify(e.message,true); }
}

async function contextInspectorClearMute(){
  contextInspectorMuted.clear(); contextInspectorMutedBadge(); await contextInspectorOpen();
}

async function contextInspectorCopyPrompt(){
  const out=$("contextInspectorDryRunOutput"); if(!out||!out.textContent) return;
  try{ await copyTextSafe(out.textContent); notify(window.NF_I18N?.t("agents.copied")||"Copied"); }catch(e){ notify(e.message,true); }
}

$("contextInspectorBtn")?.addEventListener("click",contextInspectorOpen);
$("contextInspectorClose")?.addEventListener("click",()=>{ const d=$("contextInspector"); if(d) d.close?.(); });
$("contextInspectorRefresh")?.addEventListener("click",contextInspectorOpen);
$("contextInspectorDryRun")?.addEventListener("click",contextInspectorDryRun);
$("contextInspectorClearMute")?.addEventListener("click",contextInspectorClearMute);
$("contextInspectorCopyPrompt")?.addEventListener("click",contextInspectorCopyPrompt);
const refreshTimelineBtn = $("refreshTimeline"); if (refreshTimelineBtn) refreshTimelineBtn.onclick=()=>details.loadTimeline();

workspace.applyWritingView();
if(uiState.writingView==="timeline")details.loadChapterBoard().catch(e=>{});
if(uiState.writingView==="corkboard")corkboardFeature.loadCorkboard().catch(e=>{});
if(uiState.writingView==="plotgrid")plotGridFeature.loadPlotGrid().catch(e=>{});
if(uiState.writingView==="branchgraph")branchGraphFeature.loadBranchGraph().catch(e=>{});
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
const toggleNavigatorBtn = $("toggleNavigator"); if (toggleNavigatorBtn) toggleNavigatorBtn.onclick = () => {
  $("workspace").classList.toggle("nav-collapsed");
  syncPaneToggleButtons();
  workspace.saveUIPrefs();
};
const toggleInspectorBtn = $("toggleInspector"); if (toggleInspectorBtn) toggleInspectorBtn.onclick = () => {
  $("workspace").classList.toggle("inspector-collapsed");
  syncPaneToggleButtons();
  workspace.saveUIPrefs();
};
const restoreNavigatorBtn = $("restoreNavigator"); if (restoreNavigatorBtn) restoreNavigatorBtn.onclick = () => {
  $("workspace").classList.remove("nav-collapsed");
  syncPaneToggleButtons();
  workspace.saveUIPrefs();
};
const restoreInspectorBtn = $("restoreInspector"); if (restoreInspectorBtn) restoreInspectorBtn.onclick = () => {
  $("workspace").classList.remove("inspector-collapsed");
  syncPaneToggleButtons();
  workspace.saveUIPrefs();
};
const zenToggleBtn = $("zenToggle"); if (zenToggleBtn) zenToggleBtn.onclick = () => {
  $("workspace").classList.toggle("zen-mode");
  syncPaneToggleButtons(); // zen hides both panes: inert must follow
  workspace.saveUIPrefs();
};
const themeSelectEl = $("themeSelect"); if (themeSelectEl) themeSelectEl.onchange = () => {
  document.documentElement.dataset.theme = themeSelectEl.value;
  editorStyleApply?.();
  workspace.saveUIPrefs();
};
const langSelectEl = $("langSelect"); if (langSelectEl) langSelectEl.onchange = async () => { await setLang(langSelectEl.value); };
$("settingsBtn")?.addEventListener("click", () => {
  const d = $("settingsDialog");
  if (d) d.showModal?.();
});
$("settingsClose")?.addEventListener("click", () => {
  const d = $("settingsDialog");
  if (d) d.close?.();
});
$("presetsBtn")?.addEventListener("click", async () => {
  const d = $("presetsDialog");
  if (!d || d.open) return;
  const host = $("presetModules");
  if (host) host.querySelectorAll("details.preset-group[open]").forEach(el => el.open = false);
  d.showModal?.();
  await presetsFeature.refresh();
});
$("presetsClose")?.addEventListener("click", () => {
  const d = $("presetsDialog");
  if (d) d.close?.();
});
$("presetsCloseHeader")?.addEventListener("click", () => {
  const d = $("presetsDialog");
  if (d) d.close?.();
});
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
    stylePop.style.setProperty('--pop-x', Math.max(8, Math.min(r.right - w, window.innerWidth - w - 8)) + "px");
stylePop.style.setProperty('--pop-y', Math.max(8, top) + "px");
  });
})();
// Legacy Aa popover fallback (no Popover API). Without the API the
// popover="auto" panel would render in-flow and never open; gate on the API
// so modern browsers keep the native top-layer/popovertarget behavior.
// Feature-detected, no User-Agent sniffing.
(function aaPopoverFallback() {
  const pop = $("editorStylePopover");
  const btn = document.querySelector('[popovertarget="editorStylePopover"]');
  if (!pop || !btn || typeof pop.showPopover === "function") return;
  let open = false;
  const place = () => {
    const r = btn.getBoundingClientRect();
    const w = pop.offsetWidth || 270;
    const h = pop.offsetHeight || 320;
    const top = Math.min(r.bottom + 6, window.innerHeight - h - 8);
    pop.style.setProperty("--pop-x", Math.max(8, Math.min(r.right - w, window.innerWidth - w - 8)) + "px");
    pop.style.setProperty("--pop-y", Math.max(8, top) + "px");
  };
  const onDoc = (e) => { if (!pop.contains(e.target)) close(); };
  const onKey = (e) => { if (e.key === "Escape") { close(); btn.focus(); } };
  function close() {
    open = false;
    pop.hidden = true;
    pop.style.display = "none";
    btn.setAttribute("aria-expanded", "false");
    document.removeEventListener("pointerdown", onDoc, true);
    document.removeEventListener("keydown", onKey, true);
  }
  btn.setAttribute("aria-expanded", "false");
  pop.hidden = true;
  pop.style.display = "none";
  btn.addEventListener("click", (e) => {
    e.preventDefault();
    if (open) { close(); return; }
    open = true;
    pop.hidden = false;
    pop.style.display = "block";
    btn.setAttribute("aria-expanded", "true");
    place();
    document.addEventListener("pointerdown", onDoc, true);
    document.addEventListener("keydown", onKey, true);
  });
  window.addEventListener("resize", () => { if (open) place(); });
})();
(async () => {
  renderBreadcrumb();
  initEditor();
  await statusboard.health();
  await statusboard.loadRuntimeProfiles();
  try {
    await loadBranches();
    refreshAuthorVoiceSample();
    promptHistoryLoad();
    promptQuickRender();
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

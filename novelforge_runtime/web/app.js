import { api } from "./modules/api.js";
import { state as uiState, UI_STORAGE_KEY, readUIPreferences, writeUIPreferences, captureNavigationContext, isNavigationContextCurrent, advanceNavigationContext } from "./modules/state.js";
import { createNavigator } from "./modules/navigator.js";
import { createEditor } from "./modules/editor.js";
import { createAgentFeature } from "./modules/agents.js";
import { createEntityFeature } from "./modules/entities.js";
import { createMentionFeature } from "./modules/mentions.js";
import { createCanonFeature } from "./modules/canon.js";
import { createWorkspaceFeature } from "./modules/workspace.js";
import { createI18n } from "./modules/i18n.js";
import { handleWorkspaceShortcut } from "./modules/shortcuts.js";
import { $, esc, status, findingTone, findingCards, canonRecordMarkup, withLock } from "./modules/dom.js";
import "./diff.js";

let editorInstance=null;
let editorLanguage="en";
let editorStyleApply=null;
function getEditorContent(){return editorInstance?editorInstance.getMarkdown():""}
function setEditorContent(markdown){
  if(editorInstance){
    editorInstance.setMarkdown(markdown||"");
    uiState.editorOriginalContent = markdown || "";
    uiState.editorDirty = false;
  }
}
function updateEditorWordCount(){
  const text=(editorInstance?editorInstance.getText():"").trim();
  const count=text?text.split(/\s+/).filter(Boolean).length:0;
  $("editorWordCount").textContent=window.NF_I18N?window.NF_I18N.t("app.editorWordCount",{count}):count.toLocaleString()+" words · editor buffer";
  // Track unsaved changes
  const currentContent = getEditorContent();
  const wasDirty = uiState.editorDirty;
  uiState.editorDirty = currentContent !== uiState.editorOriginalContent;
  if (wasDirty !== uiState.editorDirty) updateUnsavedMarkers();
  renderTarget();
}
function updateUnsavedMarkers(){
  const hierarchy = $("hierarchy");
  if (!hierarchy) return;
  hierarchy.querySelectorAll("[data-target]").forEach(btn => {
    const type = btn.dataset.target;
    const uid = btn.dataset.id;
    const item = btn.closest(".item");
    if (!item) return;
    let marker = item.querySelector(".pill.unsaved");
    const shouldShow = uiState.targetType === type && uiState.targetUid === uid && uiState.editorDirty;
    if (shouldShow && !marker) {
      marker = document.createElement("span");
      marker.className = "pill unsaved";
      marker.title = window.NF_I18N?.t("editor.unsaved") || "Unsaved";
      marker.textContent = "●";
      const topline = item.querySelector(".topline");
      if (topline) topline.appendChild(marker);
    } else if (!shouldShow && marker) {
      marker.remove();
    }
  });
}
function checkUnsavedChanges(){
  return uiState.editorDirty && getEditorContent().trim().length > 0;
}
window.addEventListener("beforeunload", (e) => {
  if (checkUnsavedChanges()) {
    e.preventDefault();
    e.returnValue = "";
    return "";
  }
});
function initEditor(){if(editorInstance)return;try{if(editorLanguage==="uk"&&window.AutumnNoteLocale_uk)AutumnNote.registerLocale("uk",window.AutumnNoteLocale_uk);if(editorLanguage==="ru"&&window.AutumnNoteLocale_ru)AutumnNote.registerLocale("ru",window.AutumnNoteLocale_ru);editorInstance=AutumnNote.create("#editor",{placeholder: window.NF_I18N?.t("app.editorPlaceholder") || "Select a Candidate to inspect or edit its text…",height:300,bubbleToolbar:true,codeHighlight:false,useFontAwesome:false,fontAwesomeAutoInject:false,lang:editorLanguage,mention:{trigger:"@",minChars:0,maxResults:10,debounce:80,onSearch:(query)=>{const q=query.toLowerCase();return mentions.getItems().filter(x=>(x.id+" "+x.label).toLowerCase().includes(q)).map(x=>({id:x.id,label:x.label+" ("+x.kind+")"}))},onInsert:(item)=>"@"+item.id+" "},onChange:()=>updateEditorWordCount()})}catch(e){editorInstance=null;status("editorWordCount","Editor unavailable: "+e.message,true)}}
const EDITOR_PRESETS={theme:{bg:"var(--panel)",fg:"var(--text)",bar:"var(--panel2)"},sepia:{bg:"#f8f1e5",fg:"#352c22",bar:"#eee4d4"},paper:{bg:"#fcfbf8",fg:"#202634",bar:"#f0f2f6"},slate:{bg:"#1b1e26",fg:"#edf0f6",bar:"#222631"},oled:{bg:"#0d0f12",fg:"#e2e6ee",bar:"#161920"}}
function initEditorStyleCustomizer(){const defaults={bg:"theme",font:"ui-serif, Georgia, serif",size:16,line:"1.75",width:"100%",lang:"en"};let cfg={...defaults};try{cfg={...defaults,...JSON.parse(localStorage.getItem("nf_editor_style")||"{}")}}catch(e){}const apply=()=>{const p=EDITOR_PRESETS[cfg.bg]||EDITOR_PRESETS.theme;const root=document.documentElement.style;root.setProperty("--ed-font",cfg.font);root.setProperty("--ed-size",cfg.size+"px");root.setProperty("--ed-line",cfg.line);root.setProperty("--ed-max-w",cfg.width);editorLanguage=["uk","ru"].includes(cfg.lang)?cfg.lang:"en";if(editorInstance){if(editorLanguage==="uk"&&window.AutumnNoteLocale_uk)AutumnNote.registerLocale("uk",window.AutumnNoteLocale_uk);if(editorLanguage==="ru"&&window.AutumnNoteLocale_ru)AutumnNote.registerLocale("ru",window.AutumnNoteLocale_ru);editorInstance.updateOptions({lang:editorLanguage,themeVars:{bg:p.bg,text:p.fg,"bg-toolbar":p.bar,"statusbar-bg":p.bar,"line-height":cfg.line}})}try{localStorage.setItem("nf_editor_style",JSON.stringify(cfg))}catch(e){}};editorStyleApply=apply;const bind=(id,key)=>{const el=$(id);if(!el)return;el.value=cfg[key];el.addEventListener("input",()=>{cfg[key]=el.value;apply()})};bind("cfgEditorBg","bg");bind("cfgEditorFont","font");bind("cfgEditorSize","size");bind("cfgEditorLine","line");bind("cfgEditorWidth","width");bind("cfgEditorLang","lang");const reset=$("btnResetEditorStyle");if(reset)reset.onclick=()=>{cfg={...defaults};["cfgEditorBg","cfgEditorFont","cfgEditorSize","cfgEditorLine","cfgEditorWidth","cfgEditorLang"].forEach((id,i)=>{const el=$(id);if(el)el.value=cfg[["bg","font","size","line","width","lang"][i]]});apply()};apply()}

async function health(){try{const h=await api("/api/health");const p=h.provider||h.koboldcpp||{id:"unknown",ok:false};const version=p.version_info?.available&&p.version_info.version?window.NF_I18N?.t("app.koboldCppVersion") || " · KoboldCpp v"+p.version_info.version:"";$("connection").textContent=(window.NF_I18N?.t("status.adapterReady") || "Adapter ready")+" · "+p.id+" "+(p.ok?(window.NF_I18N?.t("status.connected") || "connected"):(window.NF_I18N?.t("status.offline") || "offline"))+version;$("connection").className="status "+(p.ok?"good":"bad");$("diagnosticsOutput").textContent=(h.diagnostics?.events||[]).map(x=>JSON.stringify(x)).join("\n")||(window.NF_I18N?.t("status.noRuntimeRequests") || "No Runtime requests recorded yet.")}catch(e){$("connection").textContent=e.message;$("connection").className="status bad"}}
$("testProvider").onclick=async()=>{
 const button=$("testProvider");button.disabled=true;status("providerTestStatus", window.NF_I18N?.t("app.sendingTestRequest") || "Sending a minimal test request…");
 try{
  const result=await api("/api/provider/test",{}),probe=result.provider_test||{};
  status("providerTestStatus",probe.ok?(window.NF_I18N?.t("status.modelResponded") || "Model responded")+" · "+probe.provider+" · "+probe.elapsed_ms+" ms":(window.NF_I18N?.t("status.modelDidNotReturn") || "Model did not return text")+" · "+(probe.error_type||"empty response"),!probe.ok);
 }catch(error){status("providerTestStatus",(window.NF_I18N?.t("status.providerTestFailed") || "Provider test failed")+" · "+error.message,true)}
 finally{button.disabled=false}
};
function clearTargetDetails(){
 uiState.details=null;
 ["metaTitle","metaPov","metaLocation","metaTime","outline","continuityJson","noteContent","beatContent"].forEach(id=>{if($(id))$(id).value=""});
 ["notesList","beatsList","continuity-requires","continuity-establishes","continuity-requires_presence","continuity-establishes_presence","continuity-arrivals","continuity-departures","continuity-requires_events","continuity-establishes_events","continuity-event_links"].forEach(id=>{if($(id))$(id).innerHTML=""});
 ["detailsStatus","sceneTimeline","locationTimelineOutput","eventLinksOutput","impactOutput","contextOutput","editorialOutput","auditOutput"].forEach(id=>{if($(id))$(id).textContent=""});
}
async function cancelActiveRoleForNavigation(){const generationUid=uiState.activeRequestUid;uiState.activeRequestUid=null;if(generationUid){try{await api("/api/generate/cancel",{request_uid:generationUid})}catch(e){}}uiState.pipelineCancelRequested=true;const pipelineUid=uiState.activePipelineRequestUid;if(pipelineUid){try{await api("/api/agent-roles/cancel",{request_uid:pipelineUid})}catch(e){}}const uid=uiState.activeRoleRequestUid;uiState.activeRoleRequestUid=null;if(uid){try{await api("/api/agent-roles/cancel",{request_uid:uid})}catch(e){}}$("runAgentRole").disabled=false;$("cancelAgentRole").disabled=true;$("agentRoleProgress").classList.add("hidden");uiState.currentAgentRequestUid=null;$("saveAgentReport").hidden=true;$("agentRoleOutput").innerHTML='<div class="empty">Select a branch and target, then run a role.</div>';status("agentRoleStatus", window.NF_I18N?.t("app.agentRoleStatus.cleared") || "Agent output cleared for the new writing context")}
const editor=createEditor({api,$,esc,status,state:uiState,captureNavigationContext,isNavigationContextCurrent,updateEditorWordCount,diff:window.NovelForgeDiff,getEditorContent,setEditorContent,showEditor:()=>setWritingView("editor")});
const {loadDrafts,draftAction,renderCandidateDiff}=editor;
editor.bind();
function clearEditorSelection(){editor.clearSelection()}
const uiKey=UI_STORAGE_KEY;
const canon=createCanonFeature({$,api,state:uiState,esc,status,i18n,editor,loadBranches,canonRecordMarkup});
const workspace=createWorkspaceFeature({$,state:uiState,uiKey,UI_STORAGE_KEY,readUIPreferences,writeUIPreferences});
const navigator=createNavigator({api,$,esc,status,state:uiState,selectBranch,saveUIPrefs:()=>workspace.saveUIPrefs(),clearTargetDetails,clearEditorSelection,updateEditorWordCount,cancelActiveRoleForNavigation,loadDrafts,loadDetails,loadCanonProposals:()=>canon.canon.loadCanonProposals(),loadTimeline,loadChapterBoard,advanceNavigationContext,ask:message=>window.prompt(message),setEditorContent});
const {loadBranches,loadHierarchy,addHierarchy,selectHierarchyTarget,loadDocuments,selectDocument,renderTarget}=navigator;
const agents=createAgentFeature({api,$,esc,status,state:uiState,captureNavigationContext,isNavigationContextCurrent,loadDrafts,loadDetails,loadCanonProposals:()=>canon.canon.loadCanonProposals(),openDraft:editor.openDraft,showEditor:()=>setWritingView("editor"),getRuntimeProfileOverride});
const {loadAgentReports}=agents;
agents.bind();
const entities=createEntityFeature({$,esc});
const mentions=createMentionFeature({$,api,state:uiState,esc,status,entities,captureNavigationContext,isNavigationContextCurrent});
entities.bind();
mentions.bind();
canon.bind();
workspace.bind();
workspace.bind();
const i18n=createI18n({$,state:uiState});
try { await i18n.init(); } catch (e) { console.warn("[i18n] init failed:", e.message); }
window.NF_I18N=i18n;
async function setLang(lang){if(!(await i18n.setLang(lang))){$("langSelect").value=i18n.getLang();return;}i18n.refresh();continuityDefinitions=buildContinuityDefinitions();if(uiState.details){renderContinuityForm((()=>{try{return JSON.parse(uiState.details.state?.metadata||"{}").continuity_review||{}}catch{return{}}})())}updateEditorWordCount();refreshWorkspaceStatus();health();if(uiState.branch){loadDrafts();canon.canon.loadCanonProposals();loadAgentReports();if(uiState.targetType==="chapter"||uiState.targetType==="scene"){loadTimeline();loadChapterBoard()}}workspace.saveUIPrefs()}
$("loadLocationTimeline").onclick=async()=>{try{if(!uiState.branch)throw new Error(i18n.t("app.selectBranchFirst"));const character=$("locationTimelineCharacter").value.trim();if(!character)throw new Error(i18n.t("app.selectBranchFirst"));const q="/api/continuity/locations?branch_uid="+encodeURIComponent(uiState.branch)+"&character_uid="+encodeURIComponent(character)+"&book_uid="+encodeURIComponent($("locationTimelineBook").value.trim()),d=await api(q),t=d.timeline;$("locationTimelineOutput").innerHTML='<div class="item"><b>'+esc(t.timeline.length)+' '+i18n.t('common.transitions')+'</b><p class="muted">'+i18n.t('common.currentLocations')+': '+esc(t.current_locations.join(", ")||i18n.t("common.none"))+' · '+i18n.t('common.stateKnown')+': '+esc(t.location_state_known?i18n.t("common.yes"):i18n.t("common.no"))+' · '+i18n.t('common.declarationsComplete')+': '+esc(t.location_state_complete?i18n.t("common.yes"):i18n.t("common.no"))+'</p></div>'+(t.metadata_issues||[]).map(x=>'<article class="item finding-warning"><b>⚠ '+i18n.t('common.incompleteMetadata')+'</b><p>'+esc(x.message)+'</p><p class="muted">Scene: '+esc(x.scene_uid)+'</p></article>').join("")+'<div class="timeline">'+t.timeline.map(x=>'<article class="timeline-item"><span class="timeline-dot"></span><b>'+esc(x.scene_title)+'</b><p class="muted">'+esc(x.book_title)+' · '+esc(x.chapter_title)+'</p><p>'+esc(x.story_time_anchor||i18n.t("common.timeNotSet"))+'</p><p>'+esc(x.evidence.map(e=>e.action+" · "+e.location_uid).join("; "))+'</p><p class="muted">'+i18n.t('common.afterScene')+': '+esc(x.locations_after_scene.join(", ")||i18n.t("common.none"))+' · '+esc(x.scene_uid)+'</p></article>').join("")+'</div>'}catch(e){$("locationTimelineOutput").textContent=e.message}};
$("loadEventLinks").onclick=async()=>{try{if(!uiState.branch)throw new Error(i18n.t("app.selectBranchFirst"));const q="/api/continuity/events?branch_uid="+encodeURIComponent(uiState.branch)+"&event_id="+encodeURIComponent($("eventLinkFilter").value.trim()),d=await api(q),t=d.timeline;$("eventLinksOutput").innerHTML='<div class="item"><b>'+esc(t.link_count)+' '+i18n.t('common.eventLinks')+'</b><p class="muted">'+i18n.t('common.authorDeclarationsOnly')+'</p></div>'+(t.metadata_issues||[]).map(x=>'<article class="item finding-warning"><b>⚠ '+i18n.t('common.incompleteMetadata')+'</b><p>'+esc(x.message)+'</p><p class="muted">Scene: '+esc(x.scene_uid)+'</p></article>').join("")+'<div class="timeline">'+t.links.map(x=>'<article class="timeline-item"><span class="timeline-dot"></span><b>'+esc(x.event_id)+' · '+esc(x.link_type)+'</b><p>'+esc([x.character_uid&&i18n.t("common.character")+" "+x.character_uid,x.location_uid&&i18n.t("common.location")+" "+x.location_uid,x.story_time&&i18n.t("common.time")+" "+x.story_time,x.relationship].filter(Boolean).join(" · ")||i18n.t("common.onlyEventLink"))+'</p><p class="muted">'+esc(x.book_title)+' · '+esc(x.chapter_title)+' · '+esc(x.scene_title)+' · '+esc(x.scene_uid)+'</p></article>').join("")+'</div>'}catch(e){$("eventLinksOutput").textContent=e.message}};
$("runImpactAnalysis").onclick=async()=>{try{if(!uiState.branch||!uiState.targetUid||!["scene","chapter"].includes(uiState.targetType))throw new Error(i18n.t("app.selectTargetFirst"));const q="/api/impact?branch_uid="+encodeURIComponent(uiState.branch)+"&target_type="+encodeURIComponent(uiState.targetType)+"&target_uid="+encodeURIComponent(uiState.targetUid),d=await api(q),a=d.impact,labels={direct_source:i18n.t("common.directDependency"),context_reference:i18n.t("common.contextReference"),downstream_source:i18n.t("common.dependentMaterial"),branch_scope_unknown:i18n.t("common.branchScopeUnknown"),not_stale:i18n.t("common.notStale")};$("impactOutput").innerHTML='<div class="item"><b>'+esc(a.affected_scene_count)+' '+i18n.t('common.affectedScenes')+'</b><p class="muted">'+i18n.t('common.reports')+': '+esc(Object.entries(a.report_counts||{}).map(([k,v])=>k+": "+v).join(" · "))+' · '+i18n.t('common.modelNotCalled')+'</p></div><h3>'+i18n.t('common.continuityCheck')+'</h3>'+a.continuity.map(x=>'<article class="item"><b>'+esc(x.scene_title)+'</b><p class="muted">'+esc(x.chapter_title)+' · '+esc(x.story_time_anchor||i18n.t("common.timeNotSet"))+' · '+esc(x.finding_count)+' '+i18n.t('common.findings')+'</p>'+findingCards(x.findings,i18n.t("common.noDeclarationViolations"))+'</article>').join("")+'<h3>'+i18n.t('common.savedAgentReports')+'</h3>'+a.reports.map(x=>'<article class="item"><b>'+esc(x.role_id)+' · '+esc(labels[x.impact]||x.impact)+'</b><p class="muted">'+esc(x.report_uid)+' · '+esc((x.stale_reasons||[]).join(", ")||i18n.t("common.none"))+'</p></article>').join("")}catch(e){$("impactOutput").textContent=e.message}};
async function selectBranch(uid){if(uid!==uiState.branch||uiState.targetUid!==null||uiState.activeRequestUid||uiState.activeRoleRequestUid||uiState.activePipelineRequestUid){const navigationEpoch=advanceNavigationContext(uiState);await cancelActiveRoleForNavigation();if(uiState.navigationEpoch!==navigationEpoch)return}uiState.branch=uid;uiState.documentUid=null;uiState.targetType='freeform';uiState.targetUid=null;workspace.saveUIPrefs();editor.resetForBranch();uiState.currentAgentRequestUid=null;clearTargetDetails();setEditorContent("");updateEditorWordCount();$("drafts").innerHTML='<div class="empty">Select a document to view its Candidates.</div>';$("draftCount").textContent=window.NF_I18N?window.NF_I18N.t("inspector.candidates.count",{count:0}):"0 versions";$("agentSourceDraft").innerHTML='<option value="">Select source Candidate…</option>';$("revision").innerHTML='<option value="">New generation (no revision source)</option>';$("compareA").innerHTML="";$("compareB").innerHTML="";$("diffOutput").innerHTML='<div class="empty">Choose two Candidates to compare.</div>';$("agentRoleOutput").innerHTML='<div class="empty">Select a target, then run an Agent Role.</div>';$("saveAgentReport").hidden=true;renderTarget();await loadBranches();await loadHierarchy();await mentions.loadContinuityIndex();await loadDocuments();await canon.canon.loadCanonProposals();await loadAgentReports()}

let commandItems=[],commandIndex=0,searchTimer=null;
function buildCommandItems(){commandItems=[
 {label: window.NF_I18N?.t("commands.openEditor") || "Open Editor",hint: window.NF_I18N?.t("commands.writingSurface") || "Writing Surface",run:()=>setWritingView("editor")},
 {label:window.NF_I18N?.t("commands.openDiff")||"Open Diff",hint:window.NF_I18N?.t("commands.compareCandidates")||"Compare Candidates",run:()=>setWritingView("diff")},
 {label:window.NF_I18N?.t("commands.openTimeline")||"Open Chapter Timeline",hint:window.NF_I18N?.t("commands.sceneBoard")||"Scene Board",run:()=>setWritingView("timeline")},
 {label:window.NF_I18N?.t("commands.runContinuityAudit")||"Run Continuity / Audit Check",hint:window.NF_I18N?.t("commands.deterministicReadonly")||"Deterministic · read-only",run:()=>{workspace.setInspectorTab("checks");$("runAudit").click()}},
 {label:window.NF_I18N?.t("commands.extractCanonProposals")||"Extract Canon Proposals",hint:window.NF_I18N?.t("commands.fromSelectedCandidate")||"From selected Candidate",run:()=>{workspace.setInspectorTab("scene");$("extractCanon").click()}},
 {label:window.NF_I18N?.t("commands.switchTheme")||"Switch Theme",hint:"Obsidian → Paper → Sepia",run:()=>{const v=["obsidian","paper","sepia"],i=v.indexOf($("themeSelect").value);$("themeSelect").value=v[(i+1)%v.length];$("themeSelect").dispatchEvent(new Event("change"))}},
 {label:window.NF_I18N?.t("commands.toggleZen")||"Toggle Zen Mode",hint:window.NF_I18N?.t("commands.writingSurface")||"Writing Surface",run:()=>$("zenToggle").click()},
 {label:window.NF_I18N?.t("commands.openAgentsInspector")||"Open Agents Inspector",hint:window.NF_I18N?.t("commands.agentRolesPipelines")||"Agent Roles and Pipelines",run:()=>workspace.setInspectorTab("agents")},
 {label:window.NF_I18N?.t("commands.openCandidatesInspector")||"Open Candidates Inspector",hint:window.NF_I18N?.t("commands.candidateVersions")||"Candidate versions",run:()=>workspace.setInspectorTab("candidates")},
 {label:window.NF_I18N?.t("commands.openChecksInspector")||"Open Checks Inspector",hint:window.NF_I18N?.t("commands.auditContinuity")||"Audit and continuity",run:()=>workspace.setInspectorTab("checks")}
 ];
 document.querySelectorAll("#hierarchy [data-target]").forEach(b=>{const label=b.closest(".item")?.querySelector("b")?.textContent||b.dataset.id;commandItems.push({label:(window.NF_I18N?.t("commands.open")||"Open ")+" "+label,hint:window.NF_I18N?.t("commands.openSceneChapter")||"Scene / Chapter",run:()=>selectHierarchyTarget(b.dataset.target,b.dataset.id)})})
}
let searchResults=[],searchSeq=0;
function searchResultItem(hit){const kind=hit.source_kind||"result";let hint=kind,run=()=>{};if(kind==="scene_draft"||kind==="scene_note"){hint=(window.NF_I18N?.t("commands.scene")||"Scene")+" · "+kind;run=()=>selectHierarchyTarget("scene",hit.parent_uid)}else if(kind==="chapter_draft"){hint=(window.NF_I18N?.t("commands.chapter")||"Chapter")+" · "+kind;run=()=>selectHierarchyTarget("chapter",hit.parent_uid)}else if(kind==="freeform_draft"){hint=(window.NF_I18N?.t("commands.document")||"Document")+" · "+kind;run=()=>selectDocument(hit.parent_uid)}else{hint=(window.NF_I18N?.t("commands.canon")||"Canon")+" · "+kind}return {label:hit.title||hit.source_uid||kind,hint:hint+(hit.snippet?" · "+hit.snippet:""),run:run}}
async function renderCommandResults(doSearch){const q=$("commandSearch").value.trim(),ql=q.toLowerCase(),seq=++searchSeq;const base=commandItems.filter(x=>(x.label+" "+x.hint).toLowerCase().includes(ql));searchResults=[];if(doSearch!==false&&q&&uiState.branch){try{const d=await api("/api/search?branch_uid="+encodeURIComponent(uiState.branch)+"&q="+encodeURIComponent(q)+"&limit=8");if(seq!==searchSeq)return;searchResults=(d.results||[]).map(searchResultItem)}catch(e){if(seq===searchSeq)searchResults=[]}}if(seq!==searchSeq)return;const items=[...base,...searchResults];commandIndex=Math.min(commandIndex,Math.max(0,items.length-1));$("commandResults").innerHTML=items.length?items.map((x,i)=>'<button type="button" role="option" aria-selected="'+(i===commandIndex?'true':'false')+'" data-command-index="'+i+'"><b>'+esc(x.label)+'</b><span class="muted">'+esc(x.hint)+'</span></button>').join(""):'<div class="empty">No matching command, scene or manuscript text.</div>';document.querySelectorAll("[data-command-index]").forEach(b=>b.onclick=()=>{const item=items[Number(b.dataset.commandIndex)];closeCommandPalette();item?.run()});return items}
function openCommandPalette(){buildCommandItems();$("commandPalette").hidden=false;$("commandSearch").value="";commandIndex=0;renderCommandResults();$("commandSearch").focus()}
function closeCommandPalette(){$("commandPalette").hidden=true}
$("commandSearch").addEventListener("input",()=>{commandIndex=0;renderCommandResults(false);clearTimeout(searchTimer);searchTimer=setTimeout(()=>renderCommandResults(true),130)});
$("commandSearch").addEventListener("keydown",e=>{const options=[...$("commandResults").querySelectorAll("[data-command-index]")];if(e.key==="ArrowDown"||e.key==="ArrowUp"){e.preventDefault();commandIndex=(commandIndex+(e.key==="ArrowDown"?1:-1)+options.length)%options.length;options.forEach((x,i)=>x.setAttribute("aria-selected",String(i===commandIndex)));options[commandIndex]?.scrollIntoView({block:"nearest"})}else if(e.key==="Enter"&&options[commandIndex]){e.preventDefault();options[commandIndex].click()}else if(e.key==="Escape")closeCommandPalette()});
document.addEventListener("keydown",e=>handleWorkspaceShortcut(e,{openCommandPalette,closeCommandPalette,isCommandPaletteOpen:()=>$("commandPalette").hidden===false,saveCandidate:()=>editor.saveRevision(),generateCandidate:()=>$("generate").click()}));
$("commandPalette").addEventListener("click",e=>{if(e.target===$("commandPalette"))closeCommandPalette()});
const openSearchBtn=$("openSearchPalette");if(openSearchBtn)openSearchBtn.onclick=openCommandPalette;
const isMac=/Mac|iPhone|iPad|iPod/.test(navigator.platform)||(navigator.userAgentData&&navigator.userAgentData.platform&&/mac/i.test(navigator.userAgentData.platform));if(isMac){const kbd=openSearchBtn?.querySelector("kbd");if(kbd)kbd.textContent="⌘K"}
function setWritingView(name){if(!["editor","diff","timeline"].includes(name))return;uiState.writingView=name;workspace.applyWritingView();workspace.saveUIPrefs();if(name==="timeline")loadChapterBoard();if(name==="diff")try{$("compare").click()}catch(e){}}
$("viewEditor").onclick=()=>setWritingView("editor");$("viewDiff").onclick=()=>setWritingView("diff");$("viewTimeline").onclick=()=>setWritingView("timeline");
async function loadChapterBoard(){const context=captureNavigationContext(uiState);try{if(!uiState.branch||!uiState.details||!["chapter","scene"].includes(uiState.targetType)){$("chapterBoard").innerHTML='<div class="empty">' + (window.NF_I18N?.t('app.selectChapterOrScene') || 'Select a Chapter or Scene.') + '</div>';return}const chapterUid=uiState.targetType==="chapter"?uiState.targetUid:uiState.details.object.chapter_uid;if(!chapterUid){$("chapterBoard").innerHTML='<div class="empty">У выбранной сцены не указана родительская глава (chapter_uid).</div>';return;}const timeline=await api("/api/writing/timeline?branch_uid="+encodeURIComponent(uiState.branch)+"&chapter_uid="+encodeURIComponent(chapterUid));let review={review:{findings:[]}};try{review=await api("/api/editorial-review?branch_uid="+encodeURIComponent(uiState.branch)+"&target_type=chapter&target_uid="+encodeURIComponent(chapterUid))}catch(e){console.warn("[chapterBoard] editorial review failed:",e.message)}if(!isNavigationContextCurrent(uiState,context))return;const findings=review?.review?.findings||[],scenes=timeline.timeline?.scenes||[];$("chapterBoard").innerHTML='<div class="scene-board">'+scenes.map(s=>{const own=findings.filter(f=>f.source_refs?.scene_uid===s.scene_uid),hasDecl=Object.values(s.continuity_review||{}).some(v=>Array.isArray(v)&&v.length);const check=own.length?i18n.t("common.hasRemarks"):hasDecl?i18n.t("common.declarationsVerified"):i18n.t("common.noDeclarations");const tone=own.length?"warning":hasDecl?"good":"neutral";return '<article class="scene-card" data-board-scene="'+esc(s.scene_uid)+'"><div class="topline"><b>Scene '+esc(s.scene_number)+' · '+esc(s.title)+'</b><span class="pill">'+esc(s.branch_status)+'</span></div><p class="muted">'+esc(s.story_time_anchor||i18n.t("common.timeNotSet"))+'</p><p>POV: '+esc(s.pov_uid||i18n.t("common.notSpecified"))+' · Location: '+esc(s.location_uid||i18n.t("common.notSpecified"))+'</p><p>'+esc(s.beat_count)+' Beats · '+esc(s.note_count)+' notes · '+esc(s.draft_count)+' Candidates</p><span class="check-status check-'+tone+'">'+esc(check)+'</span>'+(own.length?'<p class="muted">'+esc(window.NF_I18N?.t("common.plural.finding",{count:own.length})||(own.length+" finding(s)"))+'</p>':'')+'<button class="secondary" type="button" data-open-board-scene="'+esc(s.scene_uid)+'">Open scene</button></article>'}).join("")+'</div>';document.querySelectorAll("[data-open-board-scene]").forEach(b=>b.onclick=()=>selectHierarchyTarget("scene",b.dataset.openBoardScene))}catch(e){$("chapterBoard").textContent=e.message}}
$("refreshBoard").onclick=()=>loadChapterBoard();
async function loadTimeline(){let context=null;try{if(!uiState.branch||!uiState.details||!["chapter","scene"].includes(uiState.targetType)){$("sceneTimeline").innerHTML='<div class="empty">' + (window.NF_I18N?.t('app.selectChapterOrScene') || 'Select a Chapter or Scene.') + '</div>';return}const chapterUid=uiState.targetType==="chapter"?uiState.targetUid:uiState.details.object.chapter_uid;if(!chapterUid){$("chapterBoard").innerHTML='<div class="empty">У выбранной сцены не указана родительская глава (chapter_uid).</div>';return;}context=captureNavigationContext(uiState);const d=await api("/api/writing/timeline?branch_uid="+encodeURIComponent(context.branch)+"&chapter_uid="+encodeURIComponent(chapterUid));if(!isNavigationContextCurrent(uiState,context))return;const items=d.timeline.scenes||[];$("sceneTimeline").innerHTML=items.length?items.map(s=>'<div class="item '+(uiState.targetType==="scene"&&uiState.targetUid===s.scene_uid?'active':'')+'"><div class="topline"><b>Scene '+esc(s.scene_number)+' · '+esc(s.title)+'</b><span class="pill">'+esc(s.branch_status)+'</span></div><p class="muted">'+esc(s.scene_uid)+' · '+esc(s.story_time_anchor||"time not set")+'</p><p class="muted">'+esc(s.note_count)+' notes · '+esc(s.beat_count)+' Beats · '+esc(s.draft_count)+' Candidates'+(s.accepted_draft_uid?' · accepted: '+esc(s.accepted_draft_uid):'')+'</p><button class="secondary" data-timeline-scene="'+esc(s.scene_uid)+'">Open scene</button></div>').join(""):'<div class="empty">No scenes in this chapter yet.</div>';document.querySelectorAll("[data-timeline-scene]").forEach(b=>b.onclick=()=>selectHierarchyTarget("scene",b.dataset.timelineScene))}catch(e){if(!context||isNavigationContextCurrent(uiState,context))$("sceneTimeline").textContent=e.message}}
function buildContinuityDefinitions(){return {
requires:{label:window.NF_I18N?.t("forms.requiresKnowledge")||"Requires knowledge",fields:[["character_uid",window.NF_I18N?.t("forms.characterUid")||"Character UID"],["fact_id",window.NF_I18N?.t("forms.factKnowledgeId")||"Fact / knowledge ID"]]},
establishes:{label:window.NF_I18N?.t("forms.establishesKnowledge")||"Establishes knowledge",fields:[["character_uid",window.NF_I18N?.t("forms.characterUid")||"Character UID"],["fact_id",window.NF_I18N?.t("forms.factKnowledgeId")||"Fact / knowledge ID"]]},
requires_presence:{label:window.NF_I18N?.t("forms.requiresCharacterAtLocation")||"Requires character at location",fields:[["character_uid",window.NF_I18N?.t("forms.characterUid")||"Character UID"],["location_uid",window.NF_I18N?.t("forms.locationUid")||"Location UID"]]},
establishes_presence:{label:window.NF_I18N?.t("forms.establishesCharacterAtLocation")||"Establishes character at location",fields:[["character_uid",window.NF_I18N?.t("forms.characterUid")||"Character UID"],["location_uid",window.NF_I18N?.t("forms.locationUid")||"Location UID"]]},
arrivals:{label:window.NF_I18N?.t("forms.arrival")||"Arrival",fields:[["character_uid",window.NF_I18N?.t("forms.characterUid")||"Character UID"],["location_uid",window.NF_I18N?.t("forms.locationUid")||"Location UID"]]},
departures:{label:window.NF_I18N?.t("forms.departure")||"Departure",fields:[["character_uid",window.NF_I18N?.t("forms.characterUid")||"Character UID"],["location_uid",window.NF_I18N?.t("forms.locationUid")||"Location UID"]]},
requires_events:{label:window.NF_I18N?.t("forms.requiresEvent")||"Requires event",fields:[["event_id",window.NF_I18N?.t("forms.eventUid")||"Event UID"]]},
establishes_events:{label:window.NF_I18N?.t("forms.establishesEvent")||"Establishes event",fields:[["event_id",window.NF_I18N?.t("forms.eventUid")||"Event UID"]]},
event_links:{label:window.NF_I18N?.t("forms.eventLink")||"Event link",fields:[["event_id",window.NF_I18N?.t("forms.eventUid")||"Event UID"],["character_uid",window.NF_I18N?.t("forms.characterUidOptional")||"Character UID (optional)"],["location_uid",window.NF_I18N?.t("forms.locationUidOptional")||"Location UID (optional)"],["story_time",window.NF_I18N?.t("forms.storyTimeOptional")||"Story-time (optional)"],["relationship",window.NF_I18N?.t("forms.relationshipOptional")||"Relationship (optional)"]]}
};}
let continuityDefinitions=buildContinuityDefinitions();
function continuityRowMarkup(category,item={}){const def=continuityDefinitions[category];return '<div class="continuity-row split" data-continuity-row="'+category+'">'+def.fields.map(([field,label])=>'<div><label>'+label+'</label><input data-continuity-field="'+field+'" value="'+esc(item[field]||"")+'" placeholder="'+label+'"></div>').join("")+'<button type="button" class="secondary danger" data-continuity-remove title="Remove declaration">' + (window.NF_I18N && window.NF_I18N.t("forms.removeDeclaration") || "Remove declaration") + '</button></div>'}
function addContinuityRow(category,item={}){if(!continuityDefinitions[category])return;const list=$("continuity-"+category);if(list)list.insertAdjacentHTML("beforeend",continuityRowMarkup(category,item))}
function validateContinuityValue(value){if(!value||typeof value!=="object"||Array.isArray(value))throw new Error(window.NF_I18N?.t("forms.continuityJsonMustBeObject") || "Continuity JSON must be an object");for(const [category,items] of Object.entries(value)){const def=continuityDefinitions[category];if(!def)throw new Error("Unsupported continuity key: "+category);if(!Array.isArray(items))throw new Error(category+" must be an array");for(const item of items){if(!item||typeof item!=="object"||Array.isArray(item))throw new Error(category+" entries must be objects");if(category==="event_links"){if(typeof item.event_id!=="string"||!item.event_id.trim())throw new Error(window.NF_I18N?.t("forms.eventUidRequired") || "Event UID is required for event link");if(!["character_uid","location_uid","story_time"].some(k=>typeof item[k]==="string"&&item[k].trim()))throw new Error(window.NF_I18N?.t("forms.eventUidRequired") || "Event link must include a character, location or story-time");for(const k of ["character_uid","location_uid","story_time","relationship"])if(item[k]!=null&&(typeof item[k]!=="string"||!item[k].trim()))throw new Error(k+" must be non-empty text when supplied")}else{for(const [field,label] of def.fields)if(typeof item[field]!=="string"||!item[field].trim())throw new Error(label+" is required for "+def.label.toLowerCase())}}}return value}
function renderContinuityForm(value={}){
  const categoryCounts = {requires:0, establishes:0, requires_presence:0, establishes_presence:0, arrivals:0, departures:0, requires_events:0, establishes_events:0, event_links:0};
  for(const category of Object.keys(continuityDefinitions)){
    const list=$("continuity-"+category);
    if(!list)continue;
    list.innerHTML="";
    const items=Array.isArray(value?.[category])?value[category]:[];
    items.forEach(item=>addContinuityRow(category,item));
    categoryCounts[category] = items.length;
  }
  // Update count badges
  const knowledgeCount = (categoryCounts.requires||0) + (categoryCounts.establishes||0);
  const presenceCount = (categoryCounts.requires_presence||0) + (categoryCounts.establishes_presence||0) + (categoryCounts.arrivals||0) + (categoryCounts.departures||0);
  const eventsCount = (categoryCounts.requires_events||0) + (categoryCounts.establishes_events||0) + (categoryCounts.event_links||0);
  const elK=$("continuityKnowledgeCount"); if(elK) elK.textContent=knowledgeCount;
  const elP=$("continuityPresenceCount"); if(elP) elP.textContent=presenceCount;
  const elE=$("continuityEventsCount"); if(elE) elE.textContent=eventsCount;
}
function updateContinuityCounts(){
  const counts = {requires:0, establishes:0, requires_presence:0, establishes_presence:0, arrivals:0, departures:0, requires_events:0, establishes_events:0, event_links:0};
  for(const category of Object.keys(continuityDefinitions)){
    const list=$("continuity-"+category);
    if(!list) continue;
    counts[category] = list.querySelectorAll("[data-continuity-row]").length;
  }
  const knowledgeCount = (counts.requires||0) + (counts.establishes||0);
  const presenceCount = (counts.requires_presence||0) + (counts.establishes_presence||0) + (counts.arrivals||0) + (counts.departures||0);
  const eventsCount = (counts.requires_events||0) + (counts.establishes_events||0) + (counts.event_links||0);
  const elK=$("continuityKnowledgeCount"); if(elK) elK.textContent=knowledgeCount;
  const elP=$("continuityPresenceCount"); if(elP) elP.textContent=presenceCount;
  const elE=$("continuityEventsCount"); if(elE) elE.textContent=eventsCount;
}
function collectContinuityForm(){const result={};for(const [category,def] of Object.entries(continuityDefinitions)){const items=[];$("continuity-"+category).querySelectorAll("[data-continuity-row]").forEach(row=>{const item={};let populated=false;for(const [field] of def.fields){const value=row.querySelector('[data-continuity-field="'+field+'"]').value.trim();if(value)item[field]=value;if(value)populated=true}if(!populated)return;if(category==="event_links"){if(!item.event_id)throw new Error(window.NF_I18N?.t("forms.eventUidRequired") || "Event UID is required for event link");if(!["character_uid","location_uid","story_time"].some(k=>item[k]))throw new Error(window.NF_I18N?.t("forms.eventUidRequired") || "Event link must include a character, location or story-time")}else{for(const [field,label] of def.fields)if(!item[field])throw new Error(label+" is required for "+def.label.toLowerCase())}items.push(item)});if(items.length)result[category]=items}return result}
async function loadDetails(){let context=null;try{if(!uiState.branch||!uiState.targetUid||!["chapter","scene"].includes(uiState.targetType))throw new Error(window.NF_I18N?.t("forms.selectChapterOrScene") || "Select a Chapter or Scene first");context=captureNavigationContext(uiState);const d=await api("/api/writing/details?branch_uid="+encodeURIComponent(context.branch)+"&target_type="+context.targetType+"&target_uid="+encodeURIComponent(context.targetUid));if(!isNavigationContextCurrent(uiState,context))return;uiState.details=d.details;const o=uiState.details.object,state=uiState.details.state||{};$("metaTitle").value=o.title||"";$("metaPov").value=o.pov_uid||"";$("metaLocation").value=o.location_uid||"";$("metaTime").value=uiState.targetType==="scene"?(o.story_time_anchor||""):(o.story_time_start||"");$("outline").value=state.outline_text||"";const continuityValue=(()=>{try{return JSON.parse(state.metadata||"{}").continuity_review||{}}catch{return {}}})();renderContinuityForm(continuityValue);$("continuityJson").value=JSON.stringify(continuityValue,null,2);$("continuityEditor").classList.toggle("hidden",uiState.targetType!=="scene");$("sceneExtras")?.classList.remove("hidden");$("notesList").innerHTML=(uiState.details.notes||[]).map(n=>'<div class="item"><b>'+esc(n.note_type)+'</b><p>'+esc(n.content)+'</p><button class="secondary danger" data-archive-note="'+esc(n.note_uid)+'">' + (window.NF_I18N?.t("app.archive") || "Archive") + '</button></div>').join("")||'<div class="muted">' + (window.NF_I18N?.t("app.noNotes") || "No notes") + '</div>';$("beatsList").innerHTML=(uiState.details.beats||[]).map(b=>'<div class="item"><b>'+esc(b.beat_order+1)+'. '+esc(b.beat_type)+' · '+esc(b.status)+'</b><p>'+esc(b.content)+'</p><button class="secondary danger" data-archive-beat="'+esc(b.beat_uid)+'">' + (window.NF_I18N?.t("app.archive") || "Archive") + '</button></div>').join("")||'<div class="muted">' + (window.NF_I18N?.t("app.noBeats") || "No beats") + '</div>';document.querySelectorAll("[data-archive-note]").forEach(b=>b.onclick=()=>saveWriting("archive_note",{item_uid:b.dataset.archiveNote}));document.querySelectorAll("[data-archive-beat]").forEach(b=>b.onclick=()=>saveWriting("archive_beat",{item_uid:b.dataset.archiveBeat}));status("detailsStatus",window.NF_I18N?.t("forms.detailsLoaded")||"Details loaded");await loadTimeline()}catch(e){if(!context||isNavigationContextCurrent(uiState,context))status("detailsStatus",e.message,true)}}
async function saveWriting(action,extra={}){if(!uiState.branch||!uiState.targetUid)throw new Error(i18n.t("app.selectBranchAndTarget"));const d=await api("/api/writing/save",{branch_uid:uiState.branch,target_type:uiState.targetType,target_uid:uiState.targetUid,expected_version:uiState.details?.state?.state_version??(await api("/api/branches")).branches.find(b=>b.branch_uid===uiState.branch).state_version,action,...extra});await loadDetails();await loadBranches();return d}
$("loadDetails").onclick=loadDetails;
$("saveMetadata").onclick=async()=>{try{const fields={title:$("metaTitle").value,pov_uid:$("metaPov").value||null};if(uiState.targetType==="scene"){fields.location_uid=$("metaLocation").value||null;fields.story_time_anchor=$("metaTime").value||null}else{fields.story_time_start=$("metaTime").value||null}await saveWriting("metadata",{fields});status("detailsStatus",window.NF_I18N?.t("forms.metadataSaved")||"Metadata saved")}catch(e){status("detailsStatus",e.message,true)}};
$("continuityEditor").addEventListener("click",event=>{const add=event.target.closest("[data-continuity-add]");if(add){addContinuityRow(add.dataset.continuityAdd);updateContinuityCounts();return}const remove=event.target.closest("[data-continuity-remove]");if(remove){remove.closest("[data-continuity-row]").remove();updateContinuityCounts()}});
$("applyContinuityJson").onclick=()=>{try{const value=JSON.parse($("continuityJson").value||"{}");validateContinuityValue(value);renderContinuityForm(value);status("detailsStatus",window.NF_I18N?.t("forms.jsonApplied")||"JSON applied to visual editor")}catch(e){status("detailsStatus",e.message,true)}};
$("saveContinuity").onclick=async()=>{try{const continuity=collectContinuityForm();$("continuityJson").value=JSON.stringify(continuity,null,2);await saveWriting("continuity",{continuity});status("detailsStatus",window.NF_I18N?.t("forms.continuitySaved")||"Continuity declarations saved")}catch(e){status("detailsStatus",e.message,true)}};
$("saveOutline").onclick=async()=>{try{await saveWriting("outline",{outline_text:$("outline").value});status("detailsStatus",window.NF_I18N?.t("forms.outlineSaved")||"Outline saved")}catch(e){status("detailsStatus",e.message,true)}};
$("addNote").onclick=()=>withLock("addNote",async()=>{try{await saveWriting("note",{note_type:$("noteType").value,content:$("noteContent").value});$("noteContent").value="";status("detailsStatus",window.NF_I18N?.t("forms.noteAdded")||"Note added")}catch(e){status("detailsStatus",e.message,true)}});
$("addBeat").onclick=()=>withLock("addBeat",async()=>{try{await saveWriting("beat",{beat_type:$("beatType").value,content:$("beatContent").value,is_optional:true});$("beatContent").value="";status("detailsStatus",window.NF_I18N?.t("forms.beatAdded")||"Beat added")}catch(e){status("detailsStatus",e.message,true)}});
$("runEditorialReview").onclick=async()=>{try{if(!uiState.branch||!uiState.targetUid||!["chapter","scene"].includes(uiState.targetType))throw new Error(window.NF_I18N?.t("forms.selectChapterOrScene") || "Select a Chapter or Scene first");const d=await api("/api/editorial-review?branch_uid="+encodeURIComponent(uiState.branch)+"&target_type="+uiState.targetType+"&target_uid="+encodeURIComponent(uiState.targetUid)),r=d.review;$("editorialOutput").innerHTML='<div class="item"><b>'+esc(r.finding_count)+' finding(s)</b><p class="muted">Reviewed '+esc(r.targets_reviewed.length)+' target(s) · model called: no · manuscript / Candidates / Canon changed: no</p></div>'+findingCards(r.findings,"No deterministic editorial findings.")}catch(e){$("editorialOutput").textContent=e.message}};
$("runAudit").onclick=async()=>{try{if(!uiState.branch||!uiState.targetUid||!["chapter","scene"].includes(uiState.targetType))throw new Error(window.NF_I18N?.t("forms.selectChapterOrScene") || "Select a Chapter or Scene first");const d=await api("/api/audit?branch_uid="+encodeURIComponent(uiState.branch)+"&target_type="+uiState.targetType+"&target_uid="+encodeURIComponent(uiState.targetUid)),a=d.audit;$("auditOutput").innerHTML='<div class="item"><b>'+esc(a.finding_count)+' finding(s)</b><p class="muted">Scope: '+esc(a.scope)+' · Semantic continuity checked: no</p></div>'+findingCards(a.findings,"No structural findings.")}catch(e){$("auditOutput").textContent=e.message}};
$("previewContext").onclick=async()=>{try{if(!uiState.branch||!uiState.targetUid)throw new Error(i18n.t("app.selectBranchAndTarget"));status("contextStatus", window.NF_I18N?.t("app.buildingContextPreview") || "Building context preview…");const q="/api/context?branch_uid="+encodeURIComponent(uiState.branch)+"&target_type="+encodeURIComponent(uiState.targetType)+"&target_uid="+encodeURIComponent(uiState.targetUid)+"&mode="+encodeURIComponent($("contextMode").value)+"&budget="+encodeURIComponent($("contextBudget").value)+"&include_notes=1&include_beats=1";const d=await api(q);const c=d.context;$("contextOutput").innerHTML='<div class="item"><b>' + (window.NF_I18N?.t("app.estimatedTokens") || "Estimated tokens:") + ' '+esc(c.estimated_tokens)+' / '+esc(c.budget)+'</b><p class="muted">'+esc(c.blocks.length)+' context blocks · '+esc(c.dropped.length)+' dropped records</p></div>'+c.blocks.map(b=>'<details class="item"><summary>'+esc(b.rec_type)+' · '+esc(b.field_path)+'</summary><pre>'+esc(b.now_value)+'</pre></details>').join("")+(c.dropped.length?'<details class="item"><summary>Dropped sources</summary><pre>'+esc(JSON.stringify(c.dropped,null,2))+'</pre></details>':'');status("contextStatus","Context preview ready; no model call made")}catch(e){status("contextStatus",e.message,true)}};

$("refresh").onclick=async()=>{try{await loadBranches();if(uiState.branch){await loadHierarchy();await loadDocuments();if(uiState.targetType==="chapter"||uiState.targetType==="scene")await loadDetails()}await health()}catch(e){status("genStatus",e.message,true)}};
$("refreshDocs").onclick=()=>loadDocuments().catch(e=>status("genStatus",e.message,true));
$("refreshHierarchy").onclick=()=>loadHierarchy().catch(e=>status("genStatus",e.message,true));
$("createBranch").onclick=()=>withLock("createBranch",async()=>{try{const body={branch_uid:$("newBranch").value.trim(),story_uid:$("newStory").value.trim(),chat_uid:$("newChat").value.trim()||"standalone"};await api("/api/branches",body);await selectBranch(body.branch_uid);status("genStatus", (window.NF_I18N && window.NF_I18N.t("forms.branchCreated") || "Branch created"))}catch(e){status("genStatus",e.message,true)}});
$("createDocument").onclick=()=>withLock("createDocument",async()=>{try{if(!uiState.branch)throw new Error(window.NF_I18N?.t("forms.selectOrCreateBranch") || "Select or create a branch first");const d=await api("/api/documents",{branch_uid:uiState.branch,title:$("newDocument").value.trim()||window.NF_I18N?.t("app.untitledManuscript") || "Untitled manuscript"});$("newDocument").value="";await selectDocument(d.document.document_uid);status("genStatus","Document created")}catch(e){status("genStatus",e.message,true)}});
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
  await loadDrafts();await loadTimeline();
 }catch(e){
  if(requestUid&&uiState.activeRequestUid===requestUid&&isNavigationContextCurrent(uiState,context))status("genStatus",e.message,true);
 }finally{
  $("generate").disabled=false;$("cancelGenerate").disabled=true;
  if(requestUid&&uiState.activeRequestUid===requestUid)uiState.activeRequestUid=null;
 }
};
$("cancelGenerate").onclick=async()=>{if(!uiState.activeRequestUid)return;try{const r=await api("/api/generate/cancel",{request_uid:uiState.activeRequestUid});status("genStatus",r.cancelled?(window.NF_I18N?.t("forms.cancellationRequested")||"Cancellation requested…"):(window.NF_I18N?.t("forms.requestNoLongerActive")||"Request is no longer active"))}catch(e){status("genStatus",e.message,true)}};
$("refreshTimeline").onclick=loadTimeline;

workspace.applyWritingView();
if(uiState.writingView==="timeline")try{loadChapterBoard()}catch(e){}
document.querySelectorAll("[data-inspector-tab]").forEach(x=>{x.onclick=()=>workspace.setInspectorTab(x.dataset.inspectorTab);x.onkeydown=e=>{if(!["ArrowLeft","ArrowRight","Home","End"].includes(e.key))return;e.preventDefault();const a=[...document.querySelectorAll("[data-inspector-tab]")],i=a.indexOf(x),n=e.key==="Home"?0:e.key==="End"?a.length-1:(i+(e.key==="ArrowRight"?1:-1)+a.length)%a.length;workspace.setInspectorTab(a[n].dataset.inspectorTab,true)}});
$("toggleNavigator").onclick=()=>{$("workspace").classList.toggle("nav-collapsed");workspace.saveUIPrefs()};
$("toggleInspector").onclick=()=>{$("workspace").classList.toggle("inspector-collapsed");workspace.saveUIPrefs()};
$("zenToggle").onclick=()=>{$("workspace").classList.toggle("zen-mode");workspace.saveUIPrefs()};
workspace.workspace.wireResize("navResize","nav");workspace.wireResize("inspectorResize","inspector");
$("themeSelect").onchange=()=>{document.documentElement.dataset.theme=$("themeSelect").value;editorStyleApply?.();workspace.saveUIPrefs()};$("langSelect").onchange=async()=>{await setLang($("langSelect").value)};workspace.loadUIPrefs();
(function(){const stylePop=$("editorStylePopover"),styleBtn=document.querySelector('[popovertarget="editorStylePopover"]');if(!stylePop||!styleBtn)return;stylePop.addEventListener("toggle",e=>{if(e.newState!=="open")return;const r=styleBtn.getBoundingClientRect(),w=stylePop.offsetWidth||270,top=Math.min(r.bottom+6,window.innerHeight-(stylePop.offsetHeight||320)-8);stylePop.style.left=Math.max(8,Math.min(r.right-w,window.innerWidth-w-8))+"px";stylePop.style.top=Math.max(8,top)+"px";});})();
function getRuntimeProfileOverride(){return uiState.runtimeProfiles?.[uiState.runtimeProfile]||null}
function renderRuntimeProfileStatus(){
 const profile=getRuntimeProfileOverride(),label=uiState.runtimeProfile||"unknown";
 if(!profile){$("runtimeProfileStatus").textContent=window.NF_I18N?.t("app.noProfileLoaded") || "No profile loaded; using the Runtime default.";return}
 const fields=["temperature","top_p","top_k","min_p","max_tokens","rep_pen"].filter(key=>profile[key]!==undefined).map(key=>key+" "+profile[key]);
 $("runtimeProfileStatus").textContent=label+" · "+fields.join(" · ");
}
async function loadRuntimeProfiles(){
 const select=$("runtimeProfile");
 try{
  const result=await api("/api/profiles"),profiles=result.profiles||{};
  uiState.runtimeProfiles=profiles;
  const names=Object.keys(profiles).sort();
  if(!names.length){select.innerHTML='<option value="">Runtime default</option>';uiState.runtimeProfile="";renderRuntimeProfileStatus();return}
  const preferred=names.includes(uiState.runtimeProfile)?uiState.runtimeProfile:names.includes(result.active)?result.active:names[0];
  select.innerHTML=names.map(name=>'<option value="'+esc(name)+'">'+esc(name)+'</option>').join("");
  uiState.runtimeProfile=preferred;select.value=preferred;renderRuntimeProfileStatus();workspace.saveUIPrefs();
 }catch(error){select.innerHTML='<option value="">Runtime default</option>';uiState.runtimeProfiles={};uiState.runtimeProfile="";$("runtimeProfileStatus").textContent=window.NF_I18N?.t("app.profilesUnavailable") || "Profiles unavailable: "+error.message}
}
$("runtimeProfile").onchange=()=>{uiState.runtimeProfile=$("runtimeProfile").value;renderRuntimeProfileStatus();workspace.saveUIPrefs()};
async function refreshWorkspaceStatus(){try{const h=await api("/api/health"),p=h.provider||h.koboldcpp||{id:"unknown"};const local=String(p.id).toLowerCase()==="koboldcpp"?window.NF_I18N?.t("forms.koboldCppLocal") || "KoboldCpp local":"provider "+p.id+" (endpoint locality depends on configuration)";$("workspaceStatus").textContent=(window.NF_I18N?.t("app.databaseInference") || "Database: local SQLite · Inference: ") + local}catch(e){$("workspaceStatus").textContent="Database: local SQLite · Runtime status unavailable"}}

(async()=>{initEditorStyleCustomizer();initEditor();await health();await refreshWorkspaceStatus();await loadRuntimeProfiles();try{await loadBranches();const saved=uiState.restoredSession||{};if(saved.branchUid){try{await selectBranch(saved.branchUid);}catch(e){console.warn("[restore] branch select failed:",e.message);}if(saved.targetUid){if(saved.targetType==="freeform")await selectDocument(saved.targetUid);else await selectHierarchyTarget(saved.targetType,saved.targetUid)}}await canon.canon.loadCanonProposals()}catch(e){$("branches").innerHTML='<div class="empty">'+esc(e.message)+'</div>'}})();

// Shared UI preference/session state. No DOM access and no browser globals.
export const UI_STORAGE_KEY = "novelforge.ui.v1";

export const state = {
  inspectorTab: "scene",
  navTab: "manuscript",
  navWidth: 260,
  inspectorWidth: 360,
  widthsCustomized: false,
  writingView: "editor",
  runtimeProfile: "stable",
  runtimeProfiles: {},
  /** @type {{branchUid?: string, targetType?: string, targetUid?: string}} */
  restoredSession: {},
  branch: null,
  navigationEpoch: 0,
  documentUid: null,
  targetType: "freeform",
  targetUid: null,
  details: null,
  activeRequestUid: null,
  activeRoleRequestUid: null,
  currentAgentRequestUid: null,
  activePipelineRequestUid: null,
  pipelineCancelRequested: false,
  editorDirty: false,
  editorOriginalContent: "",
  // Phase 7 slice 3: quiet draft buffer restore
  editorBufferSavedAt: null,
  editorBufferVersion: null,
  editorBufferConflict: null,
  editorFixedVersion: null,
};

const THEMES = new Set(["obsidian", "paper", "sepia"]);
const INSPECTOR_TABS = new Set(["scene", "agents", "candidates", "checks", "generate"]);
const NAV_TABS = new Set(["manuscript", "lore"]);
const WRITING_VIEWS = new Set(["editor", "diff", "timeline", "corkboard", "plotgrid", "branchgraph"]);

function boundedNumber(value, fallback, min, max) {
  const number = Number(value);
  return Number.isFinite(number) && number !== 0
    ? Math.max(min, Math.min(max, number))
    : fallback;
}

export function normalizeUIPreferences(value) {
  const input = value && typeof value === "object" && !Array.isArray(value) ? value : {};
  return {
    nav: Boolean(input.nav),
    inspector: Boolean(input.inspector),
    zen: Boolean(input.zen),
    theme: THEMES.has(input.theme) ? input.theme : "obsidian",
    tab: INSPECTOR_TABS.has(input.tab) ? input.tab : "scene",
    navTab: NAV_TABS.has(input.navTab) ? input.navTab : "manuscript",
    navWidth: boundedNumber(input.navWidth, 260, 200, 400),
    inspectorWidth: boundedNumber(input.inspectorWidth, 360, 280, 480),
    widthsCustomized: input.widthsCustomized === true,
    branchUid: typeof input.branchUid === "string" ? input.branchUid : "",
    targetType: ["scene", "chapter", "freeform"].includes(input.targetType) ? input.targetType : "",
    targetUid: typeof input.targetUid === "string" ? input.targetUid : "",
    writingView: WRITING_VIEWS.has(input.writingView) ? input.writingView : "editor",
    runtimeProfile: (() => {
      const rawProfile = typeof input.runtimeProfile === "string" ? input.runtimeProfile.trim() : "";
      return rawProfile && rawProfile.length <= 64 ? rawProfile : "stable";
    })(),
  };
}

export function readUIPreferences(storage, key = UI_STORAGE_KEY) {
  try {
    return normalizeUIPreferences(JSON.parse(storage.getItem(key) || "{}"));
  } catch (_error) {
    return normalizeUIPreferences({});
  }
}

export function writeUIPreferences(storage, key, value) {
  const normalized = normalizeUIPreferences(value);
  storage.setItem(key, JSON.stringify(normalized));
}

export function advanceNavigationContext(current) {
  current.navigationEpoch = (Number(current.navigationEpoch) || 0) + 1;
  return current.navigationEpoch;
}

export function captureNavigationContext(current) {
  return {
    epoch: Number(current.navigationEpoch) || 0,
    branch: current.branch,
    targetType: current.targetType,
    targetUid: current.targetUid,
  };
}

export function isNavigationContextCurrent(current, snapshot) {
  return Boolean(snapshot)
    && (Number(current.navigationEpoch) || 0) === snapshot.epoch
    && current.branch === snapshot.branch
    && current.targetType === snapshot.targetType
    && current.targetUid === snapshot.targetUid;
}

const MODIFIER_KEYS = new Set(["Control", "Meta", "Alt", "Shift"]);

function isPromptTarget(target) {
  return target?.id === "prompt" || target?.closest?.("#prompt") != null;
}

function isEditorTarget(target) {
  return target?.closest?.("#editor, .an-container, .an-portal, .an-mention-dropdown") != null;
}

/**
 * Handle only shortcuts owned by the writing workspace.
 * Ctrl/Cmd+Enter is intentionally scoped to the Writer prompt so it cannot
 * accidentally start generation while the author is typing an Agent prompt,
 * note, metadata field, or search query.
 */
export function handleWorkspaceShortcut(event, actions) {
  if (!event || event.defaultPrevented || event.isComposing || event.repeat) return false;
  if (MODIFIER_KEYS.has(event.key)) return false;

  const mod = Boolean(event.ctrlKey || event.metaKey);
  const key = String(event.key || "").toLowerCase();

  // Phase 7: Alt+↑/↓ — previous/next scene of the current chapter. Pure Alt
  // only (no Ctrl/Meta/Shift); never inside the editor (writing caret keeps
  // its own arrows), a form field, an open palette, or an open modal dialog.
  // Works in Zen mode too (navigator pane is hidden/inert there). The action
  // owns the unsaved-confirm via selectHierarchyTarget and returns true both
  // for a real step and at the chapter boundary (where it announces
  // first/last scene instead of wrapping), so preventDefault applies exactly
  // when the action handled the keypress.
  if (event.altKey && !mod && !event.shiftKey && (key === "arrowup" || key === "arrowdown")) {
    if (isEditorTarget(event.target)) return false;
    const target = event.target;
    const isFormField = target?.closest?.("input, textarea, select, [contenteditable]") != null;
    if (isFormField) return false;
    if (actions.isCommandPaletteOpen?.()) return false;
    if (typeof document !== "undefined" && document.querySelector?.("dialog[open]")) return false;
    const handled = actions.selectSiblingScene?.(key === "arrowup" ? -1 : 1);
    if (!handled) return false;
    event.preventDefault();
    return true;
  }

  if (key === "escape" && actions.isCommandPaletteOpen?.()) {
    event.preventDefault();
    actions.closeCommandPalette?.();
    return true;
  }

  // Zen exit must win over the popover branch below: in zen mode the panes
  // are inert/hidden, so a popover close would strand the user in zen with
  // no visible exit (the Zen button title promises "Esc to exit").
  if (key === "escape" && document.getElementById("workspace")?.classList.contains("zen-mode")) {
    event.preventDefault();
    actions.exitZen?.();
    return true;
  }

  if (key === "escape") {
    // Close the Sheet-style popover (and any generic popover/dialog overlay)
    // and return focus to its trigger instead of leaving focus stranded.
    const popover = document.querySelector(".popover[open], [popover]:popover-open, dialog[open]");
    if (popover) {
      event.preventDefault();
      const triggerId = popover.id === "editorStylePopover" ? "btnEditorStyle" : null;
      if (typeof popover.hidePopover === "function" && popover.matches(".popover,[popover]")) popover.hidePopover();
      else if (typeof popover.close === "function") popover.close();
      const trigger = triggerId ? document.getElementById(triggerId) : document.querySelector(`[popovertarget="${popover.id}"]`);
      trigger?.focus?.();
      return true;
    }
  }

  if (!mod || event.altKey) return false;

  if (key === "k" && !event.shiftKey) {
    // Leave Ctrl/Cmd+K to the editor (Insert Link) when focus is inside AutumnNote.
    if (isEditorTarget(event.target)) return false;
    event.preventDefault();
    actions.openCommandPalette?.();
    return true;
  }

  if (key === "s" && !event.shiftKey) {
    event.preventDefault();
    actions.saveCandidate?.();
    return true;
  }

  if (key === "enter" && !event.shiftKey && isPromptTarget(event.target)) {
    event.preventDefault();
    actions.generateCandidate?.();
    return true;
  }

  return false;
}

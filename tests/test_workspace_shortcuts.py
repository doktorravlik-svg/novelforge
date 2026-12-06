"""Behavioral tests for guarded standalone workspace keyboard shortcuts."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "novelforge_runtime" / "web" / "modules" / "shortcuts.js").read_text(encoding="utf-8")


@unittest.skipIf(shutil.which("node") is None, "node not installed")
class WorkspaceShortcutTests(unittest.TestCase):
    def test_shortcuts_are_scoped_and_prevent_native_browser_actions(self):
        script = SOURCE + r'''
import assert from "node:assert/strict";
const calls = [];
let prevented = 0;
const actions = {
  openCommandPalette: () => calls.push("open"),
  closeCommandPalette: () => calls.push("close"),
  isCommandPaletteOpen: () => true,
  saveCandidate: () => calls.push("save"),
  generateCandidate: () => calls.push("generate")
};
function fire(key, targetId = "", extra = {}) {
  return handleWorkspaceShortcut({
    key, ctrlKey: true, metaKey: false, shiftKey: false, altKey: false,
    defaultPrevented: false, isComposing: false, repeat: false,
    target: { id: targetId, closest: () => null },
    preventDefault() { prevented += 1; },
    ...extra
  }, actions);
}
assert.equal(fire("s"), true);
assert.equal(fire("k"), true);
assert.equal(fire("Enter", "prompt"), true);
assert.equal(fire("Enter", "agentPrompt"), false);
assert.equal(fire("Enter", "noteContent"), false);
assert.equal(fire("Enter", "prompt", {isComposing: true}), false);
assert.equal(fire("Enter", "prompt", {repeat: true}), false);
assert.deepEqual(calls, ["save", "open", "generate"]);
assert.equal(prevented, 3);
assert.equal(handleWorkspaceShortcut({key: "Escape", defaultPrevented: false, preventDefault() { prevented += 1; }}, actions), true);
assert.equal(calls.at(-1), "close");
assert.equal(prevented, 4);
'''
        with tempfile.NamedTemporaryFile("w", suffix=".mjs", encoding="utf-8", delete=False) as stream:
            stream.write(script)
            path = Path(stream.name)
        try:
            result = subprocess.run(["node", str(path)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr or result.stdout)
        finally:
            path.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()

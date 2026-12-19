"""Named sheet-style profiles + in-UI prompt-text editing for presets.

Style profiles mirror Deckle ("save your configuration as a reusable custom
preset") and Scrivener theme save/load: the Sheet popover can save the current
cfg as a named profile, list/apply/rename/delete them, and export/import the
set as JSON (localStorage, sanitized cfg). Prompt presets gain an inline
per-module text editor (Novelcrafter/SillyTavern Prompt Manager style): the
textarea writes to working.prompts[].content so the delta build on save emits
content_overrides (backend already supported this) and Save as a new/duplicate
creates a user preset with the edited text.

Static contract tests run without a browser; the two browser tests exercise the
real flows in Chromium 145 via the loopback harness."""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "novelforge_runtime" / "web"
LOCALES = WEB / "locales"

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None

PRESETS_JS = (WEB / "modules" / "presets.js").read_text(encoding="utf-8")
EDITOR_JS = (WEB / "modules" / "editor.js").read_text(encoding="utf-8")
INDEX_HTML = (WEB / "index.html").read_text(encoding="utf-8")
CSS = (WEB / "style.css").read_text(encoding="utf-8")

NEW_PRESET_KEYS = ["new", "duplicated", "editContent", "contentPlaceholder"]
NEW_PROFILE_KEYS = [
    "profiles", "profileSelect",
    "nameLabel", "namePlaceholder", "save", "rename", "delete", "export",
    "import", "none", "defaultName", "saved", "applied", "renamed", "deleted",
    "exported", "imported", "importFailed", "nameRequired",
]
LOCALE_CODES = ["de", "en", "fr", "ja", "ko", "ru", "uk", "zh"]


class FeaturesStaticContractTest(unittest.TestCase):
    def test_presets_js_has_inline_content_editor(self):
        self.assertIn("preset-module-content", PRESETS_JS)
        self.assertIn("editContent", PRESETS_JS)
        self.assertIn("contentPlaceholder", PRESETS_JS)
        # the textarea writes straight into the working prompt content
        self.assertRegex(PRESETS_JS, r"prompt\.content\s*=\s*contentTA\.value")
        # duplicate/new resets workingUid so Save creates a NEW user preset
        self.assertIn("function duplicatePreset", PRESETS_JS)
        self.assertIn("workingUid = \"\"", PRESETS_JS)
        self.assertIn("presetNew", PRESETS_JS)  # wired in bind()

    def test_editor_js_has_named_style_profiles_with_allowlists(self):
        self.assertIn("nf_editor_style_profiles", EDITOR_JS)
        self.assertIn("sanitizeStyleCfg", EDITOR_JS)
        self.assertIn("applyProfileById", EDITOR_JS)
        for btn in ("btnStyleProfileSave", "btnStyleProfileRename",
                    "btnStyleProfileDelete", "btnStyleProfileExport",
                    "btnStyleProfileImport"):
            self.assertIn(btn, EDITOR_JS, btn)
        # closed allowlists keep imported profiles from injecting arbitrary CSS
        for token in ('["0em", "1.5em"]', '["0em", "0.5em", "1em"]',
                      '["1.5", "1.75", "2.0"]',
                      '["680px", "860px", "100%", "375px"]',
                      '["theme", "sepia", "paper", "slate", "oled"]'):
            self.assertIn(token, EDITOR_JS, token)
        # local t helper (the profile block must not reference an undefined t)
        self.assertIn("const t = (key, fb, vars)", EDITOR_JS)

    def test_index_html_has_new_controls(self):
        for dom_id in ("presetNew", "cfgEditorProfile", "styleProfileName",
                       "styleProfileStatus", "styleProfileCount",
                       "btnStyleProfileSave", "btnStyleProfileRename",
                       "btnStyleProfileDelete", "btnStyleProfileExport",
                       "btnStyleProfileImport", "styleProfileImportFile"):
            self.assertIn(f'id="{dom_id}"', INDEX_HTML, dom_id)

    def test_style_css_has_profile_and_content_rules(self):
        self.assertIn(".preset-module-content", CSS)
        self.assertIn(".style-profiles", CSS)
        self.assertIn("#cfgEditorProfile", CSS)

    def test_new_i18n_keys_present_in_all_locales(self):
        for code in LOCALE_CODES:
            data = json.loads((LOCALES / f"{code}.json").read_text(encoding="utf-8"))
            for k in NEW_PRESET_KEYS:
                self.assertIsInstance(data.get("navigator", {}).get("presets", {}).get(k), str,
                                      f"{code}: navigator.presets.{k}")
            ss = data.get("editor", {}).get("sheetStyle", {})
            self.assertIsInstance(ss.get("profiles"), str, f"{code}: sheetStyle.profiles")
            self.assertIsInstance(ss.get("profileSelect"), str, f"{code}: sheetStyle.profileSelect")
            prof = ss.get("profile", {})
            for k in NEW_PROFILE_KEYS:
                if k in ("profiles", "profileSelect"):
                    continue
                self.assertIsInstance(prof.get(k), str, f"{code}: sheetStyle.profile.{k}")


class _BrowserHarness:
    @classmethod
    def _launch(cls):
        if sync_playwright is None:
            raise unittest.SkipTest("playwright not installed")
        cls._pw = sync_playwright().start()
        try:
            cls.browser = cls._pw.chromium.launch(headless=True)
        except Exception as exc:  # pragma: no cover
            raise unittest.SkipTest(f"Chromium unavailable: {exc}")

    @classmethod
    def _teardown(cls):
        try:
            cls.browser.close()
        except Exception:
            pass
        try:
            cls._pw.stop()
        except Exception:
            pass


def _make_server():
    import tempfile

    from novelforge_runtime.presets import PresetStore
    from novelforge_runtime.web import create_server

    class _Diag:
        def snapshot(self, _limit=12):
            return {"events": []}

        def record(self, *_a, **_k):
            return None

    class _Client:
        provider_name = "profiles-test"
        diagnostics = _Diag()

        def health(self):
            return {"ok": True}

    class _Adapter:
        def list_branches(self):
            return []

        def get_state_version(self, branch_uid):
            return 1

    class _Runtime:
        client = _Client()

        def health(self):
            return {"ok": True}

    server = create_server(_Adapter(), _Runtime(), port=0)
    tmpdir = tempfile.mkdtemp(prefix="nf-profiles-")
    server._preset_store = PresetStore(
        ROOT / "NovelForge_v2.2.4.json",
        ROOT / "novelforge_runtime" / "presets_catalog.json",
        Path(tmpdir) / "data" / "presets")
    server._tmpdir = tmpdir
    return server


class _ServerPage:
    """One server thread + one page for the duration of a test."""

    def __init__(self, browser):
        import threading

        self.browser = browser
        self.server = _make_server()
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.page = browser.new_page(viewport={"width": 1440, "height": 900})
        self.page.goto(f"http://127.0.0.1:{self.server.server_port}/", wait_until="load",
                       timeout=20000)
        self.page.wait_for_selector("#btnEditorStyle", state="attached", timeout=15000)

    def close(self):
        try:
            self.page.close()
        except Exception:
            pass
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)
        tmp = getattr(self.server, "_tmpdir", None)
        if tmp:
            import shutil

            shutil.rmtree(tmp, ignore_errors=True)


class StyleProfilesBrowserTest(unittest.TestCase, _BrowserHarness):
    @classmethod
    def setUpClass(cls):
        cls._launch()

    @classmethod
    def tearDownClass(cls):
        cls._teardown()

    def _open_popover(self, page):
        page.click("#btnEditorStyle")
        page.wait_for_timeout(250)
        page.locator("details.style-profiles > summary").click()
        page.wait_for_timeout(150)

    def test_save_reload_apply_rename_delete(self):
        handle = _ServerPage(self.browser)
        page = handle.page
        try:
            self._run_profile_flow(page)
        finally:
            handle.close()

    def _run_profile_flow(self, page):
        try:
            self._open_popover(page)
            # change a control so the profile is non-default
            page.evaluate("""() => {
              const el = document.getElementById('cfgEditorSize');
              el.value = '20';
              el.dispatchEvent(new Event('input', {bubbles: true}));
              el.dispatchEvent(new Event('change', {bubbles: true}));
            }""")
            page.wait_for_timeout(150)
            page.fill("#styleProfileName", "Test Prof")
            page.click("#btnStyleProfileSave")
            page.wait_for_timeout(250)
            status = page.text_content("#styleProfileStatus") or ""
            self.assertIn("Saved profile Test Prof", status, status)
            self.assertTrue(page.locator("#cfgEditorProfile option[value]").count() >= 2)

            # reload: profile must persist in localStorage and be re-appliable
            page.reload()
            page.wait_for_selector("#btnEditorStyle", state="attached", timeout=15000)
            self._open_popover(page)
            options = page.eval_on_selector_all(
                "#cfgEditorProfile option", "els => els.map(e => e.textContent)")
            self.assertIn("Test Prof", options, options)

            # apply it: size control returns to 20
            page.select_option("#cfgEditorProfile", label="Test Prof")
            page.wait_for_timeout(200)
            size = page.input_value("#cfgEditorSize")
            self.assertEqual(size, "20", f"profile not applied, size={size}")

            # rename
            page.fill("#styleProfileName", "Test Prof Renamed")
            page.click("#btnStyleProfileRename")
            page.wait_for_timeout(200)
            options = page.eval_on_selector_all(
                "#cfgEditorProfile option", "els => els.map(e => e.textContent)")
            self.assertIn("Test Prof Renamed", options, options)
            self.assertNotIn("Test Prof", options, options)

            # delete it
            page.select_option("#cfgEditorProfile", label="Test Prof Renamed")
            page.click("#btnStyleProfileDelete")
            page.wait_for_timeout(200)
            options = page.eval_on_selector_all(
                "#cfgEditorProfile option", "els => els.map(e => e.textContent)")
            self.assertNotIn("Test Prof Renamed", options, options)
        finally:
            page.close()


class PromptEditorBrowserTest(unittest.TestCase, _BrowserHarness):
    @classmethod
    def setUpClass(cls):
        cls._launch()

    @classmethod
    def tearDownClass(cls):
        cls._teardown()

    def test_edit_module_content_and_save_new_preset(self):
        handle = _ServerPage(self.browser)
        page = handle.page
        try:
            # open the presets dialog deterministically
            page.evaluate("() => { const d = document.getElementById('presetsDialog'); d.showModal?.(); }")
            # select the built-in default and wait for its modules to render
            page.evaluate("""() => {
              const sel = document.getElementById('presetSelect');
              const builtin = [...sel.options].some(o => o.value === 'builtin_default')
                ? 'builtin_default' : sel.options[0].value;
              sel.value = builtin;
              sel.dispatchEvent(new Event('change', {bubbles: true}));
            }""")
            page.wait_for_selector("#presetModules .preset-module-row", state="attached", timeout=20000)
            page.wait_for_timeout(300)

            identifier = page.evaluate(
                "() => document.querySelector('#presetModules .preset-module-row').dataset.module")
            self.assertTrue(identifier, "no module row found")

            sentinel = f"NF_PROBE_{identifier}_{uuid4().hex}"
            # open the inline editor for that row (click the row's ✎ button) and type the sentinel
            opened = page.evaluate("""([identifier, sentinel]) => {
              const row = document.querySelector(`#presetModules .preset-module-row[data-module="${identifier}"]`);
              if (!row) return false;
              const edit = [...row.querySelectorAll('button')].find(b => b.textContent.trim() === '✎');
              if (!edit) return false;
              edit.click();
              const ta = row.querySelector('textarea.preset-module-content');
              if (!ta) return false;
              ta.focus();
              ta.value = sentinel;
              ta.dispatchEvent(new Event('input', {bubbles: true}));
              return ta.value === sentinel;
            }""", [identifier, sentinel])
            self.assertTrue(opened, "inline content editor did not open/fill for " + identifier)
            page.wait_for_timeout(200)

            # duplicate + save as a NEW user preset
            page.click("#presetNew")
            page.wait_for_timeout(200)
            name = f"Test Edit {uuid4().hex[:8]}"
            page.fill("#presetName", name)
            page.click("#presetSave")
            # wait for the select to move to the newly saved uid
            page.wait_for_function(
                "() => { const s = document.getElementById('presetSelect'); "
                "return s && s.value && s.value !== 'builtin_default'; }",
                timeout=20000)
            page.wait_for_timeout(400)
            new_uid = page.input_value("#presetSelect")
            self.assertNotEqual(new_uid, "builtin_default")

            resolved = page.evaluate("""async (uid) => {
              const r = await fetch('/api/presets/get?uid=' + encodeURIComponent(uid));
              return await r.json();
            }""", new_uid)
            preset = resolved.get("preset") or resolved
            prompts = {p.get("identifier"): p for p in (preset.get("prompts") or [])
                       if isinstance(p, dict)}
            self.assertIn(identifier, prompts, f"edited module {identifier} missing from resolved preset")
            self.assertIn(sentinel, prompts[identifier].get("content", ""),
                          f"content override not applied for {identifier}")
            # it must be a user preset, not the builtin catalog entry
            meta = preset.get("novelforge_meta") or {}
            self.assertFalse(meta.get("builtin", False), "saved preset should be a user preset")
        finally:
            handle.close()


def uuid4():
    import uuid
    return uuid.uuid4()


if __name__ == "__main__":
    unittest.main()
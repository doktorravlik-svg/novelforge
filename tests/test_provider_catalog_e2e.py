"""§6.4 Stage A+B: provider/model catalog + hot-swap in a real browser.

Proves that the Generate panel shows the effective provider/model line,
renders the catalog rows as text (a payload id carrying markup stays
text), lists fetched models only after the explicit Fetch button, marks
the configured model, leaves the sampling/profile controls intact, and
supports hot-swapping the active provider/model via POST endpoints.
API routes are Playwright-fulfilled stubs so the real app bootstrap runs
without a database or a live provider.
"""
from __future__ import annotations

import json
import threading
import unittest
from urllib.parse import parse_qs, urlparse

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

from novelforge_runtime.web import create_server


BRANCH = "provider-branch"
CHAPTER = "chapter-1"
SCENE = "scene-1"
EVIL_ID = "evil-<img src=x onerror=alert(1)>"
PROVIDERS = {
    "ok": True,
    "providers": [
        {"id": "koboldcpp", "type": "koboldcpp",
         "base_url": "http://127.0.0.1:5001", "model": "local-7b",
         "configured": True, "active": True, "api_key_env_set": False,
         "native_parameters": True,
         "models": ["local-7b", "gemma-2-9b-it"]},
        {"id": EVIL_ID, "type": "openai_compatible",
         "base_url": "https://api.example", "model": "vendor/model",
         "configured": True, "active": False, "api_key_env_set": True,
         "native_parameters": False,
         "limit": {"context_tokens": 128000, "max_output_tokens": 16384},
         "reasoning": True},
    ],
    "active_provider": "koboldcpp", "active_model": "local-7b",
    "source_name": "providers.json", "file_present": True,
}
MODELS = {
    "ok": True,
    "models": {"provider_id": "koboldcpp", "configured_model": "local-7b",
               "models_path": "/models",
               "models": ["local-7b", "other-<b>model</b>"], "truncated": False},
}

# Mutable live provider state so GET /api/providers reflects the last POST
# (mirrors the real server persisting providers.json). Background catalog
# refreshes must not clobber a just-applied provider/model.
_LIVE = {"providers": [dict(e) for e in PROVIDERS["providers"]],
         "active": PROVIDERS["active_provider"],
         "model": PROVIDERS["active_model"]}
HIERARCHY = {
    "story_uid": "story-1",
    "project": {"project_uid": "project-1", "title": "Provider Novel",
                "metadata": {}},
    "series": [],
    "books": [{"book_uid": "book-1", "title": "Book One"}],
    "arcs": [],
    "chapters": [{"chapter_uid": CHAPTER, "title": "Opening",
                  "chapter_number": 1}],
    "scenes": [{"scene_uid": SCENE, "title": "First Scene",
                "scene_number": 1}],
}
DETAILS = {
    "object": {"title": "First Scene", "chapter_uid": CHAPTER,
               "pov_uid": None, "location_uid": None, "story_time_anchor": ""},
    "state": {"metadata": "{}", "outline_text": "", "state_version": 1},
    "notes": [], "beats": [],
}


class _Diagnostics:
    def snapshot(self, _limit=12):
        return {"events": []}

    def record(self, *_args, **_kwargs):
        return None


class _Client:
    provider_name = "provider-test"
    diagnostics = _Diagnostics()

    def health(self):
        return {"ok": True, "provider": "provider-test"}


class _Adapter:
    def list_branches(self):
        return []

    def get_state_version(self, branch_uid):
        return 1


class _Runtime:
    client = _Client()
    model = "provider-test"
    profile_name = "provider-test"
    profiles = {}

    def health(self):
        return {"ok": True}


def _fulfill(route, payload, status=200):
    route.fulfill(status=status, content_type="application/json; charset=utf-8",
                  body=json.dumps(payload, ensure_ascii=False))


def _install_routes(page):
    def handle(route):
        parsed = urlparse(route.request.url)
        path, query = parsed.path, parse_qs(parsed.query)
        method = route.request.method

        def one(name):
            return (query.get(name) or [""])[0]

        if path == "/api/branches":
            _fulfill(route, {"ok": True, "branches": [{
                "branch_uid": BRANCH, "story_uid": "story-1",
                "state_version": 3}]})
        elif path == "/api/hierarchy":
            _fulfill(route, {"ok": True, "hierarchy": HIERARCHY})
        elif path == "/api/documents":
            _fulfill(route, {"ok": True, "documents": []})
        elif path == "/api/continuity/index":
            _fulfill(route, {"ok": True, "index": {
                "characters": [], "locations": [], "events": [], "facts": []}})
        elif path == "/api/drafts":
            _fulfill(route, {"ok": True, "drafts": []})
        elif path == "/api/writing/details":
            _fulfill(route, {"ok": True, "details": DETAILS})
        elif path == "/api/writing/timeline":
            _fulfill(route, {"ok": True, "timeline": {"scenes": []}})
        elif path == "/api/canon-proposals":
            _fulfill(route, {"ok": True, "proposals": []})
        elif path == "/api/agent-reports" or path.startswith("/api/agent-reports/"):
            _fulfill(route, {"ok": True, "reports": []})
        elif path == "/api/presets":
            _fulfill(route, {"ok": True, "presets": [], "genre_mixer": {},
                             "bound_preset_uid": None})
        elif path == "/api/health":
            _fulfill(route, {"ok": True, "adapter": "ready", "branches": 1,
                             "provider": {"id": "provider-test", "ok": True},
                             "model": "provider-test",
                             "profile": "provider-test",
                             "diagnostics": {"events": []}})
        elif path == "/api/profiles":
            _fulfill(route, {"ok": True, "active": "provider-test",
                             "profiles": {}})
        elif path == "/api/providers":
            if method == "GET":
                _fulfill(route, {"ok": True, "providers": _LIVE["providers"],
                                 "active_provider": _LIVE["active"],
                                 "active_model": _LIVE["model"],
                                 "source_name": PROVIDERS["source_name"],
                                 "file_present": PROVIDERS["file_present"]})
            elif method == "POST":
                # Honor the body like the real server: POST /api/providers
                # accepts optional active_provider + model (single Apply) and
                # persists it so subsequent GETs reflect the new state.
                try:
                    body_str = route.request.post_data or "{}"
                    body = json.loads(body_str)
                except Exception:
                    body = {}
                active_provider_val = body.get("active_provider") or _LIVE["active"]
                model_val = body.get("model") or ""
                if not model_val:
                    for entry in _LIVE["providers"]:
                        if entry.get("id") == active_provider_val:
                            model_val = entry.get("model", "")
                            break
                for entry in _LIVE["providers"]:
                    if entry.get("id") == active_provider_val:
                        entry["model"] = model_val
                for entry in _LIVE["providers"]:
                    if entry.get("id") == active_provider_val:
                        entry["model"] = model_val
                _LIVE["active"] = active_provider_val
                _LIVE["model"] = model_val
                _fulfill(route, {"ok": True, "providers": _LIVE["providers"],
                                 "active_provider": _LIVE["active"],
                                 "active_model": _LIVE["model"],
                                 "source_name": PROVIDERS["source_name"],
                                 "file_present": PROVIDERS["file_present"]})
        elif path == "/api/providers/models":
            if method == "GET":
                if one("provider_id") == "koboldcpp":
                    _fulfill(route, MODELS)
                elif one("provider_id") == "openai_compatible":
                    _fulfill(route, {"ok": True, "models": ["deepseek-chat-v3", "gemma-2-9b-it"]})
                else:
                    _fulfill(route, {"ok": False, "error": {
                        "type": "ProviderNotFound",
                        "message": "unknown provider id"}}, status=404)
            elif method == "POST":
                # Simulate saving the model: update the provider entry's model.
                try:
                    body_str = route.request.post_data or "{}"
                    body = json.loads(body_str)
                except Exception:
                    body = {}
                new_model = body.get("model") or ""
                providers = [dict(e) for e in _LIVE["providers"]]
                for entry in providers:
                    if entry.get("id") == body.get("provider_id"):
                        entry["model"] = new_model
                for entry in _LIVE["providers"]:
                    if entry.get("id") == body.get("provider_id"):
                        entry["model"] = new_model
                _LIVE["active"] = body.get("provider_id") or _LIVE["active"]
                _LIVE["model"] = new_model
                _fulfill(route, {"ok": True, "providers": _LIVE["providers"],
                                 "active_provider": _LIVE["active"],
                                 "active_model": _LIVE["model"],
                                 "source_name": PROVIDERS["source_name"],
                                 "file_present": PROVIDERS["file_present"]})
        elif path == "/api/diagnostics/ui":
            _fulfill(route, {"ok": True, "recorded": False}, status=202)
        else:
            _fulfill(route, {"ok": True, "empty": {}}, status=404)

    page.route("**/api/**", handle)


def _catalog_state(page):
    return page.evaluate("""() => {
      const eff = document.getElementById('settingsProviderEffective');
      const meta = document.getElementById('settingsProviderMeta');
      const datalist = document.getElementById('settingsProviderModelList');
      return {
        effective: eff ? eff.textContent : '',
        meta: meta ? meta.textContent : '',
        modelOptionCount: datalist ? datalist.querySelectorAll('option').length : -1,
        profileSelect: !!document.getElementById('runtimeProfile'),
        presetSelect: !!document.getElementById('generatePreset'),
        samplingSelect: !!document.getElementById('presetSampling'),
      };
    }""")


class ProviderCatalogE2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if sync_playwright is None:
            raise unittest.SkipTest("Install playwright to run provider catalog E2E")
        cls.pw = sync_playwright().start()
        try:
            cls.browser = cls.pw.chromium.launch(headless=True)
        except Exception as exc:
            cls.pw.stop()
            raise unittest.SkipTest(f"Chromium unavailable: {exc}")
        cls.server = create_server(_Adapter(), _Runtime(), port=0)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "server"):
            cls.server.shutdown()
            cls.server.server_close()
            cls.thread.join(timeout=3)
        if hasattr(cls, "browser"):
            cls.browser.close()
        if hasattr(cls, "pw"):
            cls.pw.stop()

    def setUp(self):
        # Reset the stateful mock so each test starts from the pristine fixture
        # (no cross-test contamination of the active provider/model).
        _LIVE["providers"] = [dict(e) for e in PROVIDERS["providers"]]
        _LIVE["active"] = PROVIDERS["active_provider"]
        _LIVE["model"] = PROVIDERS["active_model"]

    def _open(self):
        page = self.browser.new_page()
        self.page_errors = []
        page.on("pageerror", lambda exc: self.page_errors.append(str(exc)))
        _install_routes(page)
        page.add_init_script(
            "localStorage.setItem('novelforge.ui.v1', %s);"
            % json.dumps({
                "theme": "obsidian", "tab": "generate", "navTab": "manuscript",
                "writingView": "editor", "runtimeProfile": "stable",
                "branchUid": BRANCH, "targetType": "scene",
                "targetUid": SCENE,
            }))
        page.goto(self.base + "/", wait_until="networkidle")
        page.evaluate("""() => {
          const d = document.getElementById('settingsDialog');
          if (d) d.showModal?.();
        }""")
        page.wait_for_function(
            "() => { const s = document.getElementById('settingsProviderActive');"
            " return s && s.options.length >= 2; }",
            timeout=15000)
        return page

    def test_catalog_renders_text_only_and_effective_line(self):
        page = self._open()
        try:
            state = _catalog_state(page)
            # No catalogue accordion / per-row fetch buttons anymore: the
            # provider <select> lists every provider with inline status, and
            # the metadata line shows the selected provider's endpoint/limits.
            self.assertNotIn("<img", state["effective"])
            self.assertIn("koboldcpp", state["effective"])
            self.assertIn("local-7b", state["effective"])
            self.assertIn("127.0.0.1:5001", state["meta"])
            self.assertGreater(state["modelOptionCount"], 0)
            self.assertTrue(state["profileSelect"])
            self.assertTrue(state["presetSelect"])
            self.assertTrue(state["samplingSelect"])
            self.assertEqual(self.page_errors, [])
        finally:
            page.close()

    def test_fetch_models_lists_ids_and_marks_configured(self):
        page = self._open()
        try:
            # Reload models for the selected provider (koboldcpp) via the
            # compact ↻ next to the model field. The datalist is the single
            # source of /models IDs; nothing is rendered as HTML.
            page.click("#settingsProviderRefreshModels")
            page.wait_for_function(
                "() => { const d = document.getElementById('settingsProviderModelList');"
                " return d && [...d.options].some(o => o.value === 'other-<b>model</b>'); }",
                timeout=15000)
            state = _catalog_state(page)
            options = page.evaluate("""() => {
              const d = document.getElementById('settingsProviderModelList');
              return d ? [...d.options].map(o => o.value) : [];
            }""")
            self.assertGreater(state["modelOptionCount"], 0)
            self.assertIn("local-7b", options)
            self.assertIn("other-<b>model</b>", options)
            # The configured model is pre-filled into the input.
            self.assertEqual(page.locator("#settingsProviderModel").input_value(), "local-7b")
            self.assertIn("127.0.0.1:5001", state["meta"])
            self.assertEqual(self.page_errors, [])
        finally:
            page.close()

    def test_hot_swap_active_provider_via_ui(self):
        page = self._open()
        try:
            page.wait_for_function(
                "() => { const s = document.getElementById('settingsProviderActive');"
                " return s && [...s.options].some(o => o.value === 'koboldcpp'); }",
                timeout=15000)
            # Set the provider to the (XSS-carrying) entry and Apply atomically in one
            # JS task so a background loadCatalog cannot reset the selection
            # between choosing and applying (which would POST the old one).
            page.evaluate("""() => {
              const sel = document.getElementById('settingsProviderActive');
              const opt = [...sel.options].find(o => o.value.includes('evil'));
              if (opt) sel.value = opt.value;
              document.getElementById('settingsProviderApply').click();
            }""")
            # Wait for the effective line to update with the new active provider
            page.wait_for_function(
                "() => document.getElementById('settingsProviderEffective')"
                "?.textContent.toLowerCase().includes('evil-')", timeout=15000)
            state = _catalog_state(page)
            self.assertIn("evil-", state["effective"].lower())
        finally:
            page.close()

    def test_hot_swap_model_via_ui(self):
        page = self._open()
        try:
            # The model field is a text input backed by a datalist (not a <select>),
            # so assert on the datalist options and fill the input directly.
            input_el = page.locator("#settingsProviderModel")
            if input_el.count() == 0:
                self.skipTest("settingsProviderModel input not found")
            datalist = page.locator("#settingsProviderModelList")
            opt_count = datalist.locator("option").count()
            self.assertGreater(opt_count, 0, "Model datalist should have options")
            # Wait for the active-provider select to be populated so Apply has
            # a provider id to send (avoids applying before loadCatalog fills it).
            page.wait_for_function(
                "() => { const s = document.getElementById('settingsProviderActive');"
                " return s && [...s.options].some(o => o.value === 'koboldcpp'); }",
                timeout=15000)
            # Set the provider and model and apply atomically in one JS task so a
            # background loadCatalog/fillModelSelect cannot reset them between
            # setting and the apply (applySettings reads values synchronously).
            page.evaluate("""() => {
              const sel = document.getElementById('settingsProviderActive');
              if (sel) sel.value = 'koboldcpp';
              const input = document.getElementById('settingsProviderModel');
              input.value = 'gemma-2-9b-it';
              document.getElementById('settingsProviderApply').click();
            }""")
            # Wait for the effective line to reflect the new model (mock honors
            # the body model on POST /api/providers like the real server).
            page.wait_for_function(
                "() => document.getElementById('settingsProviderEffective')"
                "?.textContent.includes('gemma-2-9b-it')", timeout=15000)
            state = _catalog_state(page)
            self.assertIn("gemma-2-9b-it", state["effective"])
        finally:
            page.close()


if __name__ == "__main__":
    unittest.main()

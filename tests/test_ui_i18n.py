"""UI i18n regression: key coverage, ICU pluralization, workflow compile paths."""
import json, re, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "novelforge_runtime" / "web"

def leaf(d, key):
    cur = d
    for part in key.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur if isinstance(cur, str) else None

def flat(d, prefix=""):
    out = {}
    for k, v in d.items():
        path = f"{prefix}.{k}" if prefix else k
        if isinstance(v, dict):
            out.update(flat(v, path))
        else:
            out[path] = v
    return out

class I18nTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ru = json.loads((WEB / "locales" / "ru.json").read_text(encoding="utf-8"))
        cls.en = json.loads((WEB / "locales" / "en.json").read_text(encoding="utf-8"))
        cls.html = (WEB / "index.html").read_text(encoding="utf-8")
        cls.locales = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted((WEB / "locales").glob("*.json")) if p.name != "regions.json"}
        cls.js = "\n".join(p.read_text(encoding="utf-8") for p in [WEB / "app.js"] + sorted((WEB / "modules").glob("*.js")))
        html_keys = set(re.findall(r'data-i18n(?:-title)?="([^"]+)"', cls.html))
        js_keys = set(re.findall(r'\bt\(\s*"([A-Za-z0-9_.]+)"', cls.js))
        js_keys |= set(re.findall(r'\btr\(\s*"([A-Za-z0-9_.]+)"', cls.js))
        cls.keys = html_keys | js_keys

    def test_static_and_dynamic_keys_resolve_in_ru(self):
        missing = sorted(k for k in self.keys if leaf(self.ru, k) is None)
        self.assertEqual(missing, [], f"missing ru keys: {missing}")

    def test_en_coverage_report(self):
        # Keys referenced from markup/JS must resolve in en (the fallback
        # dictionary) — a missing en key renders the raw key in every locale.
        missing = sorted(k for k in self.keys if leaf(self.en, k) is None)
        self.assertEqual(missing, [], f"missing en keys: {missing[:20]}")

    def test_no_dead_t_fallbacks_for_new_keys(self):
        # t(key) returns the key itself when missing, so `t("…") || "…"` is
        # dead code that silently leaks English into other locales. The
        # legacy runtime still carries hundreds of those fallbacks (tracked
        # cleanup); keys added by the 2026-12-11 defect-pass must resolve
        # from the dictionaries without the || form.
        new_keys = {
            "navigator.nodeTypes.", "navigator.addNode", "navigator.nodeName",
            "navigator.move.",
            "navigator.branchVersion", "editor.unsavedChangesTitle",
            "editor.discardChanges", "editor.acceptConfirmTitle",
            "editor.rejectConfirmTitle", "editor.acceptConfirmMessage",
            "editor.rejectConfirmMessage", "editor.candidateAccepted",
            "editor.candidateRejected", "editor.candidateReviewed",
            "editor.versionLabel", "editor.draftStatus.",
            "agents.stale", "agents.sourceCandidate", "agents.branchVersion",
            "agents.branchVersionWord", "agents.staleReasons", "agents.reportHash",
            "agents.staleWithReasons", "agents.runRoleReport", "agents.queueingRole",
            "agents.preparingRole", "agents.rolePreparing", "agents.providerModel",
            "agents.candidateCreatedHint", "agents.contextBlocks",
            "canon.reviewReasonTitle", "forms.remove", "forms.removeContinuityRow",
            "forms.documentCreated", "commands.openContinuityChecks",
            "commands.openCanonExtraction", "commands.noMatches",
            "api.requestFailed", "api.error.",
        }
        found = re.findall(r'window\.NF_I18N\?\.t\("([A-Za-z0-9_.]+)"[^)]*\)\s*\|\|', self.js)
        exact = {p for p in new_keys if not p.endswith(".")}
        prefixed = {p for p in new_keys if p.endswith(".")}
        bad = sorted({k for k in found if k in exact or any(k.startswith(p) for p in prefixed)})
        self.assertEqual(bad, [], f"dead t() || fallbacks on new keys: {bad[:20]}")

    def test_locale_key_parity_and_placeholders_vs_en(self):
        en_flat = flat(self.en)
        for code, data in self.locales.items():
            loc_flat = flat(data)
            self.assertEqual(set(loc_flat), set(en_flat), f"{code}: key parity vs en")
            self.assertEqual([k for k, v in loc_flat.items() if not str(v).strip()], [], f"{code}: empty values")
            bad = [k for k in en_flat if set(re.findall(r"\{(\w+)", str(en_flat[k]))) != set(re.findall(r"\{(\w+)", str(loc_flat.get(k, ""))))]
            # icu plural templates may legitimately differ in clause keywords; only simple placeholders must match
            simple_bad = [k for k in bad if not re.search(r"\{\w+,\s*plural\b", str(en_flat[k]))]
            self.assertEqual(simple_bad, [], f"{code}: placeholder mismatch: {simple_bad[:5]}")

    def test_provenance_keys_present_in_all_ui_locales(self):
        # Slice 2 badge contract: short [AI]/[Author] tags plus mixed/import/
        # unknown descriptions must resolve in every shipped UI locale, not
        # only ru (en is the i18n fallback, stubs must not silently drop them).
        prov_keys = [
            "editor.provenance.ai", "editor.provenance.human", "editor.provenance.revision",
            "editor.provenance.mixed", "editor.provenance.import", "editor.provenance.unknown",
            "editor.provenance.aiTag", "editor.provenance.humanTag", "editor.provenance.mixedTag",
            "editor.provenance.importTag", "editor.provenance.unknownTag",
        ]
        for path in sorted((WEB / "locales").glob("*.json")):
            if path.name == "regions.json":
                continue
            data = json.loads(path.read_text(encoding="utf-8"))
            missing = [k for k in prov_keys if not (leaf(data, k) or "").strip()]
            self.assertEqual(missing, [], f"{path.name}: missing provenance keys: {missing}")
        ru_prov = {k: leaf(self.ru, k) for k in prov_keys}
        self.assertEqual(ru_prov["editor.provenance.aiTag"], "[ИИ]")
        self.assertEqual(ru_prov["editor.provenance.humanTag"], "[Автор]")
        self.assertEqual(ru_prov["editor.provenance.mixedTag"], "[ИИ+Автор]")
        self.assertEqual(ru_prov["editor.provenance.importTag"], "[Импорт]")
        self.assertEqual(ru_prov["editor.provenance.unknownTag"], "[?]")

    def test_no_wrong_key_regressions(self):
        self.assertNotIn('<option data-i18n="editor.generate.mode"', self.html)
        self.assertNotIn('data-i18n="app.workspaceControls.themeSelect.obsidian">English', self.html)
        self.assertIn('id="testProvider"', self.html)
        self.assertIn('data-i18n="app.status.testModel"', self.html)
        self.assertIn('data-i18n="app.status.providerTestStatus.idle"', self.html)

    def test_canon_dialog_and_theme_accessibility_keys(self):
        # Canon confirmations (approve/reject/apply) and the theme select's
        # accessible name must resolve in every shipped locale, en is the
        # fallback dictionary and ru/uk are fully translated.
        canon_keys = [
            "canon.approveTitle", "canon.rejectTitle", "canon.applyTitle",
            "canon.applyMessage", "canon.applied", "canon.reviewed",
            "accessibility.theme", "api.error.VersionConflict",
        ]
        for path in sorted((WEB / "locales").glob("*.json")):
            if path.name == "regions.json":
                continue
            data = json.loads(path.read_text(encoding="utf-8"))
            missing = [k for k in canon_keys if not (leaf(data, k) or "").strip()]
            self.assertEqual(missing, [], f"{path.name}: missing canon dialog keys: {missing}")
        self.assertEqual(leaf(self.ru, "canon.applied"), "Предложение Canon применено")
        self.assertEqual(leaf(self.ru, "accessibility.theme"), "Тема интерфейса")

    def test_workflow_compile_paths_exist(self):
        yml = (ROOT / ".github" / "workflows" / "adapter-tests.yml").read_text(encoding="utf-8")
        block = yml.split("Compile adapter and test modules", 1)[1].split("- name:", 1)[0]
        paths = re.findall(r'[\w./-]+\.(?:py|mjs|js)', block)
        missing = [p for p in paths if not (ROOT / p).exists()]
        self.assertEqual(missing, [], f"workflow compiles missing files: {missing}")

    @unittest.skipUnless(shutil.which("node"), "node not available")
    def test_region_profile_gates_editor_counter(self):
        harness = (
            'import { createI18n } from ' + json.dumps((WEB / "modules" / "i18n.js").as_uri()) + ';\n'
            'import { readFileSync } from "node:fs";\n'
            'globalThis.document = { documentElement: {} };\n'
            'globalThis.localStorage = { setItem(){}, getItem(){ return null; } };\n'
            'const base = ' + json.dumps(WEB.as_uri() + "/") + ';\n'
            'globalThis.fetch = async (url) => ({ ok: true, json: async () => JSON.parse(readFileSync(new URL("." + url, base), "utf-8")) });\n'
            'const i18n = createI18n({ $: () => null, state: {} });\n'
            'await i18n.loadRegions();\n'
            'const profiles = {\n'
            '  ru: i18n.getRegionProfile("ru"),\n'
            '  enUS: i18n.getRegionProfile("en-US"),\n'
            '  enAU: i18n.getRegionProfile("en-AU"),\n'
            '  enFallback: i18n.getRegionProfile("en"),\n'
            '  ja: i18n.getRegionProfile("ja")\n'
            '};\n'
            'console.log(JSON.stringify(profiles));\n'
        )
        with tempfile.TemporaryDirectory() as td:
            hp = Path(td) / "h.mjs"; hp.write_text(harness, encoding="utf-8")
            out = subprocess.run([shutil.which("node"), str(hp)], capture_output=True, text=True, check=True)
        got = json.loads(out.stdout.strip().splitlines()[-1])
        self.assertTrue(got["ru"]["wordDisplay"])
        self.assertTrue(got["ru"]["characterDisplay"])
        self.assertTrue(got["enUS"]["wordDisplay"])
        self.assertFalse(got["enUS"]["characterDisplay"])
        self.assertTrue(got["enAU"]["wordDisplay"])
        self.assertTrue(got["enAU"]["characterDisplay"])
        self.assertFalse(got["enFallback"]["characterDisplay"])
        self.assertFalse(got["ja"]["wordDisplay"])
        self.assertTrue(got["ja"]["characterDisplay"])

    @unittest.skipUnless(shutil.which("node"), "node not available")
    def test_format_date_uses_region_profile(self):
        harness = (
            'import { createI18n } from ' + json.dumps((WEB / "modules" / "i18n.js").as_uri()) + ';\n'
            'import { readFileSync } from "node:fs";\n'
            'globalThis.document = { documentElement: {} };\n'
            'globalThis.localStorage = { setItem(){}, getItem(){ return null; } };\n'
            'const base = ' + json.dumps(WEB.as_uri() + "/") + ';\n'
            'globalThis.fetch = async (url) => ({ ok: true, json: async () => JSON.parse(readFileSync(new URL("." + url, base), "utf-8")) });\n'
            'const i18n = createI18n({ $: () => null, state: {} });\n'
            'await i18n.loadRegions();\n'
            'const stamp = "2024-03-05T12:00:00";\n'
            'const out = {\n'
            '  ru: i18n.formatDate(stamp, "ru"),\n'
            '  enUS: i18n.formatDate(stamp, "en-US"),\n'
            '  enAU: i18n.formatDate(stamp, "en-AU"),\n'
            '  ja: i18n.formatDate(stamp, "ja"),\n'
            '  empty: i18n.formatDate("", "ru"),\n'
            '  missing: i18n.formatDate(null, "ru"),\n'
            '  invalid: i18n.formatDate("not-a-date", "ru"),\n'
            '  dateOnlyRu: i18n.formatDate("2026-12-09", "ru"),\n'
            '  dateOnlySlash: i18n.formatDate("2026/12/09", "en-US"),\n'
            '  dateOnlyJa: i18n.formatDate("2026-12-09", "ja"),\n'
            '  spaceRu: i18n.formatDate("2026-12-09 07:06:00", "ru"),\n'
            '  spaceEn: i18n.formatDate("2026-12-09 07:06:00", "en-US"),\n'
            '  epochSeconds: i18n.formatDate(1765281600, "en-US"),\n'
            '  epochMilliseconds: i18n.formatDate(1765281600000, "en-US"),\n'
            '  epochString: i18n.formatDate("1765281600", "en-US"),\n'
            '  zeroEpoch: i18n.formatDate(0, "en-US")\n'
            '};\n'
            'console.log(JSON.stringify(out));\n'
        )
        with tempfile.TemporaryDirectory() as td:
            hp = Path(td) / "h.mjs"; hp.write_text(harness, encoding="utf-8")
            out = subprocess.run([shutil.which("node"), str(hp)], capture_output=True, text=True, check=True)
        got = json.loads(out.stdout.strip().splitlines()[-1])
        self.assertEqual(got["ru"], "05.03.2024")
        self.assertEqual(got["enUS"], "03/05/2024")
        self.assertEqual(got["enAU"], "05/03/2024")
        self.assertEqual(got["ja"], "2024/03/05")
        self.assertEqual(got["empty"], "")
        self.assertEqual(got["missing"], "")
        self.assertEqual(got["invalid"], "not-a-date")
        # Date-only strings must not shift a day under western timezones
        # (new Date("2026-12-09") is UTC midnight -> 08.12 in UTC-5).
        self.assertEqual(got["dateOnlyRu"], "09.12.2026")
        self.assertEqual(got["dateOnlySlash"], "12/09/2026")
        self.assertEqual(got["dateOnlyJa"], "2026/12/09")
        # Naive space-separated timestamps (SQLite CURRENT_TIMESTAMP shape)
        # must parse as local time everywhere, incl. engines that reject
        # "YYYY-MM-DD HH:mm:ss" outright (older Safari -> Invalid Date).
        self.assertEqual(got["spaceRu"], "09.12.2026")
        self.assertEqual(got["spaceEn"], "12/09/2026")
        self.assertEqual(got["epochSeconds"], "12/09/2025")
        self.assertEqual(got["epochMilliseconds"], "12/09/2025")
        self.assertEqual(got["epochString"], "12/09/2025")
        self.assertEqual(got["zeroEpoch"], "")
        self.assertEqual(got["epochMilliseconds"], "12/09/2025")
        self.assertEqual(got["epochString"], "12/09/2025")
        self.assertEqual(got["zeroEpoch"], "")

    @unittest.skipUnless(shutil.which("node"), "node not available")
    def test_cjk_stub_locales_load_and_count_characters(self):
        # ja/ko/zh ship as en.json copies with localized counter strings;
        # their region profiles are character-only, so the editor counter
        # must render editorCharCount (not the words fallback).
        harness = (
            'import { createI18n } from ' + json.dumps((WEB / "modules" / "i18n.js").as_uri()) + ';\n'
            'import { readFileSync } from "node:fs";\n'
            'globalThis.document = { documentElement: {} };\n'
            'globalThis.localStorage = { setItem(){}, getItem(){ return null; } };\n'
            'const base = ' + json.dumps(WEB.as_uri() + "/") + ';\n'
            'globalThis.fetch = async (url) => ({ ok: true, json: async () => JSON.parse(readFileSync(new URL("." + url, base), "utf-8")) });\n'
            'const i18n = createI18n({ $: () => null, state: {} });\n'
            'await i18n.loadRegions();\n'
            'const out = {};\n'
            'for (const code of ["ja", "ko", "zh"]) {\n'
            '  const ok = await i18n.setLang(code);\n'
            '  const profile = i18n.getRegionProfile(code);\n'
            '  out[code] = { loaded: ok, wordDisplay: profile.wordDisplay, characterDisplay: profile.characterDisplay,\n'
            '    chars: i18n.t("app.editorCharCount", { count: 42 }),\n'
            '    words: i18n.t("app.editorWordCount", { count: 3 }) };\n'
            '}\n'
            'console.log(JSON.stringify(out));\n'
        )
        with tempfile.TemporaryDirectory() as td:
            hp = Path(td) / "h.mjs"; hp.write_text(harness, encoding="utf-8")
            out = subprocess.run([shutil.which("node"), str(hp)], capture_output=True, text=True, check=True)
        got = json.loads(out.stdout.strip().splitlines()[-1])
        for code, char_word in [("ja", "文字"), ("ko", "문자"), ("zh", "字")]:
            self.assertTrue(got[code]["loaded"], f"{code} stub locale failed to load")
            self.assertFalse(got[code]["wordDisplay"], f"{code} profile must hide the word counter")
            self.assertTrue(got[code]["characterDisplay"], f"{code} profile must show the character counter")
            self.assertIn("42", got[code]["chars"])
            self.assertIn(char_word, got[code]["chars"])
            self.assertIn("3", got[code]["words"])

    @unittest.skipUnless(shutil.which("node"), "node not available")
    def test_pluralization_ru(self):
        harness = (
            'import { createI18n } from ' + json.dumps((WEB / "modules" / "i18n.js").as_uri()) + ';\n'
            'import { readFileSync } from "node:fs";\n'
            'globalThis.document = { documentElement: {} };\n'
            'globalThis.localStorage = { setItem(){}, getItem(){ return null; } };\n'
            'const base = ' + json.dumps(WEB.as_uri() + "/") + ';\n'
            'globalThis.fetch = async (url) => ({ ok: true, json: async () => JSON.parse(readFileSync(new URL("." + url, base), "utf-8")) });\n'
            'const i18n = createI18n({ $: () => null, state: {} });\n'
            'await i18n.setLang("ru");\n'
            'console.log(JSON.stringify([1,2,5,21].map(c => i18n.t("inspector.candidates.count", {count:c})).concat([i18n.t("app.editorWordCount", {count:3})])));\n'
        )
        with tempfile.TemporaryDirectory() as td:
            hp = Path(td) / "h.mjs"; hp.write_text(harness, encoding="utf-8")
            out = subprocess.run([shutil.which("node"), str(hp)], capture_output=True, text=True, check=True)
        got = json.loads(out.stdout.strip().splitlines()[-1])
        self.assertEqual(got, ["1 версия", "2 версии", "5 версий", "21 версия",
                               "3 слова · буфер редактора (не принятая рукопись)"])

    @unittest.skipUnless(shutil.which("node"), "node not available")
    def test_plural_fractional_fallback_ru(self):
        # Intl.PluralRules("ru").select(1.5) == "other"; ru templates define
        # one/few/many only, so formatPlural must fall back other -> many.
        harness = (
            'import { createI18n } from ' + json.dumps((WEB / "modules" / "i18n.js").as_uri()) + ';\n'
            'globalThis.document = { documentElement: {} };\n'
            'globalThis.localStorage = { setItem(){}, getItem(){ return null; } };\n'
            'const base = ' + json.dumps(WEB.as_uri() + "/") + ';\n'
            'globalThis.fetch = async (url) => ({ ok: true, json: async () => JSON.parse((await import("node:fs")).readFileSync(new URL("." + url, base), "utf-8")) });\n'
            'const i18n = createI18n({ $: () => null, state: {} });\n'
            'await i18n.setLang("ru");\n'
            'console.log(JSON.stringify(i18n.t("inspector.candidates.count", {count: 1.5})));\n'
        )
        with tempfile.TemporaryDirectory() as td:
            hp = Path(td) / "h.mjs"; hp.write_text(harness, encoding="utf-8")
            out = subprocess.run([shutil.which("node"), str(hp)], capture_output=True, text=True, check=True)
        got = json.loads(out.stdout.strip().splitlines()[-1])
        self.assertEqual(got, "1,5 версий")

    def test_prompt_language_isolation_from_ui_lang(self):
        # Phase 1 §4 invariant: nf_lang lives only in the browser
        # (localStorage in i18n.js). The backend must have no channel that
        # lets ui_lang reach build_core_prompt() or the Agent Role
        # instructions. Phase 4 deliberately added the third, independent
        # output_lang contour (prose language): an explicit short English
        # system directive, resolved from the Generate override or project
        # metadata — never from ui_lang. prompt_lang still must not exist.
        import inspect
        import os
        import sys as _sys
        if str(ROOT) not in _sys.path:
            _sys.path.insert(0, str(ROOT))
        from novelforge_runtime.core_prompt import build_core_prompt
        from novelforge_runtime.runtime import NovelForgeRuntime, output_language_directive
        from novelforge_runtime.agent_roles import AgentRoleRunner, ROLE_DEFINITIONS

        sig = inspect.signature(build_core_prompt)
        self.assertEqual(set(sig.parameters), {"core_source", "mode"})
        forbidden = {"ui_lang", "prompt_lang", "nf_lang", "locale"}
        self.assertFalse(forbidden & set(inspect.signature(NovelForgeRuntime.generate).parameters))
        self.assertFalse(forbidden & set(inspect.signature(AgentRoleRunner.run).parameters))
        # The deliberate Phase 4 channel: exactly one output_lang parameter,
        # defaulting to None (no directive) on both generation entry points.
        self.assertIsNone(inspect.signature(NovelForgeRuntime.generate).parameters["output_lang"].default)
        self.assertIsNone(inspect.signature(AgentRoleRunner.run).parameters["output_lang"].default)
        # The directive itself stays in English and pins structural tags.
        self.assertEqual(output_language_directive("Russian"),
                         "Write the prose strictly in Russian, while keeping all structural tags, "
                         "JSON keys and [TRACKER_UPDATE] fields strictly in English.")

        # build_core_prompt is deterministic and env-independent for every mode.
        core = {"prompts": [
            {"identifier": "base", "enabled": True, "content": "BASE"},
            {"identifier": "mode_universal_hybrid", "enabled": True, "content": "UNIVERSAL"},
            {"identifier": "mode_novel_pure", "enabled": True, "content": "NOVEL"},
            {"identifier": "mode_roleplay_strict", "enabled": True, "content": "RP"},
            {"identifier": "mode_cowriter", "enabled": True, "content": "COWRITER"},
            {"identifier": "mode_director", "enabled": True, "content": "DIRECTOR"},
        ], "prompt_order": [
            {"identifier": "base", "enabled": True},
            {"identifier": "mode_universal_hybrid", "enabled": True},
            {"identifier": "mode_novel_pure", "enabled": True},
            {"identifier": "mode_roleplay_strict", "enabled": True},
            {"identifier": "mode_cowriter", "enabled": True},
            {"identifier": "mode_director", "enabled": True},
        ]}
        expected = {
            None: "BASE\n\nUNIVERSAL\n\nNOVEL\n\nRP\n\nCOWRITER\n\nDIRECTOR",
            "Universal": "BASE\n\nUNIVERSAL",
            "Novel": "BASE\n\nNOVEL",
            "RP": "BASE\n\nRP",
            "Co-writer": "BASE\n\nCOWRITER",
            "Director": "BASE\n\nDIRECTOR",
        }
        saved_env = {k: os.environ.get(k) for k in ("NF_LANG", "NOVELFORGE_LANG", "UI_LANG")}
        try:
            for trap in (None, "ru", "uk", "en"):
                for key in saved_env:
                    if trap is None:
                        os.environ.pop(key, None)
                    else:
                        os.environ[key] = trap
                for mode, want in expected.items():
                    self.assertEqual(build_core_prompt(core, mode), want,
                                     f"mode={mode!r} NF_LANG={trap!r}")
        finally:
            for key, value in saved_env.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value

        # A language kwarg must be rejected, not silently ignored.
        with self.assertRaises(TypeError):
            build_core_prompt(core, "Universal", lang="ru")

        # Role instructions stay English literals in the definitions.
        for role_id, spec in ROLE_DEFINITIONS.items():
            self.assertTrue(spec["instruction"].startswith(("You ", "Write ", "Review ", "Respond ")),
                            f"{role_id}: instruction must stay an English literal")

        # No backend source may reference the browser language keys. The one
        # deliberate exception is output_lang (Phase 4 prose contour) in the
        # generation stack; core_prompt.py must stay free of it entirely.
        backend = ROOT / "novelforge_runtime"
        import re as _re
        for name in ("core_prompt.py", "runtime.py", "agent_roles.py", "web.py"):
            src = (backend / name).read_text(encoding="utf-8")
            for token in ("nf_lang", "ui_lang", "localStorage"):
                self.assertNotIn(token, src, f"{name} must not reference {token}")
            # Bare prompt_lang is forbidden; the Phase 6 field
            # system_prompt_lang is a different identifier and is allowed.
            self.assertIsNone(_re.search(r"\bprompt_lang\b", src),
                              f"{name} must not reference prompt_lang")
        self.assertNotIn("output_lang", (backend / "core_prompt.py").read_text(encoding="utf-8"),
                         "core_prompt.py must not reference output_lang (prompt_lang stays en)")
        # Phase 6 deliberately added system_prompt_lang as provider-profile
        # infrastructure (en|zh choice, default en). It is carried on the
        # provider/runtime, never rendered by build_core_prompt, and must not
        # follow ui_lang. core_prompt.py stays free of it entirely.
        self.assertNotIn("system_prompt_lang", (backend / "core_prompt.py").read_text(encoding="utf-8"),
                         "core_prompt.py must not reference system_prompt_lang")

        # Live path: a review role's system message is assembled from the
        # English prefix + label + instruction, under any env trap.
        import importlib.util
        _spec = importlib.util.spec_from_file_location(
            "test_agent_roles_iso", ROOT / "tests" / "test_agent_roles.py")
        _mod = importlib.util.module_from_spec(_spec)
        _spec.loader.exec_module(_mod)
        FakeRuntime = _mod.FakeRuntime
        for trap in ("ru", "uk"):
            os.environ["NF_LANG"] = trap
            try:
                runtime = FakeRuntime()
                runner = AgentRoleRunner(runtime)
                runner.run("continuity_editor", "branch-1", "Check continuity.",
                           target_type="freeform", target_uid="doc-1",
                           source_draft_uid="draft-1")
            finally:
                os.environ.pop("NF_LANG", None)
            messages = runtime.client.calls[-1][0]
            self.assertEqual(messages[0]["role"], "system")
            self.assertTrue(messages[0]["content"].startswith(
                "You are one explicitly invoked NovelForge review/planning role."))
            self.assertIn("ROLE: Continuity Editor\n" + ROLE_DEFINITIONS["continuity_editor"]["instruction"],
                          messages[0]["content"])

if __name__ == "__main__":
    unittest.main()

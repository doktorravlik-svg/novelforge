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

class I18nTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ru = json.loads((WEB / "locales" / "ru.json").read_text(encoding="utf-8"))
        cls.en = json.loads((WEB / "locales" / "en.json").read_text(encoding="utf-8"))
        cls.html = (WEB / "index.html").read_text(encoding="utf-8")
        cls.js = "\n".join(p.read_text(encoding="utf-8") for p in [WEB / "app.js"] + sorted((WEB / "modules").glob("*.js")))
        html_keys = set(re.findall(r'data-i18n(?:-title)?="([^"]+)"', cls.html))
        js_keys = set(re.findall(r'\bt\(\s*"([A-Za-z0-9_.]+)"', cls.js))
        cls.keys = html_keys | js_keys

    def test_static_and_dynamic_keys_resolve_in_ru(self):
        missing = sorted(k for k in self.keys if leaf(self.ru, k) is None)
        self.assertEqual(missing, [], f"missing ru keys: {missing}")

    def test_en_coverage_report(self):
        missing = sorted(k for k in self.keys if leaf(self.en, k) is None)
        if missing:
            print(f"[i18n] WARNING: {len(missing)} keys missing in en.json (follow-up E9.1b): {missing[:10]}")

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
        self.assertIn('id="testProvider" data-i18n="app.status.testModel"', self.html)
        self.assertIn('data-i18n="app.status.providerTestStatus.idle"', self.html)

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
            '  spaceEn: i18n.formatDate("2026-12-09 07:06:00", "en-US")\n'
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

if __name__ == "__main__":
    unittest.main()

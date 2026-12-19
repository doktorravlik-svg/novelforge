"""E9.0+E9.1 hotfix: unblock CI, fix i18n plural/keys/re-render. Fail-closed anchors."""
import json, re, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "novelforge_runtime" / "web"
changed = []

def edit(rel, pairs):
    p = ROOT / rel if not rel.startswith("novelforge_runtime/web") else WEB / rel.split("web/")[-1]
    src = p.read_text(encoding="utf-8"); orig = src
    for old, new, cnt in pairs:
        n = src.count(old)
        assert n >= (1 if cnt == -1 else cnt), f"ANCHOR MISSING in {rel}: {old[:70]!r} (found {n})"
        src = src.replace(old, new) if cnt == -1 else src.replace(old, new, cnt)
    if src != orig:
        p.write_text(src, encoding="utf-8"); changed.append(rel)

def sub(rel, pattern, repl, flags=0):
    p = ROOT / rel if not rel.startswith("novelforge_runtime/web") else WEB / rel.split("web/")[-1]
    src = p.read_text(encoding="utf-8")
    out, n = re.subn(pattern, lambda m: repl, src, count=1, flags=flags)
    assert n == 1, f"REGEX ANCHOR MISSING in {rel}: {pattern[:70]!r}"
    p.write_text(out, encoding="utf-8"); changed.append(rel)

# 2) i18n.js: brace-balanced ICU plural
NEW_PLURAL = '''  function formatPlural(template, count) {
    if (!template) return String(count);
    try {
      const start = template.indexOf("{count,");
      if (start < 0) return template.replace("{count}", count.toLocaleString());
      let depth = 0, end = -1;
      for (let i = start; i < template.length; i++) {
        const ch = template[i];
        if (ch === "{") depth++;
        else if (ch === "}") { depth--; if (depth === 0) { end = i; break; } }
      }
      if (end < 0) return template.replace("{count}", count.toLocaleString());
      const inner = template.slice(start + 1, end);
      const pidx = inner.indexOf("plural");
      const body = inner.slice(inner.indexOf(",", pidx) + 1);
      const forms = {};
      const clauseRegex = /(\\w+)\\s*\\{([^{}]*)\\}/g;
      let m;
      while ((m = clauseRegex.exec(body)) !== null) forms[m[1]] = m[2];
      const category = new Intl.PluralRules(currentLang, { type: "cardinal" }).select(count);
      const text = forms[category] !== undefined ? forms[category] : (forms.other !== undefined ? forms.other : "");
      return template.slice(0, start) + text.replace(/#/g, count.toLocaleString()) + template.slice(end + 1);
    } catch (e) {
      return template.replace("{count}", count.toLocaleString());
    }
  }
'''
sub("novelforge_runtime/web/modules/i18n.js",
    r"  function formatPlural\(template, count\) \{.*?\n  \}\n", NEW_PLURAL, re.S)

# 3) locales: add missing keys (ru + en)
ADD = {
    "ru": {"app.status.testModel": "Проверить ответ модели",
           "app.status.providerTestStatus.idle": "Тест инференса ещё не запускался",
           "app.workspaceControls.status": "Работа через кандидатов",
           "editor.generate.modes.novel": "Novel", "editor.generate.modes.coWriter": "Co-writer",
           "editor.generate.modes.universal": "Universal",
           "inspector.scene.details.continuity.presenceTitle": "Присутствие и перемещение персонажей",
           "inspector.scene.details.continuity.eventsTitle": "События",
           "common.none": "нет", "common.unknown": "неизвестно"},
    "en": {"app.status.testModel": "Test model response",
           "app.status.providerTestStatus.idle": "No inference test run yet",
           "app.workspaceControls.status": "Candidate-first authoring",
           "editor.generate.modes.novel": "Novel", "editor.generate.modes.coWriter": "Co-writer",
           "editor.generate.modes.universal": "Universal",
           "inspector.scene.details.continuity.presenceTitle": "Character presence and movement",
           "inspector.scene.details.continuity.eventsTitle": "Events",
           "common.none": "none", "common.unknown": "unknown"},
}
for lang, kv in ADD.items():
    p = WEB / "locales" / f"{lang}.json"
    data = json.loads(p.read_text(encoding="utf-8"))
    for key, val in kv.items():
        cur = data
        parts = key.split(".")
        for part in parts[:-1]:
            cur = cur.setdefault(part, {})
        cur[parts[-1]] = val
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    changed.append(f"locales/{lang}.json")

# 4) index.html key fixes
edit("novelforge_runtime/web/index.html", [
    ('<option value="en" data-i18n="app.workspaceControls.themeSelect.obsidian">English</option>',
     '<option value="en">English</option>', -1),
    ('<select id="mode"><option data-i18n="editor.generate.mode">Novel</option><option data-i18n="editor.generate.mode">Co-writer</option><option data-i18n="editor.generate.mode">Universal</option></select>',
     '<select id="mode"><option data-i18n="editor.generate.modes.novel">Novel</option><option data-i18n="editor.generate.modes.coWriter">Co-writer</option><option data-i18n="editor.generate.modes.universal">Universal</option></select>', 1),
    ('<select id="contextMode"><option data-i18n="editor.generate.mode">Universal</option><option data-i18n="editor.generate.mode">Novel</option><option data-i18n="editor.generate.mode">Co-writer</option></select>',
     '<select id="contextMode"><option data-i18n="editor.generate.modes.universal">Universal</option><option data-i18n="editor.generate.modes.novel">Novel</option><option data-i18n="editor.generate.modes.coWriter">Co-writer</option></select>', 1),
    ('id="testProvider" data-i18n="app.status.providerTestStatus.running"', 'id="testProvider" data-i18n="app.status.testModel"', 1),
    ('id="providerTestStatus" class="muted" data-i18n="app.status.providerTestStatus.failure"', 'id="providerTestStatus" class="muted" data-i18n="app.status.providerTestStatus.idle"', 1),
    ('<div class="empty" data-i18n="navigator.branches.empty">Select a branch</div>', '<div class="empty" data-i18n="navigator.documents.empty">Select a branch</div>', 1),
    ('data-i18n="checks.', 'data-i18n="inspector.checks.', -1),
    ('data-i18n="agents.roles.', 'data-i18n="inspector.agents.roles.', -1),
    ('data-i18n="agents.pipelines.', 'data-i18n="inspector.agents.roles.pipelines.', -1),
    ('data-i18n="agents.reports.', 'data-i18n="inspector.agents.reports.', -1),
    ('data-i18n="inspector.scene.details.continuity.presence"', 'data-i18n="inspector.scene.details.continuity.presenceTitle"', 1),
    ('data-i18n="inspector.scene.details.continuity.events"', 'data-i18n="inspector.scene.details.continuity.eventsTitle"', 1),
])

# 5) app.js
edit("novelforge_runtime/web/app.js", [
    ('function updateEditorWordCount(){const text=(editorInstance?editorInstance.getText():"").trim();const count=text?text.split(/\\s+/).filter(Boolean).length:0;$("editorWordCount").textContent=count.toLocaleString()+" "+(count===1?"word":"words")+" · current editor buffer (not accepted manuscript)"}',
     'function updateEditorWordCount(){const text=(editorInstance?editorInstance.getText():"").trim();const count=text?text.split(/\\s+/).filter(Boolean).length:0;$("editorWordCount").textContent=window.NF_I18N?window.NF_I18N.t("app.editorWordCount",{count}):count.toLocaleString()+" words · editor buffer"}', 1),
    ('async function setLang(lang){if(await i18n.setLang(lang)){i18n.refresh();saveUIPrefs()}}',
     'async function setLang(lang){if(await i18n.setLang(lang)){i18n.refresh();continuityDefinitions=buildContinuityDefinitions();if(uiState.details){renderContinuityForm((()=>{try{return JSON.parse(uiState.details.state?.metadata||"{}").continuity_review||{}}catch{return{}}})())}updateEditorWordCount();refreshWorkspaceStatus();health();if(uiState.branch){loadDrafts();loadCanonProposals();loadAgentReports();if(uiState.targetType==="chapter"||uiState.targetType==="scene"){loadTimeline();loadChapterBoard()}}saveUIPrefs()}}', 1),
    ('const continuityDefinitions={', 'function buildContinuityDefinitions(){return {', 1),
    ('esc(t.current_locations.join(", ")||i18n.t("common.empty"))', 'esc(t.current_locations.join(", ")||i18n.t("common.none"))', 1),
    ('esc(x.story_time_anchor||i18n.t("common.empty"))', 'esc(x.story_time_anchor||i18n.t("common.timeNotSet"))', -1),
    ('esc(x.locations_after_scene.join(", ")||i18n.t("common.empty"))', 'esc(x.locations_after_scene.join(", ")||i18n.t("common.none"))', 1),
    ('.filter(Boolean).join(" · ")||i18n.t("common.empty"))', '.filter(Boolean).join(" · ")||i18n.t("common.onlyEventLink"))', 1),
    ('esc((x.stale_reasons||[]).join(", ")||i18n.t("common.empty"))', 'esc((x.stale_reasons||[]).join(", ")||i18n.t("common.none"))', 1),
    ('findingCards(x.findings,i18n.t("common.empty"))', 'findingCards(x.findings,i18n.t("common.noDeclarationViolations"))', 1),
    ('esc(s.pov_uid||i18n.t("common.empty"))', 'esc(s.pov_uid||i18n.t("common.notSpecified"))', 1),
    ('esc(s.location_uid||i18n.t("common.empty"))', 'esc(s.location_uid||i18n.t("common.notSpecified"))', 1),
    ("esc(r.finding_count)+' finding(s)</b>'", 'esc(window.NF_I18N?.t("common.plural.finding",{count:r.finding_count})||(r.finding_count+" finding(s)"))+\'</b>\'', -1),
    ("esc(own.length)+' finding(s)</p>'", 'esc(window.NF_I18N?.t("common.plural.finding",{count:own.length})||(own.length+" finding(s)"))+\'</p>\'', 1),
    ('const editor=createEditor({api,$,esc,status,state:uiState,captureNavigationContext,isNavigationContextCurrent,updateEditorWordCount,diff:window.NovelForgeDiff,getEditorContent,setEditorContent});',
     'const editor=createEditor({api,$,esc,status,state:uiState,captureNavigationContext,isNavigationContextCurrent,updateEditorWordCount,diff:window.NovelForgeDiff,getEditorContent,setEditorContent,showEditor:()=>setWritingView("editor")});', 1),
    ('$("draftCount").textContent="0 versions";', '$("draftCount").textContent=window.NF_I18N?window.NF_I18N.t("inspector.candidates.count",{count:0}):"0 versions";', 1),
])
sub("novelforge_runtime/web/app.js", r"\n\};\nfunction continuityRowMarkup",
    "\n};}\nlet continuityDefinitions=buildContinuityDefinitions();\nfunction continuityRowMarkup")

# 6) editor.js
edit("novelforge_runtime/web/modules/editor.js", [
    ('$("draftCount").textContent = drafts.length + " versions";',
     '$("draftCount").textContent = window.NF_I18N ? window.NF_I18N.t("inspector.candidates.count", {count: drafts.length}) : drafts.length + " versions";', 1),
    ("'<option value=\"\">Select source Candidate…</option>'",
     "'<option value=\"\">'+(window.NF_I18N?.t(\"agents.roles.run.selectSource\")||\"Select source Candidate…\")+'</option>'", 1),
    ("'<option value=\"\">New generation (no revision source)</option>'",
     "'<option value=\"\">'+(window.NF_I18N?.t(\"editor.generate.newGeneration\")||\"New generation (no revision source)\")+'</option>'", -1),
    ("'<div class=\"topline\"><b>Version ' + esc(x.version_no) + '</b>",
     "'<div class=\"topline\"><b>' + (window.NF_I18N?.t(\"editor.draftCard.version\",{version:x.version_no})||(\"Version \"+x.version_no)) + '</b>", 1),
    (": ' · root Candidate') + '</p>'",
     ": ' · ' + (window.NF_I18N?.t(\"editor.draftCard.rootCandidate\")||\"root Candidate\")) + '</p>'", 1),
    ("'>Edit / inspect</button>'", "'\">'+(window.NF_I18N?.t(\"editor.draftCard.actions.select\")||\"Edit / inspect\")+\"</button>'\"", 1),
    ("'>Review</button>'", "'\">'+(window.NF_I18N?.t(\"editor.draftCard.actions.review\")||\"Review\")+\"</button>'\"", 1),
    ("'>Reject</button>'", "'\">'+(window.NF_I18N?.t(\"editor.draftCard.actions.reject\")||\"Reject\")+\"</button>'\"", 1),
    ("'>Accept</button>'", "'\">'+(window.NF_I18N?.t(\"editor.draftCard.actions.accept\")||\"Accept\")+\"</button>'\"", 1),
    ('    renderCandidateDiff(a, b);',
     '    if (a.draft_uid === b.draft_uid) { $("diffOutput").textContent = window.NF_I18N?.t("editor.selectTwoVersions") || "Select two versions"; return; }\n    renderCandidateDiff(a, b);', 1),
    ('      $("compareB").value = drafts[drafts.length - 1].draft_uid;\n    }',
     '      $("compareB").value = drafts[drafts.length - 1].draft_uid;\n    }\n    const canCompare = drafts.length > 1;\n    $("compare").disabled = !canCompare; $("compareA").disabled = !canCompare; $("compareB").disabled = !canCompare;', 1),
    ('        $("revision").value = uid;\n        await loadDrafts();',
     '        $("revision").value = uid;\n        if (deps.showEditor) deps.showEditor();\n        await loadDrafts();', 1),
])

# 7) regression test
TEST = '''"""UI i18n regression: key coverage, ICU pluralization, workflow compile paths."""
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
        cls.js = "\\n".join(p.read_text(encoding="utf-8") for p in [WEB / "app.js"] + sorted((WEB / "modules").glob("*.js")))
        cls.keys = set(re.findall(r'data-i18n(?:-title)?="([^"]+)"', cls.html)) | set(re.findall(r'\\bt\\(\\s*"([A-Za-z0-9_.]+)"', cls.js))

    def test_static_and_dynamic_keys_resolve_in_ru(self):
        missing = sorted(k for k in self.keys if leaf(self.ru, k) is None)
        self.assertEqual(missing, [], f"missing ru keys: {missing}")

    def test_en_coverage_report(self):
        missing = sorted(k for k in self.keys if leaf(self.en, k) is None)
        if missing:
            print(f"[i18n] WARNING: {len(missing)} keys missing in en.json (follow-up E9.1b): {missing[:10]}")

    def test_no_wrong_key_regressions(self):
        self.assertNotIn('data-i18n="editor.generate.mode"', self.html)
        self.assertNotIn('data-i18n="app.workspaceControls.themeSelect.obsidian">English', self.html)
        self.assertIn('id="testProvider" data-i18n="app.status.testModel"', self.html)
        self.assertIn('data-i18n="app.status.providerTestStatus.idle"', self.html)

    def test_workflow_compile_paths_exist(self):
        yml = (ROOT / ".github" / "workflows" / "adapter-tests.yml").read_text(encoding="utf-8")
        block = yml.split("Compile adapter and test modules", 1)[1].split("- name:", 1)[0]
        paths = re.findall(r'[\\w./-]+\\.(?:py|mjs|js)', block)
        missing = [p for p in paths if not (ROOT / p).exists()]
        self.assertEqual(missing, [], f"workflow compiles missing files: {missing}")

    @unittest.skipUnless(shutil.which("node"), "node not available")
    def test_pluralization_ru(self):
        harness = (
            'import { createI18n } from ' + json.dumps((WEB / "modules" / "i18n.js").as_uri()) + ';\\n'
            'import { readFileSync } from "node:fs";\\n'
            'globalThis.document = { documentElement: {} };\\n'
            'globalThis.localStorage = { setItem(){}, getItem(){ return null; } };\\n'
            'const base = ' + json.dumps(WEB.as_uri() + "/") + ';\\n'
            'globalThis.fetch = async (url) => ({ ok: true, json: async () => JSON.parse(readFileSync(new URL("." + url, base), "utf-8")) });\\n'
            'const i18n = createI18n({ $: () => null, state: {} });\\n'
            'await i18n.setLang("ru");\\n'
            'console.log(JSON.stringify([1,2,5,21].map(c => i18n.t("inspector.candidates.count", {count:c})).concat([i18n.t("app.editorWordCount", {count:3})])));\\n'
        )
        with tempfile.TemporaryDirectory() as td:
            hp = Path(td) / "h.mjs"; hp.write_text(harness, encoding="utf-8")
            out = subprocess.run([shutil.which("node"), str(hp)], capture_output=True, text=True, check=True)
        got = json.loads(out.stdout.strip().splitlines()[-1])
        self.assertEqual(got, ["1 версия", "2 версии", "5 версий", "21 версия",
                               "3 слова · буфер редактора (не принятая рукопись)"])

if __name__ == "__main__":
    unittest.main()
'''
tp = ROOT / "tests" / "test_ui_i18n.py"
tp.write_text(TEST, encoding="utf-8"); changed.append("tests/test_ui_i18n.py")

print("APPLIED:", *changed, sep="\n  ")
print("Next: python tests/test_ui_i18n.py  →  git add -A && git commit && git push")
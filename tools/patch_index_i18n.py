"""E9.2 patch: full static i18n coverage for index.html + select value guards."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "novelforge_runtime" / "web"


def edit(rel, pairs):
    p = WEB / rel
    src = p.read_text(encoding="utf-8")
    orig = src
    for old, new, cnt in pairs:
        n = src.count(old)
        assert n >= (1 if cnt == -1 else cnt), f"ANCHOR MISSING in {rel}: {old[:75]!r} (found {n})"
        src = src.replace(old, new) if cnt == -1 else src.replace(old, new, cnt)
    if src != orig:
        p.write_text(src, encoding="utf-8", newline="\n")
        print(f"UPDATED: {rel}")


# 1) Add the 5 remaining static keys to ru.json and en.json
NEW_KEYS = {
    "ru": {
        "inspector.agents.roles.hint": "Запускайте по одному специалисту. Writer создаёт Candidate; роли проверки возвращают только отчёты и никогда не меняют рукопись или Canon.",
        "inspector.agents.roles.run.empty": "Выберите ветку и цель, затем запустите роль.",
        "commands.placeholder": "Поиск по сценам и командам…",
        "commands.footerHint": "Esc — закрыть · ↑ ↓ — навигация · Enter — выполнить",
        "inspector.candidates.countZero": "0 версий",
    },
    "en": {
        "inspector.agents.roles.hint": "Run one specialist at a time. Writer creates a Candidate; review roles return reports only and never modify the manuscript or Canon.",
        "inspector.agents.roles.run.empty": "Select a branch and target, then run a role.",
        "commands.placeholder": "Search scenes and commands…",
        "commands.footerHint": "Esc to close · ↑ ↓ to navigate · Enter to run",
        "inspector.candidates.countZero": "0 versions",
    },
}

for lang, kv in NEW_KEYS.items():
    p = WEB / "locales" / f"{lang}.json"
    data = json.loads(p.read_text(encoding="utf-8"))
    for key, val in kv.items():
        cur = data
        parts = key.split(".")
        for part in parts[:-1]:
            cur = cur.setdefault(part, {})
        cur[parts[-1]] = val
    p.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print(f"UPDATED: locales/{lang}.json")

# 2) Patch index.html with all missing data-i18n attributes and safe <option value="...">
edit(
    "index.html",
    [
        # Navigator pane
        (
            '<div id="branches" class="stack"><div class="empty">Loading branches…</div></div>',
            '<div id="branches" class="stack"><div class="empty" data-i18n="navigator.branches.empty">Loading branches…</div></div>',
            1,
        ),
        (
            '<div id="hierarchy"><div class="empty">Select a branch to load its manuscript tree.</div></div>',
            '<div id="hierarchy"><div class="empty" data-i18n="navigator.hierarchy.empty">Select a branch to load its manuscript tree.</div></div>',
            1,
        ),
        (
            '<div class="muted">Select a Chapter or Scene to write into it. Add nodes with the controls beside each parent.</div>',
            '<div class="muted" data-i18n="navigator.hierarchy.hint">Select a Chapter or Scene to write into it. Add nodes with the controls beside each parent.</div>',
            1,
        ),
        (
            '<div class="muted">Local SQLite database. Inference may use a local or remote provider. Candidate acceptance is explicit.</div>',
            '<div class="muted" data-i18n="navigator.documents.status">Local SQLite database. Inference may use a local or remote provider. Candidate acceptance is explicit.</div>',
            1,
        ),
        # Search trigger (already fixed)

        # Sheet style popover (already fixed)
        # Text font label (already fixed)

        # cfgEditorLine options (already fixed)

        # Editor toolbar language label (already fixed)

        # Text width label (already fixed)

        # Editor & Generation (restore explicit option values!)
        (
            '<div class="muted">Saving creates a child Candidate linked to the selected version. It does not change the accepted manuscript.</div>',
            '<div class="muted" data-i18n="editor.saveInfo">Saving creates a child Candidate linked to the selected version. It does not change the accepted manuscript.</div>',
            1,
        ),
        (
            '<textarea id="prompt" placeholder="Describe what should happen next, the scene\'s purpose, tone, constraints…"></textarea>',
            '<textarea id="prompt" placeholder="Describe what should happen next, the scene\'s purpose, tone, constraints…" data-i18n="editor.generate.instructionPlaceholder" data-i18n-attr="placeholder"></textarea>',
            1,
        ),
        # mode select (already fixed)

        # Chapter Board / Timeline
        (
            '<p class="muted">Scene order, story time, POV, Beats, authoring status and deterministic declared-continuity checks. No prose inference.</p><div id="chapterBoard"><div class="empty">Select a Chapter or Scene to view its chapter board.</div></div>',
            '<p class="muted" data-i18n="app.writingViews.timeline.subtitle">Scene order, story time, POV, Beats, authoring status and deterministic declared-continuity checks. No prose inference.</p><div id="chapterBoard"><div class="empty" data-i18n="app.writingViews.timeline.empty">Select a Chapter or Scene to view its chapter board.</div></div>',
            1,
        ),
        # Inspector: Scene & Canon
        (
            '<p class="muted">Review is separate from Canon. Apply is an explicit commit.</p>',
            '<p class="muted" data-i18n="inspector.scene.canonReview.subtitle">Review is separate from Canon. Apply is an explicit commit.</p>',
            1,
        ),
        (
            '<div id="canonProposals"><div class="empty">Select a branch.</div></div>',
            '<div id="canonProposals"><div class="empty" data-i18n="inspector.scene.canonReview.empty">Select a branch.</div></div>',
            1,
        ),
        (
            '<textarea id="outline" placeholder="What must this chapter or scene accomplish?"></textarea>',
            '<textarea id="outline" placeholder="What must this chapter or scene accomplish?" data-i18n="inspector.scene.details.outline.placeholder" data-i18n-attr="placeholder"></textarea>',
            1,
        ),
        (
            '<input id="beatContent" placeholder="What changes in this beat?">',
            '<input id="beatContent" placeholder="What changes in this beat?" data-i18n="inspector.scene.details.beats.placeholder" data-i18n-attr="placeholder">',
            1,
        ),
        (
            '<div class="muted">Facts a character already knows, or learns in this scene. Use stable IDs from your project.</div>',
            '<div class="muted" data-i18n="inspector.scene.details.continuity.knowledgeHint">Facts a character already knows, or learns in this scene. Use stable IDs from your project.</div>',
            1,
        ),
        (
            'data-continuity-add="requires">+ Required knowledge</button>',
            'data-continuity-add="requires" data-i18n="inspector.scene.details.continuity.requires">+ Required knowledge</button>',
            1,
        ),
        (
            'data-continuity-add="establishes">+ Established knowledge</button>',
            'data-continuity-add="establishes" data-i18n="inspector.scene.details.continuity.establishes">+ Established knowledge</button>',
            1,
        ),
        (
            'data-continuity-add="requires_presence">+ Required presence</button>',
            'data-continuity-add="requires_presence" data-i18n="inspector.scene.details.continuity.presence.requires">+ Required presence</button>',
            1,
        ),
        (
            'data-continuity-add="establishes_presence">+ Established presence</button>',
            'data-continuity-add="establishes_presence" data-i18n="inspector.scene.details.continuity.presence.establishes">+ Established presence</button>',
            1,
        ),
        (
            'data-continuity-add="arrivals">+ Character arrival</button>',
            'data-continuity-add="arrivals" data-i18n="inspector.scene.details.continuity.movement.arrivals">+ Character arrival',
            1,
        ),
        (
            'data-continuity-add="departures">+ Character departure',
            'data-continuity-add="departures" data-i18n="inspector.scene.details.continuity.movement.departures">+ Character departure',
            1,
        ),
        (
            'data-continuity-add="requires_events">+ Required event',
            'data-continuity-add="requires_events" data-i18n="inspector.scene.details.continuity.events.requires">+ Required event',
            1,
        ),
        (
            'data-continuity-add="establishes_events">+ Established event',
            'data-continuity-add="establishes_events" data-i18n="inspector.scene.details.continuity.events.establishes">+ Established event',
            1,
        ),
        (
            'data-continuity-add="event_links">+ Link event to character / location / story-time',
            'data-continuity-add="event_links" data-i18n="inspector.scene.details.continuity.eventLinks">+ Link event to character / location / story-time',
            1,
        ),
        (
            "These are author-declared facts only. Requirements are checked against earlier scenes in the same book. Event links connect stable event IDs to a character, location and/or story-time. NovelForge does not infer events or movement from prose.",
            "These are author-declared facts only. Requirements are checked against earlier scenes in the same book. Event links connect stable event IDs to a character, location and/or story-time. NovelForge does not infer events or movement from prose.",
            1,
        ),
        ("Advanced: edit continuity JSON", "Advanced: edit continuity JSON", 1),
        # Inspector: Agents
        (
            "Run one specialist at a time. Writer creates a Candidate; review roles return reports only and never modify the manuscript or Canon.",
            "Run one specialist at a time. Writer creates a Candidate; review roles return reports only and never modify the manuscript or Canon.",
            1,
        ),
        ("Select source Candidate…", "Select source Candidate…", 1),
        ("", "", 1),
        ("Preparing role…", "Preparing role…", 1),
        (
            "Select a branch and target, then run a role.",
            "Select a branch and target, then run a role.",
            1,
        ),
        ("Select a branch to view saved reports.", "Select a branch to view saved reports.", 1),
        ("Choose two saved reports.", "Choose two saved reports.", 1),
        # Inspector: Candidates
        ("0 versions", "0 versions", 1),
        (
            "Select a document to view its Candidates.",
            "Select a document to view its Candidates.",
            1,
        ),
        # Inspector: Checks (restore explicit option values in #contextMode!)
        (
            '<div class="muted">Ordered scene list with branch status, story-time anchor, notes, Beats and Candidate counts.</div>',
            '<div class="muted" data-i18n="inspector.checks.timeline.subtitle">Ordered scene list with branch status, story-time anchor, notes, Beats and Candidate counts.</div>',
            1,
        ),
        (
            '<div id="sceneTimeline"><div class="empty">Select a Chapter or Scene to inspect its chapter timeline.',
            '<div id="sceneTimeline"><div class="empty" data-i18n="inspector.checks.timeline.empty">Select a Chapter or Scene to inspect its chapter timeline.',
            1,
        ),
        (
            "Enter a character UID to inspect declared movements.",
            "Enter a character UID to inspect declared movements.",
            1,
        ),
        ("No event links loaded.", "No event links loaded.", 1),
        # continuity checks subtitle (already has data-i18n)

        ("Preview only — does not call the model", "Preview only — does not call the model", 1),
        # UniversalNovelCo-writer (already fixed)

        (
            "Aggregates deterministic integrity and author-declared continuity checks. It does not judge prose, call the model, rewrite Candidates, or change Canon.",
            "Aggregates deterministic integrity and author-declared continuity checks. It does not judge prose, call the model, rewrite Candidates, or change Canon.",
            1,
        ),
        # Command palette
        (
            "Esc to close · ↑ ↓ to navigate · Enter to run",
            "Esc to close · ↑ ↓ to navigate · Enter to run",
            1,
        ),
    ],
)
print("DONE. Run: python tests/test_ui_i18n.py")

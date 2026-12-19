# -*- coding: utf-8 -*-
"""Built-in help (modules/help.js) locale additions: help.* keys.

Writes the same key set into all 8 UI dictionaries. EN and RU are
authored; de/fr/ja/ko/uk/zh carry EN stubs by the established pattern
(parity is enforced by tests/test_ui_i18n.py). The `help` node is
inserted right after `shortcuts` so the dictionaries stay ordered.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCALES = ROOT / "novelforge_runtime" / "web" / "locales"

EN_HELP = {
    "button": "Help",
    "title": "Help",
    "close": "Close help",
    "intro": (
        "NovelForge is a candidate-first writing desk: the model drafts, "
        "you accept. Nothing reaches the accepted manuscript or Canon "
        "without your explicit action."
    ),
    "openShortcuts": "Open the hotkeys reference",
    "sections": {
        "overview": {
            "title": "Overview — how work flows",
            "body": (
                "1. Pick or create a story branch in the Navigator (left).\n"
                "2. Open a Book, Chapter and Scene — or a Freeform document — and write in the editor (centre).\n"
                "3. Run Generate (Inspector) to create a new Candidate; generation never edits the accepted text.\n"
                "4. Review the Candidate in the Candidates list (right), then Accept or Reject it. Accepting archives the previous version; history is append-only.\n"
                "5. Canon changes only through Proposals: a finding or extraction creates a pending Proposal; Approve, then explicitly Apply it. Canon is never applied automatically.\n"
                "The prose language of generated text follows `output_lang` (project metadata or the Generate override); system instructions stay in English."
            ),
        },
        "manuscript": {
            "title": "Manuscript — Navigator & branches",
            "body": (
                "The Navigator (left pane) has two tabs: Manuscript (branches and the Book → Arc → Chapter → Scene hierarchy) and Lore (Canon references).\n"
                "Drag chapters and scenes to reorder or move them between parents; every move asks for confirmation plus an audit reason and is refused on a version conflict (your unsaved buffer is kept). Keyboard alternative: select a node, then use the ↑/↓ buttons or the Move-node dialog.\n"
                "Branches isolate story variants: forking copies accepted text; cherry-pick transfers an accepted draft, a whole scene, or a ledger record between branches of the same story, atomically.\n"
                "Freeform documents are a separate contour — scene/chapter controls never touch them."
            ),
        },
        "editor": {
            "title": "Editor — sheet, focus and rewrite",
            "body": (
                "The sheet style popover (Aa) holds presets (Manuscript, Book page, Web novel) plus fonts, size, line height, width, first-line indent and paragraph spacing; values persist per browser profile.\n"
                "Typing is autosaved as a quiet local draft buffer: if you switch scenes mid-edit, the buffer restores on return; if the accepted version changed meanwhile, you are asked instead of silently overwriting.\n"
                "Paragraph Focus dims paragraphs away from the caret. Inline Rewrite (Checks) sends the selection — or the caret paragraph — to the model with a proofread/polish/coauthor/expand dial and saves the result as a new child Candidate; the buffer is never touched.\n"
                "Split/Merge Scene divides the accepted text at the caret into two accepted Candidates, or joins a scene with the previous one (hidden only in this branch)."
            ),
        },
        "views": {
            "title": "Views — Corkboard, Plot Grid, graphs",
            "body": (
                "Corkboard shows the scenes of the current chapter (or book/project scope) as cards with synopsis, hook, status and story time; drag cards or use ↑/↓ to reorder — the same confirmed move as in the Navigator.\n"
                "Plot Grid maps chapters against POV characters with Event Linking badges, a book-shape sparkline of accepted words, and deterministic hanging-thread and unpaid-foreshadowing lists.\n"
                "Branch Graph draws the branch tree (parent → child); click a node to switch branches. Knowledge Graph (Checks) shows who knows whose secrets from the ledger, honouring the three-axis ACL.\n"
                "Diff views compare Candidate versions (Unified/Side-by-side) and accepted texts across branches; picking a paragraph and applying creates exactly one new child Candidate."
            ),
        },
    },
}

EN_HELP["sections"].update({
    "checks": {
        "title": "Checks — audits, receipts, Find & Replace",
        "body": (
            "Audits (Integrity, Continuity, Editorial) report findings as cards. Each finding card gets a «Show in editor & state» receipt: it jumps to the scene, highlights the guilty paragraph and opens a point-in-time entity-state slice (same ACL as the audit itself).\n"
            "Find & Replace first previews matches in ACCEPTED text (scenes with unaccepted Candidates are flagged), then creates one new child Candidate per scene — accepted text is never edited in place. Local mode replaces only the editor buffer; save it explicitly as a new Candidate to keep the change.\n"
            "Repeated-phrase and entity-name highlights paint over the sheet without modifying text. Save-as-Candidate is the only way buffer edits reach the manuscript."
        ),
    },
    "lore": {
        "title": "Lore — Canon, mentions, quick-look",
        "body": (
            "The Lore tab lists Canon entities (characters, locations, facts, events). Clicking a mention in the editor — or hovering it for a moment — opens a quick-look card; the pin button keeps a reference card visible beside the sheet.\n"
            "Canon Review works in the Proposal → Approve → Apply loop. Post-Accept extraction and the audit alias chip only create pending Proposals; nothing applies itself.\n"
            "Secrets follow the three-axis ACL (can_inject / can_act_on / can_narrate): a POV character you did not grant knowledge sees nothing. Pinned facts are never dropped from context after ACL filtering."
        ),
    },
    "generation": {
        "title": "Generation — modes, roles, routing",
        "body": (
            "Generate modes: Novel (Book/Chapter/Scene hierarchy), Co-writer, Freeform and RP (L1–L5 context, isolated from the hierarchy). The effective POV / output language / profile is always shown under the form.\n"
            "Agent Roles (Planner, Continuity Editor, Line Editor, Reader, Writer) run as reports you can save explicitly; Writer creates Candidates like Generate. Optional role_routing sends each role to its own provider profile (API keys only via env); plain generation always uses the active provider.\n"
            "Auto-repair retries invalid output blocks (off by default beyond the configured count) without regenerating prose. Cancel stops a run cleanly between provider calls."
        ),
    },
    "project": {
        "title": "Project — export, import, backup",
        "body": (
            "Project ▾ (header) opens Compile / Export (md/txt/html/EPUB with provenance summary), Import manuscript (.md/.txt parsed server-side; each part becomes a Freeform Candidate with [Import] provenance, nothing touches the hierarchy) and Download backup (.db).\n"
            "Exports and previews are read-only (state version unchanged). To restore a backup: close NovelForge, then run the CLI restore — restore never runs under the live server.\n"
            "User presets live under data/presets/; the baseline NovelForge_v2.2.4.json and the catalog are never mutated."
        ),
    },
    "shortcuts": {
        "title": "Keyboard shortcuts",
        "body": (
            "The full hotkey table lives in the ⌘ reference (header, next to this help). Highlights: Ctrl+K palette (commands and full-text search), Ctrl+S save, Alt+↑/↓ step between scenes of the chapter, Escape closes popovers and returns focus.\n"
            "Shortcuts never intercept typing inside the editor sheet or during IME composition."
        ),
    },
    "remaining": {
        "title": "What is not there yet",
        "body": (
            "Planned but not implemented (see Plan.md): the Radix OKLCH visual pilot, Lucide icons and web-font pilots; AutumnNote slash commands and CSS Anchor tooltips; the reasoning <think> parser, Prompt Inspector/X-Ray, input history, KV-cache ordered context and sliding pyramid, tracker name resolution for multilingual prose, planner escape vectors, Continue-on-truncation and the Author Voice Sample block; the two-pane Ctrl+K Quick Switcher, scene blueprints with pace tracking, furigana/pinyin round-trip, Split-Screen Editor, scene HUD, Swipe Picker and regex post-processing rules; and the prompt-preset system (§6.2: immutable baseline, output_language pick_one contour, template catalog and Genre Mixer, NovelForge ↔ SillyTavern converter, presets UI and tests).\n"
            "Markdown reports render ```mermaid blocks as plain text: upstream Mermaid ships chunked bundles only, so the fail-closed fallback stays until an official standalone bundle exists."
        ),
    },
})


RU_HELP = {
    "button": "Справка",
    "title": "Справка",
    "close": "Закрыть справку",
    "intro": (
        "NovelForge — письменный стол «сначала Candidate»: модель "
        "предлагает черновик, вы принимаете. Ничто не попадает в "
        "принятую рукопись или Канон без вашего явного действия."
    ),
    "openShortcuts": "Открыть справку горячих клавиш",
    "sections": {
        "overview": {
            "title": "Обзор — как идёт работа",
            "body": (
                "1. Выберите или создайте ветку стори в Навигаторе (слева).\n"
                "2. Откройте Книгу, Главу и Сцену — или документ Freeform — и пишите в редакторе (центр).\n"
                "3. Нажмите «Сгенерировать» (Инспектор), чтобы создать новый Candidate; генерация никогда не правит принятый текст.\n"
                "4. Проверьте Candidate в списке кандидатов (справа) и примите или отклоните его. Принятие архивирует предыдущую версию; история только дополняется.\n"
                "5. Канон меняется только через Предложения: находка или извлечение создаёт pending Proposal; подтвердите (Approve), затем явно примените (Apply). Канон никогда не применяется автоматически.\n"
                "Язык прозы генерации задаёт `output_lang` (метаданные проекта или выбор в форме Generate); системные инструкции остаются на английском."
            ),
        },
        "manuscript": {
            "title": "Рукопись — Навигатор и ветки",
            "body": (
                "В Навигаторе (левая панель) две вкладки: Manuscript (ветки и иерархия Книга → Арка → Глава → Сцена) и Lore (ссылки на Канон).\n"
                "Перетаскивайте главы и сцены, чтобы менять порядок или переносить между родителями; каждый перенос запрашивает подтверждение и причину аудита и отказывается при конфликте версии (несохранённый буфер сохраняется). Клавиатурная альтернатива: выберите узел и используйте кнопки ↑/↓ или диалог перемещения.\n"
                "Ветки изолируют варианты стори: форк копирует принятый текст; cherry-pick атомарно переносит принятый черновик, сцену целиком или запись ledger между ветками одного стори.\n"
                "Документы Freeform — отдельный контур: сценовые/главовые контролы их не трогают."
            ),
        },
        "editor": {
            "title": "Редактор — лист, фокус, переписывание",
            "body": (
                "Поповер стиля листа (Aa): пресеты (Manuscript, Book page, Web novel), шрифт, размер, интерлиньяж, ширина, красная строка и отступы абзацев; значения сохраняются в профиле браузера.\n"
                "Печать тихо автосохраняется в локальный черновой буфер: если вы переключите сцену посреди правки, буфер восстановится при возврате; если принятая версия изменилась, вас спросят, а не перезапишут молча.\n"
                "Paragraph Focus затемняет абзацы вне каретки. Inline Rewrite (Checks) отправляет выделение — или абзац под кареткой — модели с dial proofread/polish/coauthor/expand и сохраняет результат новым дочерним Candidate; буфер не трогается.\n"
                "Split/Merge Scene делит принятый текст по каретке на два принятых Candidate или соединяет сцену с предыдущей (скрывается только в этой ветке)."
            ),
        },
        "views": {
            "title": "Виды — Corkboard, Plot Grid, графы",
            "body": (
                "Corkboard показывает сцены текущей главы (или всей книги/проекта) карточками с синопсисом, хуком, статусом и story-time; перетаскивайте карточки или используйте ↑/↓ — тот же подтверждённый перенос, что и в Навигаторе.\n"
                "Plot Grid раскладывает главы по POV-персонажам с бейджами Event Linking, спарклайн «форма книги» по принятым словам и детерминированные списки висящих нитей и неоплаченных форшадовиангов.\n"
                "Branch Graph рисует дерево ветвлений (родитель → ребёнок); клик по узлу переключает ветку. Knowledge Graph (Checks) показывает, кто знает чьи секреты из ledger с учётом трёхосевого ACL.\n"
                "Diff-виды сравнивают версии Candidate (Unified/Side-by-side) и принятые тексты между ветками; выбор абзаца и применение создают ровно один новый дочерний Candidate."
            ),
        },
    },
}


RU_HELP["sections"].update({
    "checks": {
        "title": "Checks — аудиты, квитанции, поиск и замена",
        "body": (
            "Аудиты (Integrity, Continuity, Editorial) выводят находки карточками. На каждой карточке — квитанция «Показать в редакторе и состоянии»: переход в сцену, подсветка виновного абзаца и срез состояния сущности на момент события (тот же ACL, что у аудита).\n"
            "Find & Replace сначала показывает предпросмотр совпадений в ПРИНЯТОМ тексте (сцены с непринятыми Candidate помечаются), затем создаёт по одному новому дочернему Candidate на сцену — принятый текст никогда не правится на месте. Локальный режим заменяет только буфер редактора; явно сохраните его как новый Candidate.\n"
            "Подсветки повторов фраз и имён сущностей красят лист без изменения текста. Единственный путь правок буфера в рукопись — «Save as new Candidate»."
        ),
    },
    "lore": {
        "title": "Lore — Канон, упоминания, quick-look",
        "body": (
            "Вкладка Lore перечисляет сущности Канона (персонажи, локации, факты, события). Клик по упоминанию в редакторе — или короткое наведение — открывает карточку быстрого просмотра; кнопка закрепления держит референс рядом с листом.\n"
            "Canon Review работает в цикле Proposal → Approve → Apply. Post-Accept извлечение и чип аудит-алиаса создают только pending Proposal; ничего не применяется само.\n"
            "Секреты подчиняются трёхосевому ACL (can_inject / can_act_on / can_narrate): POV-персонаж без выданного знания ничего не видит. Pinned facts никогда не выпадают из контекста после ACL-фильтрации."
        ),
    },
    "generation": {
        "title": "Генерация — режимы, роли, маршрутизация",
        "body": (
            "Режимы Generate: Novel (иерархия Книга/Глава/Сцена), Co-writer, Freeform и RP (контекст L1–L5, изолирован от иерархии). Эффективные POV / язык прозы / профиль всегда видны под формой.\n"
            "Agent Roles (Planner, Continuity Editor, Line Editor, Reader, Writer) работают как отчёты, которые можно явно сохранять; Writer создаёт Candidates как Generate. Опциональный role_routing направляет каждую роль в свой профиль провайдера (ключи только через env); обычная генерация всегда использует активного провайдера.\n"
            "Auto-repair повторяет невалидные блоки вывода без перегенерации прозы. Cancel чисто останавливает прогон между вызовами провайдера."
        ),
    },
    "project": {
        "title": "Проект — экспорт, импорт, бэкап",
        "body": (
            "Project ▾ (шапка) открывает Compile / Export (md/txt/html/EPUB со сводкой provenance), Import manuscript (.md/.txt парсится сервером; каждая часть становится Freeform Candidate с provenance [Import], иерархия не трогается) и Download backup (.db).\n"
            "Экспорт и предпросмотр read-only (версия состояния не меняется). Восстановление бэкапа: закройте NovelForge и выполните CLI restore — под живым сервером restore не запускается.\n"
            "Пользовательские пресеты лежат в data/presets/; эталон NovelForge_v2.2.4.json и каталог никогда не изменяются."
        ),
    },
    "shortcuts": {
        "title": "Горячие клавиши",
        "body": (
            "Полная таблица хоткеев — в справке ⌘ (шапка, рядом с этой справкой). Главное: палитра Ctrl+K (команды и полнотекстовый поиск), Ctrl+S — сохранить, Alt+↑/↓ — шаг по сценам главы, Escape закрывает поповеры и возвращает фокус.\n"
            "Горячие клавиши никогда не перехватывают ввод внутри листа редактора и во время IME-композиции."
        ),
    },
    "remaining": {
        "title": "Чего ещё нет",
        "body": (
            "Запланировано, но не реализовано (см. Plan.md): пилот Radix OKLCH, иконки Lucide и веб-шрифты; slash-команды AutumnNote и тултипы на CSS Anchor; парсер reasoning <think>, Prompt Inspector/X-Ray, история инструкций, KV-cache порядок контекста и скользящая пирамида, резолвинг имён трекера для многоязычной прозы, векторы выхода из тупика Planner, Continue при обрезке и блок Author Voice Sample; двухпанельный Quick Switcher в Ctrl+K, чертежи сцен с трекингом темпа, roundtrip фуриганы/пиньиня, Split-Screen Editor, HUD сцены, Swipe Picker и regex-правила постобработки; система пресетов промптов (§6.2: неприкосновенный эталон, контур output_language pick_one, каталог шаблонов и Genre Mixer, конвертер NovelForge ↔ SillyTavern, UI пресетов и тесты).\n"
            "В markdown-отчётах блоки ```mermaid остаются обычным текстом: upstream Mermaid раздаётся только чанками, поэтому fail-closed fallback сохраняется до официального standalone-бандла."
        ),
    },
})


def insert_after_shortcuts(data, help_node):
    out = {}
    for key, value in data.items():
        out[key] = value
        if key == "shortcuts":
            out["help"] = help_node
    if "help" not in out:
        out["help"] = help_node
    return out


def main():
    for path in sorted(LOCALES.glob("*.json")):
        if path.name == "regions.json":
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        node = RU_HELP if path.stem == "ru" else EN_HELP
        data = insert_after_shortcuts(data, node)
        path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print("updated", path.name)


if __name__ == "__main__":
    main()

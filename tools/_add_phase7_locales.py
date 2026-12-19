# -*- coding: utf-8 -*-
"""Phase 7 remaining-items locale additions (all 8 UI dictionaries)."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCALES = ROOT / "novelforge_runtime" / "web" / "locales"

EN = {
    "commands": {
        "previewTitle": "Preview", "previewEmpty": "No preview",
        "previewScene": "Scene preview", "previewNote": "Note preview",
        "previewSnippet": "Search result preview",
        "previewEntity": "Lore entity preview",
        "previewCommand": "Command preview",
        "previewOpenHint": "Enter opens this result; the editor buffer is untouched.",
        "previewEntityMissing": "This Canon hit has no Lore card loaded.",
    },
    "sceneBlueprint": {
        "title": "Scene blueprint",
        "subtitle": "Beats · pace · critique checklists",
        "hint": "Template beats are added to the existing Scene Beats on explicit gaps only; pace is a deterministic suggestion, never a rewrite.",
        "apply": "Add template beat", "pace": "Pace",
        "paceBuild": "Build", "paceClimax": "Climax",
        "paceWindDown": "Wind down", "paceEmpty": "Not set",
        "checklistReader": "Reader critique checklist",
        "checklistLineEditor": "Line Editor critique checklist",
        "checklistRun": "Run read-only checklist",
        "checklistHint": "Checklists run existing report roles only; results are reports, never Candidates, and never rewrite prose.",
        "types": {
            "goalSetup": "Goal setup", "risingTension": "Rising tension",
            "turn": "Turn", "climax": "Climax", "aftermath": "Aftermath",
        },
    },
    "sceneHud": {
        "toggle": "Scene HUD", "who": "In frame", "location": "Location",
        "time": "Story time", "status": "State",
        "inventory": "Inventory / notes", "notSet": "Not set",
        "unsupported": "Scene HUD is available for Scene targets only.",
    },
    "editor": {
        "swipe": {
            "label": "Candidate", "prev": "Previous Candidate",
            "next": "Next Candidate", "count": "v{current} / {total}",
            "empty": "No Candidates", "loading": "Loading Candidate…",
        },
        "splitScreen": {
            "toggle": "Split editor", "title": "Split preview",
            "select": "Other scene or entity for the read-only pane",
            "close": "Close split preview",
            "readOnly": "Read-only preview — the editable buffer stays in the main editor.",
            "empty": "Nothing to preview yet.",
        },
        "regexPost": {
            "title": "Generation regex rules",
            "hint": "Own rules only (localStorage), applied linearly before a generated Candidate is saved. Invalid patterns are disabled with a visible error; the provider's raw response is preserved in provenance.",
            "pattern": "Pattern", "replacement": "Replacement",
            "flags": "Flags", "add": "Add rule", "remove": "Remove rule",
            "enabled": "Enabled", "errorsTitle": "Invalid regex rule (disabled)",
            "applied": "Regex post-processing applied",
            "noRules": "No generation regex rules configured.",
        },
    },
}
RU = {
    "commands": {
        "previewTitle": "Предпросмотр", "previewEmpty": "Нет предпросмотра",
        "previewScene": "Предпросмотр сцены", "previewNote": "Предпросмотр заметки",
        "previewSnippet": "Предпросмотр результата поиска",
        "previewEntity": "Предпросмотр сущности Lore",
        "previewCommand": "Предпросмотр команды",
        "previewOpenHint": "Enter открывает этот результат; буфер редактора не затрагивается.",
        "previewEntityMissing": "У этого Canon-хита нет загруженной карточки Lore.",
    },
    "sceneBlueprint": {
        "title": "Чертёж сцены",
        "subtitle": "Биты · темп · критические чек-листы",
        "hint": "Шаблонные биты добавляются в существующие биты сцены только по явному нажатию на отсутствующих; темп — детерминированная подсказка, никогда не переписывание.",
        "apply": "Добавить шаблонный бит", "pace": "Темп",
        "paceBuild": "Разгон", "paceClimax": "Кульминация",
        "paceWindDown": "Спад", "paceEmpty": "Не задан",
        "checklistReader": "Чек-лист критики Reader",
        "checklistLineEditor": "Чек-лист критики Line Editor",
        "checklistRun": "Запустить read-only чек-лист",
        "checklistHint": "Чек-листы запускают только существующие report-роли; результат — отчёт, никогда не Candidate и не переписывает прозу.",
        "types": {
            "goalSetup": "Постановка цели", "risingTension": "Нарастание напряжения",
            "turn": "Поворот", "climax": "Кульминация", "aftermath": "Последствия",
        },
    },
    "sceneHud": {
        "toggle": "HUD сцены", "who": "Кто в кадре", "location": "Локация",
        "time": "Story time", "status": "Состояние",
        "inventory": "Инвентарь / заметки", "notSet": "Не задано",
        "unsupported": "HUD сцены доступен только для целей Scene.",
    },
    "editor": {
        "swipe": {
            "label": "Candidate", "prev": "Предыдущий Candidate",
            "next": "Следующий Candidate", "count": "v{current} / {total}",
            "empty": "Нет Candidates", "loading": "Загрузка Candidate…",
        },
        "splitScreen": {
            "toggle": "Split-редактор", "title": "Разделённое превью",
            "select": "Другая сцена или сущность для read-only панели",
            "close": "Закрыть разделённое превью",
            "readOnly": "Read-only предпросмотр — редактируемый буфер остаётся в основном редакторе.",
            "empty": "Пока нечего предпросмотреть.",
        },
        "regexPost": {
            "title": "Regex-правила генерации",
            "hint": "Только свои правила (localStorage), линейный проход до сохранения сгенерированного Candidate. Невалидные паттерны отключаются с видимой ошибкой; сырой ответ провайдера сохраняется в provenance.",
            "pattern": "Паттерн", "replacement": "Замена",
            "flags": "Флаги", "add": "Добавить правило", "remove": "Удалить правило",
            "enabled": "Включено", "errorsTitle": "Невалидное regex-правило (отключено)",
            "applied": "Regex-постобработка применена",
            "noRules": "Regex-правила генерации не настроены.",
        },
    },
}
UK = {
    "commands": {
        "previewTitle": "Попередній перегляд", "previewEmpty": "Немає перегляду",
        "previewScene": "Перегляд сцени", "previewNote": "Перегляд нотатки",
        "previewSnippet": "Перегляд результату пошуку",
        "previewEntity": "Перегляд сутності Lore",
        "previewCommand": "Перегляд команди",
        "previewOpenHint": "Enter відкриває цей результат; буфер редактора не змінюється.",
        "previewEntityMissing": "Цей Canon-хіт не має завантаженої картки Lore.",
    },
    "sceneBlueprint": {
        "title": "Креслення сцени",
        "subtitle": "Біти · темп · критичні чек-листи",
        "hint": "Шаблонні біти додаються в наявні біти сцени лише за явним натисканням на відсутніх; темп — детермінована підказка, ніколи не переписування.",
        "apply": "Додати шаблонний біт", "pace": "Темп",
        "paceBuild": "Розгін", "paceClimax": "Кульмінація",
        "paceWindDown": "Спад", "paceEmpty": "Не задано",
        "checklistReader": "Чек-лист критики Reader",
        "checklistLineEditor": "Чек-лист критики Line Editor",
        "checklistRun": "Запустити read-only чек-лист",
        "checklistHint": "Чек-листи запускають лише наявні report-ролі; результат — звіт, ніколи не Candidate і не переписує прозу.",
        "types": {
            "goalSetup": "Постановка мети", "risingTension": "Наростання напруги",
            "turn": "Поворот", "climax": "Кульмінація", "aftermath": "Наслідки",
        },
    },
    "sceneHud": {
        "toggle": "HUD сцени", "who": "Хто в кадрі", "location": "Локація",
        "time": "Story time", "status": "Стан",
        "inventory": "Інвентар / нотатки", "notSet": "Не задано",
        "unsupported": "HUD сцени доступний лише для цілей Scene.",
    },
    "editor": {
        "swipe": {
            "label": "Candidate", "prev": "Попередній Candidate",
            "next": "Наступний Candidate", "count": "v{current} / {total}",
            "empty": "Немає Candidates", "loading": "Завантаження Candidate…",
        },
        "splitScreen": {
            "toggle": "Split-редактор", "title": "Розділений перегляд",
            "select": "Інша сцена або сутність для read-only панелі",
            "close": "Закрити розділений перегляд",
            "readOnly": "Read-only перегляд — редагований буфер лишається в основному редакторі.",
            "empty": "Поки що нічого переглядати.",
        },
        "regexPost": {
            "title": "Regex-правила генерації",
            "hint": "Лише власні правила (localStorage), лінійний прохід до збереження згенерованого Candidate. Невалідні патерни вимикаються з видимою помилкою; сира відповідь провайдера зберігається в provenance.",
            "pattern": "Патерн", "replacement": "Заміна",
            "flags": "Прапори", "add": "Додати правило", "remove": "Видалити правило",
            "enabled": "Увімкнено", "errorsTitle": "Невалідне regex-правило (вимкнено)",
            "applied": "Regex-постобробку застосовано",
            "noRules": "Regex-правила генерації не налаштовано.",
        },
    },
}


def deep_merge(base, extra):
    out = dict(base)
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def ordered_merge(base, extra):
    out = {}
    for key, value in base.items():
        if key not in extra:
            out[key] = value
        elif isinstance(value, dict):
            out[key] = deep_merge(value, extra[key])
        else:
            out[key] = value
    for key, value in extra.items():
        if key not in base:
            out[key] = value
    if "sceneBlueprint" in out and "sceneHud" in out:
        reordered = {}
        inserted = False
        for key, value in out.items():
            reordered[key] = value
            if key == "commands" and not inserted:
                reordered["sceneBlueprint"] = out["sceneBlueprint"]
                reordered["sceneHud"] = out["sceneHud"]
                inserted = True
        return reordered
    return out


def main():
    for path in sorted(LOCALES.glob("*.json")):
        if path.name == "regions.json":
            continue
        node = {"ru": RU, "uk": UK}.get(path.stem, EN)
        data = json.loads(path.read_text(encoding="utf-8"))
        data = ordered_merge(data, node)
        path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print("updated", path.name)


if __name__ == "__main__":
    main()


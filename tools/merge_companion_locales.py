#!/usr/bin/env python3
"""Добавляет ключи companion.*/shortcuts.*/commands.*/toasts.* во все 8 UI-словарей.
en/ru/uk — переводы; de/fr/ja/ko/zh — зеркало en (принятая практика стабов).
Идемпотентен: существующие значения не перезаписывает. Структура (плоская
или вложенная) определяется по уже имеющимся ключам.
Запуск:  python tools/merge_companion_locales.py
"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
LOCALES = ROOT / "novelforge_runtime" / "web" / "locales"
MIRROR = ("de", "fr", "ja", "ko", "zh")

K = {
    "companion.title": ("Writing companion", "Компаньон письма", "Компаньйон письма"),
    "companion.pulse": ("Pulse", "Пульс", "Пульс"),
    "companion.lens": ("Lens", "Линза", "Лінза"),
    "companion.close": ("Close", "Закрыть", "Закрити"),
    "companion.streak": ("streak", "серия", "серія"),
    "companion.goalToday": ("today", "сегодня", "сьогодні"),
    "companion.sessionNet": ("session", "сессия", "сесія"),
    "companion.time": ("time", "время", "час"),
    "companion.pace": ("wpm", "сл/мин", "сл/хв"),
    "companion.goal": ("Daily goal (words)", "Цель дня (слов)", "Ціль дня (слів)"),
    "companion.range": ("Chart range", "Диапазон", "Діапазон"),
    "companion.metric": ("Metric", "Метрика", "Метрика"),
    "companion.mode": ("Session timer", "Таймер сессии", "Таймер сесії"),
    "companion.words": ("Words", "Слова", "Слова"),
    "companion.minutes": ("Minutes", "Минуты", "Хвилини"),
    "companion.free": ("Free", "Свободный", "Вільний"),
    "companion.chart": ("Last days", "Последние дни", "Останні дні"),
    "companion.sessions": ("Recent sessions", "Недавние сессии", "Останні сесії"),
    "companion.noSessions": ("No sessions yet — start typing.", "Сессий пока нет — начните писать.", "Сесій ще немає — почніть писати."),
    "companion.exportMd": ("Export manuscript", "Экспорт рукописи", "Експорт рукопису"),
    "companion.copySummary": ("Copy summary", "Копировать сводку", "Копіювати зведення"),
    "companion.reset": ("Reset ledger", "Сбросить журнал", "Скинути журнал"),
    "companion.resetTitle": ("Reset writing ledger?", "Сбросить журнал письма?", "Скинути журнал письма?"),
    "companion.resetMsg": ("All daily totals and session history will be cleared. You can undo right after.",
                           "Все дневные итоги и история сессий будут очищены. Сразу после можно отменить.",
                           "Усі денні підсумки та історію сесій буде очищено. Одразу після можна скасувати."),
    "companion.cancel": ("Cancel", "Отмена", "Скасувати"),
    "companion.confirm": ("Reset", "Сбросить", "Скинути"),
    "companion.undo": ("Undo", "Отменить", "Скасувати"),
    "companion.resetDone": ("Ledger cleared.", "Журнал очищен.", "Журнал очищено."),
    "companion.restored": ("Ledger restored.", "Журнал восстановлен.", "Журнал відновлено."),
    "companion.goalHit": ("Daily goal reached — well written.", "Цель дня достигнута — отлично написано.", "Ціль дня досягнута — чудово написано."),
    "companion.done": ("Timed session complete. Take a breath.", "Таймер-сессия завершена. Передохните.", "Таймер-сесію завершено. Перепочиньте."),
    "companion.copied": ("Summary copied.", "Сводка скопирована.", "Зведення скопійовано."),
    "companion.copyFail": ("Clipboard unavailable.", "Буфер обмена недоступен.", "Буфер обміну недоступний."),
    "companion.mdEmpty": ("Editor buffer is empty.", "Буфер редактора пуст.", "Буфер редактора порожній."),
    "companion.unitWords": ("w", "сл", "сл"),
    "companion.unitMin": ("min", "мин", "хв"),
    "companion.legendMet": ("goal met", "цель достигнута", "ціль досягнута"),
    "companion.legendPart": ("in progress", "в процессе", "у процесі"),
    "companion.legendToday": ("today", "сегодня", "сьогодні"),
    "companion.legendGoal": ("goal", "цель", "ціль"),
    "companion.legendMin": ("minutes", "минуты", "хвилини"),
    "companion.legendZero": ("no writing", "без письма", "без письма"),
    "companion.pauseTracking": ("Pause tracking", "Пауза трекинга", "Пауза трекінгу"),
    "companion.resumeTracking": ("Resume tracking", "Продолжить трекинг", "Продовжити трекінг"),
    "companion.lWords": ("words", "слов", "слів"),
    "companion.lSentences": ("sentences", "предложений", "речень"),
    "companion.lAvg": ("avg sent.", "сред. предл.", "сер. реч."),
    "companion.lDialogue": ("dialogue", "диалоги", "діалоги"),
    "companion.lUnique": ("unique", "уник.", "унік."),
    "companion.lDiversity": ("diversity", "разнообразие", "різноманіття"),
    "companion.stoplist": ("Stop-list", "Стоп-лист", "Стоп-лист"),
    "companion.marker": ("Dialogue marker", "Маркер диалога", "Маркер діалогу"),
    "companion.auto": ("Auto", "Авто", "Авто"),
    "companion.topN": ("Top words", "Топ слов", "Топ слів"),
    "companion.minLen": ("Min word length", "Мин. длина слова", "Мін. довжина слова"),
    "companion.typewriter": ("Typewriter scroll", "Тайпрайтер-скролл", "Тайпрайтер-скрол"),
    "companion.caretLine": ("Caret line", "Линия каретки", "Лінія каретки"),
    "companion.upperThird": ("Upper third", "Верхняя треть", "Верхня третина"),
    "companion.center": ("Center", "Центр", "Центр"),
    "companion.lowerThird": ("Lower third", "Нижняя треть", "Нижня третина"),
    "companion.off": ("Off", "Выкл", "Вимк"),
    "companion.on": ("On", "Вкл", "Увімк"),
    "companion.hist": ("Sentence length", "Длина предложений", "Довжина речень"),
    "companion.shareD": ("Dialogue / narration", "Диалог / нарратив", "Діалог / наратив"),
    "companion.topWords": ("Top words", "Частые слова", "Часті слова"),
    "companion.longest": ("Longest sentences", "Длинные предложения", "Довгі речення"),
    "companion.recompute": ("Recompute", "Пересчитать", "Перерахувати"),
    "companion.copyReport": ("Copy report", "Копировать отчёт", "Копіювати звіт"),
    "companion.exportMdShort": ("Export .md", "Экспорт .md", "Експорт .md"),
    "companion.lensEmpty": ("Editor buffer is empty.", "Буфер редактора пуст.", "Буфер редактора порожній."),
    "companion.lensCopied": ("Report copied.", "Отчёт скопирован.", "Звіт скопійовано."),
    "companion.exported": ("Report exported.", "Отчёт экспортирован.", "Звіт експортовано."),
    "companion.dlgLabel": ("Dialogue", "Диалог", "Діалог"),
    "companion.narLabel": ("Narration", "Нарратив", "Наратив"),
    "companion.voice": ("Voice", "Голос", "Голос"),
    "companion.rate": ("Rate", "Темп", "Темп"),
    "companion.play": ("Read aloud", "Читать вслух", "Читати вголос"),
    "companion.pause": ("Pause", "Пауза", "Пауза"),
    "companion.stop": ("Stop", "Стоп", "Стоп"),
    "companion.ttsNone": ("Speech synthesis unavailable in this browser.", "Синтез речи недоступен в этом браузере.", "Синтез мовлення недоступний у цьому браузері."),
    "companion.noEditor": ("Editor not ready yet.", "Редактор ещё не готов.", "Редактор ще не готовий."),
    "companion.emptyBuffer": ("Editor buffer is empty.", "Буфер редактора пуст.", "Буфер редактора порожній."),
    "shortcuts.title": ("Keyboard shortcuts", "Горячие клавиши", "Гарячі клавіші"),
    "shortcuts.close": ("Close", "Закрыть", "Закрити"),
    "shortcuts.rows.search": ("Search scenes & commands", "Поиск сцен и команд", "Пошук сцен і команд"),
    "shortcuts.rows.close": ("Close palette · exit Zen", "Закрыть палитру · выйти из Дзен", "Закрити палітру · вийти з Дзен"),
    "shortcuts.rows.help": ("This help", "Эта справка", "Ця довідка"),
    "shortcuts.rows.mention": ("Continuity mention in the editor", "Упоминание непрерывности в редакторе", "Згадка безперервності в редакторі"),
    "shortcuts.rows.navigate": ("Navigate & run in the palette", "Навигация и запуск в палитре", "Навігація та запуск у палітрі"),
    "shortcuts.rows.print": ("Print the current manuscript", "Печать текущей рукописи", "Друк поточного рукопису"),
    "commands.quickPulse": ("Toggle writing pulse", "Пульс письма — открыть/закрыть", "Пульс письма — відкрити/закрити"),
    "commands.quickLens": ("Toggle text lens", "Линза текста — открыть/закрыть", "Лінза тексту — відкрити/закрити"),
    "commands.openPulse": ("Writing pulse", "Пульс письма", "Пульс письма"),
    "commands.openLens": ("Text lens", "Линза текста", "Лінза тексту"),
    "commands.openShortcuts": ("Keyboard shortcuts", "Горячие клавиши", "Гарячі клавіші"),
    "toasts.region": ("Notifications", "Уведомления", "Сповіщення"),
    "toasts.dismiss": ("Dismiss notification", "Закрыть уведомление", "Закрити сповіщення"),
}
IDX = {"en": 0, "ru": 1, "uk": 2}


def is_flat(data: dict) -> bool:
    return any("." in k for k in data if not k.startswith("_"))


def put(data: dict, key: str, value: str, flat: bool) -> bool:
    if flat:
        if key in data:
            return False
        data[key] = value
        return True
    parts = key.split(".")
    node = data
    for p in parts[:-1]:
        nxt = node.get(p)
        if not isinstance(nxt, dict):
            nxt = {}
            node[p] = nxt
        node = nxt
    if parts[-1] in node:
        return False
    node[parts[-1]] = value
    return True


def leaves(node) -> int:
    if isinstance(node, dict):
        return sum(leaves(v) for k, v in node.items() if not k.startswith("_"))
    return 1


def main() -> int:
    if not LOCALES.is_dir():
        print(f"locales dir not found: {LOCALES}", file=sys.stderr)
        return 1
    counts = {}
    for lang in ("en", "ru", "uk", *MIRROR):
        path = LOCALES / f"{lang}.json"
        if not path.is_file():
            print(f"MISSING {path}", file=sys.stderr)
            return 1
        data = json.loads(path.read_text(encoding="utf-8"))
        flat = is_flat(data)
        src = IDX.get(lang, 0)
        added = 0
        for key, vals in K.items():
            if put(data, key, vals[src], flat):
                added += 1
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        counts[lang] = (added, leaves(data))
        print(f"{lang}: +{added} keys, {counts[lang][1]} leaves, {'flat' if flat else 'nested'}")
    base = counts["en"][1]
    bad = [l for l, (_, n) in counts.items() if n != base]
    if bad:
        print(f"PARITY MISMATCH vs en={base}: {bad}", file=sys.stderr)
        return 1
    print(f"parity OK: {base} leaves × {len(counts)} locales")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
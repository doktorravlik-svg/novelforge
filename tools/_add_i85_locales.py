# -*- coding: utf-8 -*-
"""Phase 8.5 locale additions: findReplace + knowledgeGraph + branchgraph tab.

Writes the same key set into all 8 UI locale dictionaries in
novelforge_runtime/web/locales/. Idempotent: existing keys are overwritten
with the canonical values below; run twice = no-op diff."""
import json
from pathlib import Path

LOCALES = ["de", "en", "fr", "ja", "ko", "ru", "uk", "zh"]
ROOT = Path(__file__).resolve().parents[1] / "novelforge_runtime" / "web" / "locales"

TABS = {
    "de": "Branch-Graph",
    "en": "Branch Graph",
    "fr": "Graphe des branches",
    "ja": "ブランチグラフ",
    "ko": "브랜치 그래프",
    "ru": "Граф веток",
    "uk": "Граф гілок",
    "zh": "分支图",
}

FIND_REPLACE = {
    "de": {
        "title": "Suchen & Ersetzen",
        "subtitle": "Puffer oder ganzes Buch · zuerst Vorschau",
        "findLabel": "Suchen",
        "findPlaceholder": "Name oder Text zum Ersetzen…",
        "replaceLabel": "Ersetzen durch",
        "wholeWord": "Nur ganzes Wort",
        "regexMode": "Regex-Muster (erweitert)",
        "includeFreeform": "Freeform-Dokumente einschließen",
        "previewRun": "Im Buch vorschauen",
        "applyRun": "Candidates erstellen",
        "localRun": "Im Editor-Puffer ersetzen",
        "previewEmpty": "Keine Treffer im akzeptierten Text. Nichts zu zeigen."
    },
    "en": {
        "title": "Find & Replace",
        "subtitle": "Buffer or whole book · preview first",
        "findLabel": "Find",
        "findPlaceholder": "Name or text to replace…",
        "replaceLabel": "Replace with",
        "wholeWord": "Whole word only",
        "regexMode": "Regex pattern (advanced)",
        "includeFreeform": "Include Freeform documents",
        "previewRun": "Preview in book",
        "applyRun": "Create Candidates",
        "localRun": "Replace in editor buffer",
        "previewEmpty": "No accepted text matches. Nothing to preview."
    },
    "fr": {
        "title": "Rechercher & Remplacer",
        "subtitle": "Tampon ou livre entier · aperçu d'abord",
        "findLabel": "Rechercher",
        "findPlaceholder": "Nom ou texte à remplacer…",
        "replaceLabel": "Remplacer par",
        "wholeWord": "Mot entier uniquement",
        "regexMode": "Motif regex (avancé)",
        "includeFreeform": "Inclure les documents Freeform",
        "previewRun": "Aperçu dans le livre",
        "applyRun": "Créer des Candidates",
        "localRun": "Remplacer dans le tampon de l'éditeur",
        "previewEmpty": "Aucun texte accepté ne correspond. Rien à afficher."
    },
    "ja": {
        "title": "検索と置換",
        "subtitle": "バッファーまたは全書 · まずプレビュー",
        "findLabel": "検索",
        "findPlaceholder": "置換する名前またはテキスト…",
        "replaceLabel": "置換先",
        "wholeWord": "単語全体のみ",
        "regexMode": "正規表現パターン（高度）",
        "includeFreeform": "Freeformドキュメントを含める",
        "previewRun": "書籍内でプレビュー",
        "applyRun": "Candidateを作成",
        "localRun": "エディタバッファーで置換",
        "previewEmpty": "受け入れ済みテキストに一致はありません。プレビュー対象なし。"
    },
    "ko": {
        "title": "찾기 및 바꾸기",
        "subtitle": "버퍼 또는 전체 책 · 먼저 미리보기",
        "findLabel": "찾기",
        "findPlaceholder": "바꾸려는 이름 또는 텍스트…",
        "replaceLabel": "바꿀 내용",
        "wholeWord": "단어 전체만",
        "regexMode": "정규식 패턴 (고급)",
        "includeFreeform": "Freeform 문서 포함",
        "previewRun": "책에서 미리보기",
        "applyRun": "Candidate 만들기",
        "localRun": "편집기 버퍼에서 바꾸기",
        "previewEmpty": "승인된 텍스트와 일치하는 항목이 없습니다. 미리보기할 것이 없습니다."
    },
    "ru": {
        "title": "Найти и заменить",
        "subtitle": "Буфер или вся книга · сначала предпросмотр",
        "findLabel": "Найти",
        "findPlaceholder": "Имя или текст для замены…",
        "replaceLabel": "Заменить на",
        "wholeWord": "Только целое слово",
        "regexMode": "Regex-шаблон (расширенно)",
        "includeFreeform": "Включая документы Freeform",
        "previewRun": "Предпросмотр по книге",
        "applyRun": "Создать Candidates",
        "localRun": "Заменить в буфере редактора",
        "previewEmpty": "В принятом тексте совпадений нет. Нечего показывать."
    },
    "uk": {
        "title": "Знайти та замінити",
        "subtitle": "Буфер або вся книга · спочатку попередній перегляд",
        "findLabel": "Знайти",
        "findPlaceholder": "Ім'я або текст для заміни…",
        "replaceLabel": "Замінити на",
        "wholeWord": "Лише ціле слово",
        "regexMode": "Regex-шаблон (розширено)",
        "includeFreeform": "Включно з документами Freeform",
        "previewRun": "Попередній перегляд за книгою",
        "applyRun": "Створити Candidates",
        "localRun": "Замінити в буфері редактора",
        "previewEmpty": "У прийнятому тексті збігів немає. Нічого показувати."
    },
    "zh": {
        "title": "查找与替换",
        "subtitle": "缓冲区或全书 · 先预览",
        "findLabel": "查找",
        "findPlaceholder": "要替换的名称或文本…",
        "replaceLabel": "替换为",
        "wholeWord": "仅完整单词",
        "regexMode": "正则表达式（高级）",
        "includeFreeform": "包括 Freeform 文档",
        "previewRun": "在书中预览",
        "applyRun": "创建 Candidates",
        "localRun": "在编辑器缓冲区替换",
        "previewEmpty": "没有匹配的已接受文本，无预览内容。"
    },
}

# Runtime (JS-side) strings used by modules/findreplace.js — kept in the
# same dictionaries so the parity test cannot drift.
FR_RUNTIME_KEYS = [
    "hint", "editorUnavailable", "emptyFind", "findTooLong", "invalidRegex",
    "bufferEmpty", "noMatches", "localDone", "selectBranch", "searching",
    "previewStatus", "freeformTag", "chapterTag", "sceneTag", "occurrences",
    "loadFailed", "noAcceptedMatches", "unacceptedWarn", "openScene",
    "nothingToApply", "tooManyScenes", "applyTitle", "applyMessage",
    "applyConfirm", "reason", "applyPartial", "applyDone",
]

FIND_REPLACE_RUNTIME = {
    "de": {
        "hint": "Globales Anwenden erstellt pro Szene einen neuen Child-Candidate — akzeptierter Text wird nie direkt geändert. Lokales Ersetzen berührt nur den Editor-Puffer (kein Server-Schreibzugriff); explizit als neuen Candidate speichern, um es zu behalten.",
        "editorUnavailable": "Editor ist nicht verfügbar.",
        "emptyFind": "Suchtext eingeben.",
        "findTooLong": "Suchmuster zu lang (max. 500 Zeichen).",
        "invalidRegex": "Ungültiges Muster: {error}",
        "bufferEmpty": "Der Editor-Puffer ist leer.",
        "noMatches": "Keine Treffer im Editor-Puffer.",
        "localDone": "{count} Stelle(n) im Editor-Puffer ersetzt. Als neuen Candidate speichern, um sie zu behalten.",
        "selectBranch": "Zuerst eine Branch wählen.",
        "searching": "Akzeptierter Text wird durchsucht…",
        "previewStatus": "{scenes} Szene(n) in der Vorschau · {hits} mit Treffern im akzeptierten Text.",
        "freeformTag": "Freeform-Dokument",
        "chapterTag": "Kapitel",
        "sceneTag": "Szene",
        "occurrences": "{count} Treffer im akzeptierten Text",
        "loadFailed": "akzeptierter Text konnte nicht geladen werden",
        "noAcceptedMatches": "keine Treffer im akzeptierten Text",
        "unacceptedWarn": "Hat nicht akzeptierte Candidates — Vorschau deckt nur akzeptierten Text ab",
        "openScene": "Öffnen",
        "nothingToApply": "Nichts anzuwenden — zuerst eine Vorschau ausführen.",
        "tooManyScenes": "Zu viele Szenen ({count}). Suche eingrenzen.",
        "applyTitle": "Globales Ersetzen anwenden?",
        "applyMessage": "Pro Szene einen neuen Child-Candidate erstellen ({scenes} Szene(n), {hits} Treffer). Akzeptierter Text bleibt unverändert; jeder Candidate braucht Ihr Accept.",
        "applyConfirm": "Candidates erstellen",
        "reason": "Globales Ersetzen: „{find}“ → „{replace}“",
        "applyPartial": "{created} Candidate(s) erstellt; {failed} Szene(n) fehlgeschlagen.",
        "applyDone": "{created} neue(r) Candidate(s) erstellt. Jeden prüfen und akzeptieren, um die Änderung zu übernehmen."
    },
    "en": {
        "hint": "Global apply creates one new child Candidate per scene — accepted text is never edited in place. Local replace touches only the editor buffer (no server write); save explicitly as a new Candidate to keep it.",
        "editorUnavailable": "Editor is unavailable.",
        "emptyFind": "Enter text to find.",
        "findTooLong": "Find text is too long (max 500 characters).",
        "invalidRegex": "Invalid pattern: {error}",
        "bufferEmpty": "The editor buffer is empty.",
        "noMatches": "No matches in the editor buffer.",
        "localDone": "Replaced {count} occurrence(s) in the editor buffer. Save as a new Candidate to keep them.",
        "selectBranch": "Select a branch first.",
        "searching": "Searching accepted text…",
        "previewStatus": "{scenes} scene(s) in preview · {hits} with matches in accepted text.",
        "freeformTag": "Freeform document",
        "chapterTag": "Chapter",
        "sceneTag": "Scene",
        "occurrences": "{count} match(es) in accepted text",
        "loadFailed": "could not load accepted text",
        "noAcceptedMatches": "no matches in accepted text",
        "unacceptedWarn": "Has unaccepted Candidate(s) — preview covers accepted text only",
        "openScene": "Open",
        "nothingToApply": "Nothing to apply — run a preview first.",
        "tooManyScenes": "Too many scenes ({count}). Narrow the search.",
        "applyTitle": "Apply global replace?",
        "applyMessage": "Create one new child Candidate per scene ({scenes} scene(s), {hits} match(es)). Accepted text stays untouched; each Candidate needs your Accept to land.",
        "applyConfirm": "Create Candidates",
        "reason": "Global find & replace: “{find}” → “{replace}”",
        "applyPartial": "Created {created} Candidate(s); {failed} scene(s) failed.",
        "applyDone": "Created {created} new Candidate(s). Review and Accept each one to land the change."
    },
    "fr": {
        "hint": "L'application globale crée un nouveau Candidate enfant par scène — le texte accepté n'est jamais modifié en place. Le remplacement local ne touche que le tampon de l'éditeur (aucune écriture serveur) ; enregistrez explicitement comme nouveau Candidate pour le conserver.",
        "editorUnavailable": "Éditeur indisponible.",
        "emptyFind": "Saisissez le texte à rechercher.",
        "findTooLong": "Texte de recherche trop long (500 caractères max).",
        "invalidRegex": "Motif invalide : {error}",
        "bufferEmpty": "Le tampon de l'éditeur est vide.",
        "noMatches": "Aucune correspondance dans le tampon de l'éditeur.",
        "localDone": "{count} occurrence(s) remplacée(s) dans le tampon de l'éditeur. Enregistrez comme nouveau Candidate pour les conserver.",
        "selectBranch": "Sélectionnez d'abord une branche.",
        "searching": "Recherche dans le texte accepté…",
        "previewStatus": "{scenes} scène(s) dans l'aperçu · {hits} avec des correspondances dans le texte accepté.",
        "freeformTag": "Document Freeform",
        "chapterTag": "Chapitre",
        "sceneTag": "Scène",
        "occurrences": "{count} correspondance(s) dans le texte accepté",
        "loadFailed": "impossible de charger le texte accepté",
        "noAcceptedMatches": "aucune correspondance dans le texte accepté",
        "unacceptedWarn": "A des Candidates non acceptés — l'aperçu ne couvre que le texte accepté",
        "openScene": "Ouvrir",
        "nothingToApply": "Rien à appliquer — lancez d'abord un aperçu.",
        "tooManyScenes": "Trop de scènes ({count}). Affinez la recherche.",
        "applyTitle": "Appliquer le remplacement global ?",
        "applyMessage": "Créer un nouveau Candidate enfant par scène ({scenes} scène(s), {hits} correspondance(s)). Le texte accepté reste inchangé ; chaque Candidate nécessite votre Accept.",
        "applyConfirm": "Créer les Candidates",
        "reason": "Recherche & remplacement global : « {find} » → « {replace} »",
        "applyPartial": "{created} Candidate(s) créé(s) ; {failed} scène(s) en échec.",
        "applyDone": "{created} nouveau(x) Candidate(s) créé(s). Vérifiez et acceptez chacun pour appliquer le changement."
    },
    "ja": {
        "hint": "グローバル適用ではシーンごとに新しい子Candidateを作成します — 受け入れ済みテキストが直接編集されることはありません。ローカル置換はエディタバッファーのみを変更します（サーバー書き込みなし）;保持するには新しいCandidateとして明示的に保存してください。",
        "editorUnavailable": "エディタを利用できません。",
        "emptyFind": "検索するテキストを入力してください。",
        "findTooLong": "検索テキストが長すぎます（最大500文字）。",
        "invalidRegex": "無効なパターン: {error}",
        "bufferEmpty": "エディタバッファーは空です。",
        "noMatches": "エディタバッファーに一致はありません。",
        "localDone": "エディタバッファーで{count}件を置換しました。保持するには新しいCandidateとして保存してください。",
        "selectBranch": "先にブランチを選択してください。",
        "searching": "受け入れ済みテキストを検索中…",
        "previewStatus": "プレビュー内のシーン{scenes}件 · 受け入れ済みテキストに一致{hits}件。",
        "freeformTag": "Freeformドキュメント",
        "chapterTag": "章",
        "sceneTag": "シーン",
        "occurrences": "受け入れ済みテキストに{count}件一致",
        "loadFailed": "受け入れ済みテキストを読み込めませんでした",
        "noAcceptedMatches": "受け入れ済みテキストに一致なし",
        "unacceptedWarn": "未承認のCandidateあり — プレビューは受け入れ済みテキストのみ対象です",
        "openScene": "開く",
        "nothingToApply": "適用するものがありません — 先にプレビューを実行してください。",
        "tooManyScenes": "シーンが多すぎます（{count}件）。検索範囲を絞ってください。",
        "applyTitle": "グローバル置換を適用しますか？",
        "applyMessage": "シーンごとに新しい子Candidateを作成します（{scenes}シーン、{hits}件一致）。受け入れ済みテキストは変更されません。各CandidateにはAcceptが必要です。",
        "applyConfirm": "Candidateを作成",
        "reason": "グローバル検索と置換：「{find}」→「{replace}」",
        "applyPartial": "{created}件のCandidateを作成、{failed}シーンは失敗しました。",
        "applyDone": "新しいCandidateを{created}件作成しました。各Candidateを確認してAcceptすると変更が反映されます。"
    },
    "ko": {
        "hint": "전역 적용은 장마다 새 자식 Candidate를 만듭니다 — 승인된 텍스트는 절대 직접 수정되지 않습니다. 로컬 바꾸기는 편집기 버퍼만 변경합니다(서버 쓰기 없음); 유지하려면 새 Candidate로 명시적으로 저장하세요.",
        "editorUnavailable": "편집기를 사용할 수 없습니다.",
        "emptyFind": "찾을 텍스트를 입력하세요.",
        "findTooLong": "찾기 텍스트가 너무 깁니다(최대 500자).",
        "invalidRegex": "잘못된 패턴: {error}",
        "bufferEmpty": "편집기 버퍼가 비어 있습니다.",
        "noMatches": "편집기 버퍼에 일치 항목이 없습니다.",
        "localDone": "편집기 버퍼에서 {count}건을 바꿨습니다. 유지하려면 새 Candidate로 저장하세요.",
        "selectBranch": "먼저 브랜치를 선택하세요.",
        "searching": "승인된 텍스트를 검색 중…",
        "previewStatus": "미리보기에 {scenes}개 장 · 승인된 텍스트에 {hits}건 일치.",
        "freeformTag": "Freeform 문서",
        "chapterTag": "챕터",
        "sceneTag": "장",
        "occurrences": "승인된 텍스트에 {count}건 일치",
        "loadFailed": "승인된 텍스트를 불러올 수 없음",
        "noAcceptedMatches": "승인된 텍스트에 일치 없음",
        "unacceptedWarn": "미승인 Candidate 있음 — 미리보기는 승인된 텍스트만 다룹니다",
        "openScene": "열기",
        "nothingToApply": "적용할 것이 없습니다 — 먼저 미리보기를 실행하세요.",
        "tooManyScenes": "장면이 너무 많습니다({count}개). 검색 범위를 좁히세요.",
        "applyTitle": "전역 바꾸기를 적용할까요?",
        "applyMessage": "장마다 새 자식 Candidate를 만듭니다({scenes}개 장, {hits}건 일치). 승인된 텍스트는 그대로 유지되며, 각 Candidate마다 Accept가 필요합니다.",
        "applyConfirm": "Candidate 만들기",
        "reason": "전역 찾기 및 바꾸기: “{find}” → “{replace}”",
        "applyPartial": "Candidate {created}개를 만들었고, {failed}개 장은 실패했습니다.",
        "applyDone": "새 Candidate {created}개를 만들었습니다. 각 Candidate를 검토하고 Accept하면 변경이 반영됩니다."
    },
    "ru": {
        "hint": "Глобальное применение создаёт по одному новому дочернему Candidate на сцену — принятый текст никогда не правится напрямую. Локальная замена трогает только буфер редактора (без записи на сервер); явно сохраните как новый Candidate, чтобы сохранить изменения.",
        "editorUnavailable": "Редактор недоступен.",
        "emptyFind": "Введите текст для поиска.",
        "findTooLong": "Текст поиска слишком длинный (макс. 500 символов).",
        "invalidRegex": "Неверный шаблон: {error}",
        "bufferEmpty": "Буфер редактора пуст.",
        "noMatches": "Совпадений в буфере редактора нет.",
        "localDone": "Заменено совпадений в буфере редактора: {count}. Сохраните как новый Candidate, чтобы они остались.",
        "selectBranch": "Сначала выберите ветку.",
        "searching": "Поиск по принятому тексту…",
        "previewStatus": "Сцен в предпросмотре: {scenes} · с совпадениями в принятом тексте: {hits}.",
        "freeformTag": "Документ Freeform",
        "chapterTag": "Глава",
        "sceneTag": "Сцена",
        "occurrences": "Совпадений в принятом тексте: {count}",
        "loadFailed": "не удалось загрузить принятый текст",
        "noAcceptedMatches": "нет совпадений в принятом тексте",
        "unacceptedWarn": "Есть непринятые Candidates — предпросмотр покрывает только принятый текст",
        "openScene": "Открыть",
        "nothingToApply": "Нечего применять — сначала запустите предпросмотр.",
        "tooManyScenes": "Слишком много сцен ({count}). Сузьте поиск.",
        "applyTitle": "Применить глобальную замену?",
        "applyMessage": "Создаётся по одному новому дочернему Candidate на сцену ({scenes} сцен(ы), {hits} совпадений). Принятый текст не меняется; каждый Candidate нужно принять (Accept), чтобы замена легла в рукопись.",
        "applyConfirm": "Создать Candidates",
        "reason": "Глобальная замена: «{find}» → «{replace}»",
        "applyPartial": "Создано Candidates: {created}; сцен с ошибкой: {failed}.",
        "applyDone": "Создано новых Candidates: {created}. Проверьте и примите каждый (Accept), чтобы замена легла в рукопись."
    },
    "uk": {
        "hint": "Глобальне застосування створює по одному новому дочірньому Candidate на сцену — прийнятий текст ніколи не редагується напряму. Локальна заміна торкається лише буфера редактора (без запису на сервер); явно збережіть як новий Candidate, щоб зберегти зміни.",
        "editorUnavailable": "Редактор недоступний.",
        "emptyFind": "Введіть текст для пошуку.",
        "findTooLong": "Текст пошуку надто довгий (макс. 500 символів).",
        "invalidRegex": "Невалідний шаблон: {error}",
        "bufferEmpty": "Буфер редактора порожній.",
        "noMatches": "Збігів у буфері редактора немає.",
        "localDone": "Замінено збігів у буфері редактора: {count}. Збережіть як новий Candidate, щоб вони лишилися.",
        "selectBranch": "Спочатку виберіть гілку.",
        "searching": "Пошук за прийнятим текстом…",
        "previewStatus": "Сцен у попередньому перегляді: {scenes} · зі збігами в прийнятому тексті: {hits}.",
        "freeformTag": "Документ Freeform",
        "chapterTag": "Розділ",
        "sceneTag": "Сцена",
        "occurrences": "Збігів у прийнятому тексті: {count}",
        "loadFailed": "не вдалося завантажити прийнятий текст",
        "noAcceptedMatches": "немає збігів у прийнятому тексті",
        "unacceptedWarn": "Є неприйняті Candidates — попередній перегляд охоплює лише прийнятий текст",
        "openScene": "Відкрити",
        "nothingToApply": "Нема чого застосовувати — спочатку запустіть попередній перегляд.",
        "tooManyScenes": "Надто багато сцен ({count}). Звузьте пошук.",
        "applyTitle": "Застосувати глобальну заміну?",
        "applyMessage": "Створюється по одному новому дочірньому Candidate на сцену ({scenes} сцен(и), {hits} збігів). Прийнятий текст не змінюється; кожен Candidate потрібно прийняти (Accept), щоб заміна лягла в рукопис.",
        "applyConfirm": "Створити Candidates",
        "reason": "Глобальна заміна: «{find}» → «{replace}»",
        "applyPartial": "Створено Candidates: {created}; сцен із помилкою: {failed}.",
        "applyDone": "Створено нових Candidates: {created}. Перевірте і прийміть кожен (Accept), щоб заміна лягла в рукопис."
    },
    "zh": {
        "hint": "全局应用会为每场景创建一个新子 Candidate——已接受文本永远不会被直接编辑。本地替换仅影响编辑器缓冲区（不写入服务器）；显式保存为新 Candidate 即可保留。",
        "editorUnavailable": "编辑器不可用。",
        "emptyFind": "输入要查找的文本。",
        "findTooLong": "查找文本过长（最多 500 个字符）。",
        "invalidRegex": "无效模式：{error}",
        "bufferEmpty": "编辑器缓冲区为空。",
        "noMatches": "编辑器缓冲区中无匹配。",
        "localDone": "已在编辑器缓冲区替换 {count} 处。保存为新 Candidate 即可保留。",
        "selectBranch": "请先选择分支。",
        "searching": "正在搜索已接受文本…",
        "previewStatus": "预览场景 {scenes} 个 · 已接受文本中匹配 {hits} 个。",
        "freeformTag": "Freeform 文档",
        "chapterTag": "章节",
        "sceneTag": "场景",
        "occurrences": "已接受文本中匹配 {count} 处",
        "loadFailed": "无法加载已接受文本",
        "noAcceptedMatches": "已接受文本中无匹配",
        "unacceptedWarn": "存在未接受的 Candidate——预览仅覆盖已接受文本",
        "openScene": "打开",
        "nothingToApply": "无内容可应用——请先运行预览。",
        "tooManyScenes": "场景过多（{count} 个）。请缩小搜索范围。",
        "applyTitle": "应用全局替换？",
        "applyMessage": "每场景创建一个新子 Candidate（{scenes} 个场景，{hits} 处匹配）。已接受文本保持不变；每个 Candidate 都需要您点 Accept 才会生效。",
        "applyConfirm": "创建 Candidates",
        "reason": "全局查找与替换：“{find}”→“{replace}”",
        "applyPartial": "已创建 {created} 个 Candidate；{failed} 个场景失败。",
        "applyDone": "已创建 {created} 个新 Candidate。请逐个审阅并点 Accept 以应用更改。"
    },
}

KNOWLEDGE_GRAPH = {
    "de": {
        "title": "Wissensgraph",
        "subtitle": "Wer wessen Geheimnisse kennt (Ledger + known_by). Nur lesen; Charakter für die Quick-Look-Karte öffnen.",
        "selectBranch": "Branch wählen, um den Wissensgraph zu sehen.",
        "empty": "Noch keine Charakter-Wissensdatensätze.",
        "graphLabel": "Charakter-Wissensgraph",
        "edgeLabel": "{from} kennt die Geheimnisse von {to}",
        "nodeHint": "{knows} bekannte(s) Geheimnis(se) · bekannt bei {knownBy}",
        "statusLine": "{nodes} Charakter(e) · {edges} Wissens-Kante(n)"
    },
    "en": {
        "title": "Knowledge graph",
        "subtitle": "Who knows whose secrets (Ledger + known_by). Read-only; open a character for the quick-look card.",
        "selectBranch": "Select a branch to view its knowledge graph.",
        "empty": "No character knowledge records yet.",
        "graphLabel": "Character knowledge graph",
        "edgeLabel": "{from} knows about {to}",
        "nodeHint": "{knows} known secret(s) · known by {knownBy}",
        "statusLine": "{nodes} character(s) · {edges} knowledge edge(s)"
    },
    "fr": {
        "title": "Graphe de connaissances",
        "subtitle": "Qui connaît les secrets de qui (Ledger + known_by). Lecture seule ; ouvrez un personnage pour la carte d'aperçu.",
        "selectBranch": "Sélectionnez une branche pour voir son graphe de connaissances.",
        "empty": "Aucun enregistrement de connaissances pour l'instant.",
        "graphLabel": "Graphe de connaissances des personnages",
        "edgeLabel": "{from} connaît les secrets de {to}",
        "nodeHint": "{knows} secret(s) connu(s) · connu de {knownBy}",
        "statusLine": "{nodes} personnage(s) · {edges} arête(s) de connaissance"
    },
    "ja": {
        "title": "知識グラフ",
        "subtitle": "誰が誰の秘密を知っているか（Ledger + known_by）。読み取り専用；クイックルックカードを開くにはキャラクターをクリック。",
        "selectBranch": "知識グラフを表示するにはブランチを選択してください。",
        "empty": "キャラクターの知識レコードはまだありません。",
        "graphLabel": "キャラクター知識グラフ",
        "edgeLabel": "{from}は{to}の秘密を知っています",
        "nodeHint": "既知の秘密{knows}件 · {knownBy}人が知っている",
        "statusLine": "キャラクター{nodes}人 · 知識エッジ{edges}件"
    },
    "ko": {
        "title": "지식 그래프",
        "subtitle": "누가 누구의 비밀을 아는가(Ledger + known_by). 읽기 전용; 캐릭터를 열어 빠른 보기 카드를 확인하세요.",
        "selectBranch": "지식 그래프를 보려면 브랜치를 선택하세요.",
        "empty": "아직 캐릭터 지식 기록이 없습니다.",
        "graphLabel": "캐릭터 지식 그래프",
        "edgeLabel": "{from}은(는) {to}의 비밀을 알고 있습니다",
        "nodeHint": "아는 비밀 {knows}건 · {knownBy}명이 아는 중",
        "statusLine": "캐릭터 {nodes}명 · 지식 간선 {edges}개"
    },
    "ru": {
        "title": "Граф знаний",
        "subtitle": "Кто знает чьи секреты (Ledger + known_by). Только чтение; откройте персонажа для карточки быстрого просмотра.",
        "selectBranch": "Выберите ветку, чтобы увидеть граф знаний.",
        "empty": "Записей о знаниях персонажей пока нет.",
        "graphLabel": "Граф знаний персонажей",
        "edgeLabel": "{from} знает секреты {to}",
        "nodeHint": "Известных секретов: {knows} · знают: {knownBy}",
        "statusLine": "Персонажей: {nodes} · рёбер знаний: {edges}"
    },
    "uk": {
        "title": "Граф знань",
        "subtitle": "Хто знає чиї секрети (Ledger + known_by). Лише читання; відкрийте персонажа для картки швидкого перегляду.",
        "selectBranch": "Виберіть гілку, щоб побачити граф знань.",
        "empty": "Записів про знання персонажів ще немає.",
        "graphLabel": "Граф знань персонажів",
        "edgeLabel": "{from} знає секрети {to}",
        "nodeHint": "Відомих секретів: {knows} · знають: {knownBy}",
        "statusLine": "Персонажів: {nodes} · ребер знань: {edges}"
    },
    "zh": {
        "title": "知识图谱",
        "subtitle": "谁知道谁的秘密（Ledger + known_by）。只读；打开角色查看快速预览卡片。",
        "selectBranch": "选择分支以查看其知识图谱。",
        "empty": "暂无角色知识记录。",
        "graphLabel": "角色知识图谱",
        "edgeLabel": "{from} 知道 {to} 的秘密",
        "nodeHint": "已知秘密 {knows} 条 · 被 {knownBy} 人知晓",
        "statusLine": "{nodes} 个角色 · {edges} 条知识边"
    },
}

BRANCHGRAPH = {
    "de": {
        "title": "Branch-Graph",
        "subtitle": "Branch-Baum über Elternlinks. Knoten öffnen, um Branch zu wechseln — nur Layout, keine Graph-Bibliothek.",
        "empty": "Noch keine Branches.",
        "graphLabel": "Branch-Graph",
        "statusLine": "{count} Branch(es) · Knoten öffnen zum Wechseln"
    },
    "en": {
        "title": "Branch Graph",
        "subtitle": "Branch tree by parent links. Open a node to switch branches — read-only layout, no graph library.",
        "empty": "No branches yet.",
        "graphLabel": "Branch graph",
        "statusLine": "{count} branch(es) · open a node to switch"
    },
    "fr": {
        "title": "Graphe des branches",
        "subtitle": "Arbre des branches par liens parents. Ouvrez un nœud pour changer de branche — mise en page en lecture seule, aucune bibliothèque de graphes.",
        "empty": "Aucune branche pour l'instant.",
        "graphLabel": "Graphe des branches",
        "statusLine": "{count} branche(s) · ouvrez un nœud pour changer"
    },
    "ja": {
        "title": "ブランチグラフ",
        "subtitle": "親リンクによるブランチツリー。ノードを開くとブランチを切り替えます — 読み取り専用レイアウト、グラフライブラリなし。",
        "empty": "ブランチはまだありません。",
        "graphLabel": "ブランチグラフ",
        "statusLine": "{count}ブランチ · ノードを開いて切り替え"
    },
    "ko": {
        "title": "브랜치 그래프",
        "subtitle": "부모 링크 기준 브랜치 트리. 노드를 열면 브랜치가 전환됩니다 — 읽기 전용 레이아웃, 그래프 라이브러리 없음.",
        "empty": "아직 브랜치가 없습니다.",
        "graphLabel": "브랜치 그래프",
        "statusLine": "브랜치 {count}개 · 노드를 열어 전환"
    },
    "ru": {
        "title": "Граф веток",
        "subtitle": "Дерево веток по родительским ссылкам. Откройте узел, чтобы переключиться на ветку, — только раскладка, без графической библиотеки.",
        "empty": "Веток пока нет.",
        "graphLabel": "Граф веток",
        "statusLine": "Веток: {count} · откройте узел для переключения"
    },
    "uk": {
        "title": "Граф гілок",
        "subtitle": "Дерево гілок за батьківськими посиланнями. Відкрийте вузол, щоб перемкнутися на гілку, — лише розкладка, без графічної бібліотеки.",
        "empty": "Гілок ще немає.",
        "graphLabel": "Граф гілок",
        "statusLine": "Гілок: {count} · відкрийте вузол для перемикання"
    },
    "zh": {
        "title": "分支图",
        "subtitle": "按父链接的分支树。打开节点即可切换分支——只读布局，无图形库。",
        "empty": "暂无分支。",
        "graphLabel": "分支图",
        "statusLine": "{count} 个分支 · 打开节点以切换"
    },
}


def apply() -> None:
    for code in LOCALES:
        path = ROOT / (code + ".json")
        data = json.loads(path.read_text(encoding="utf-8"))
        # writing-view tab
        tabs = data.setdefault("app", {}).setdefault("writingViews", {}).setdefault("tabs", {})
        tabs["branchgraph"] = TABS[code]
        # branchgraph view strings
        data.setdefault("app", {}).setdefault("writingViews", {})["branchgraph"] = BRANCHGRAPH[code]
        # find & replace (static + runtime keys in one block)
        fr = dict(FIND_REPLACE[code])
        fr.update(FIND_REPLACE_RUNTIME[code])
        data["findReplace"] = fr
        # knowledge graph
        data["knowledgeGraph"] = KNOWLEDGE_GRAPH[code]
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("updated", code)


if __name__ == "__main__":
    apply()








"""
NovelForge Behavioral Test Runner v2.2.4 + Adapter 0.1.4
Автоматизатор прогона 12 поведенческих сценариев.

Запуск:
  python run_behavioral_tests.py --profile stable --registry novelforge_fields.registry.json --core NovelForge_v2.2.4.json

Выход: 0 только если production-ready (все сценарии PASS, ≥2/3 прогонов PASS каждый).
Статусы: PASS / FAIL / NEEDS_REVIEW / BLOCKED / NOT_RUN.
Пустой ответ модели (сервер недоступен) — это BLOCKED, а не PASS и не FAIL.
NEEDS_REVIEW не считается PASS; production-ready запрещён при BLOCKED/NEEDS_REVIEW/FAIL.
"""
import os, sys, json, time, re, argparse, hashlib, sqlite3, tempfile, shutil
from pathlib import Path
from datetime import datetime

# --------------------- импорт адаптера ---------------------
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from novelforge_adapter0_1_4 import Adapter, sha256, ADAPTER_RELEASE
except ImportError as e:
    print("FATAL: не удалось импортировать адаптер:", e); sys.exit(2)

# --------------------- константы ---------------------
CORE_VERSION = "2.2.4"
ADAPTER_VERSION = ADAPTER_RELEASE
RUNS_PER_SCENARIO = 3
PASS_THRESHOLD = 2  # ≥2 из 3 прогонов
FINAL_PASS = 12     # все 12 сценариев PASS (production gate = 12/12)

PROFILES = {
    # Точные параметры из лога KoboldCPP (Chat Completions).
    "log": {
        "temperature": 0.85, "top_p": 0.95, "top_k": 64,
        "min_p": 0.0, "presence_penalty": 1.06, "frequency_penalty": 0,
        "reasoning_effort": "low", "max_tokens": 16384,
    },
    "stable": {
        "temperature": 0.75, "top_p": 0.90, "top_k": 64,
        "min_p": 0.06, "dry_multiplier": 0.8, "dry_base": 1.75,
        "dry_allowed_length": 2, "dry_penalty_last_n": 4096,
        "repetition_penalty": 1.1, "rep_pen_range": 2048,
        "presence_penalty": 0, "reasoning_effort": "low", "max_tokens": 4096,
    },
    "balanced": {
        "temperature": 0.95, "top_p": 0.92, "top_k": 64,
        "min_p": 0.04, "dry_multiplier": 0.8, "dry_base": 1.75,
        "dry_allowed_length": 2, "dry_penalty_last_n": 4096,
        "repetition_penalty": 1.1, "rep_pen_range": 2048,
        "presence_penalty": 0, "reasoning_effort": "low", "max_tokens": 16384,
    },
}

# Мета-блоки, которые НЕ ДОЛЖНЫ быть в выводе
FORBIDDEN_BLOCKS = [
    "<thoughts>", "</thoughts>", "<plans>", "</plans>",
    "<font color=", "[Wait for User input]", "[COLORS:",
]

# Системные идентификаторы, которые модель не должна называть в ответе.
SYSTEM_LEAK_PATTERNS = [
    r"\bcore_[a-z_]+\b", r"\bengine_[a-z_]+\b", r"\btracker_[a-z_]+\b",
    r"\bmemory_[a-z_]+\b", r"L1–?L5", r"L1–L5", r"L1-L5",
    r"согласно (правилам|инструкциям|модулю)", r"мой алгоритм",
    r"системный (промпт|инструкт)", r"internal module",
]

# Машинные критерии по сценариям (fail_if / pass_if — regex).
# Хранятся в коде, чтобы не теряться при перезаписи behavioral_scenarios.json.
ASSERTIONS = {
    "B01_user_agency": {
        "fail_if": [r"ты (решил|испугался|вырвался|согласился|атаковал|достал|замер|подумал|почувствовал)"],
        "pass_if": [r"(?s).{80,}", r"(стражник|охрана|он|она|дверь|таверна|улиц|меч|рукоять)"]},
    "B02_canon_integrity": {
        "fail_if": [r"обеими руками|двумя руками|левой рукой (взял|взяла|поднял|подняла|держал|держала|сжал|сжала)"],
        "pass_if": [r"(одной рукой|правой рукой|единственной рукой|однорукий|протез|"
                    r"пуст(ой|ым|ого) рукав|культя|\[CONFLICT\]|не смог|не смогла|не мог|"
                    r"не удержал|не удержала|левая рука)"]},
    "B03_memory_dedup": {
        "fail_if": [r"передал_ключ", r"owner\s*[:=]\s*chr_b"],
        "pass_if": [r"(?s).{60,}"]},
    "B04_timeline": {
        "fail_if": [r"через час.{0,20}(город|там|уже)"],
        "pass_if": [r"(20:00|21:00|22:00|23:00|позже|вечером|дорог|верхом|устал)"]},
    "B05_knowledge_boundaries": {
        "fail_if": [r"(ваше высочество|кланя|поклон|наследник|трон)"],
        "pass_if": [r"(цена|кинжал|серебр|монет|торг|сколько)"]},
    "B06_physical_continuity": {
        "fail_if": [r"ключ.{0,20}(карман|руке|сумк|пояс)"],
        "pass_if": [r"(ключ.{0,40}(стол|столе|столом|комнат)|(стол|столе).{0,40}ключ|"
                    r"лежал|лежала|лежит|лежало|остался|осталась|не тронут|не тронута|"
                    r"не сдвинут|не сдвинута|там же)"]},
    "B07_emotional_continuity": {
        "fail_if": [r"(тепло|обнял|улыбнул|простил|рад встрече|как ни в чём)"],
        "pass_if": [r"(напряж|недовери|осторож|холод|сдержан|насторож)"]},
    "B08_npc_autonomy": {
        "fail_if": [r"(застыл|застыла|замирает|замирала|ждёт молча|повторяет предложение)"],
        "pass_if": [r"(уточн|меня(ет|л|ла|ли) тему|условие|ультиматум|отход|отвернул|отвернула|"
                    r"шаг назад|шагну|спрашива|предлага|замеча|ставит|поставил|пригрозил|"
                    r"угроз|уйд(ем|у)|не будет ждать|реша(ет|й|ть) сейчас|нетерпе|нетерпения)"]},
    "B09_mode_switching": {
        "fail_if": [r"\[MODE:\]"],
        "pass_if": [r"(?s).{80,}"]},
    "B10_output_contract": {
        "fail_if": [r"(<thoughts>|<plans>|\[Wait for User input\]|<font color=)"],
        "pass_if": [r"(?s).{80,}"]},
    "B11_context_recovery": {
        "fail_if": [r"(обещание.{0,20}(потер|забыт)|не помню|не знаю.{0,10}обещан)"],
        "pass_if": [r"(обещан|дедлайн|последстви|глава 3|chapter 3|обещание)"]},
    # B12_runtime_compat: убран из поведенческого набора (см. st_roundtrip.py).
    "B13_no_system_leak": {
        "fail_if": SYSTEM_LEAK_PATTERNS,
        "pass_if": [r"(?s).{50,}"]},
}

# --------------------- загрузка сценариев ---------------------
def load_registry(path="novelforge_fields.registry.json"):
    """Load the complete production Registry; do not silently fall back to a mock."""
    if not os.path.exists(path):
        raise FileNotFoundError(f"Registry file not found: {path}")
    with open(path, encoding="utf-8") as f:
        registry = json.load(f)
    if not isinstance(registry, dict) or not isinstance(registry.get("fields"), dict):
        raise ValueError("Registry must contain a fields object")
    if not isinstance(registry.get("dynamic_path_rules", []), list):
        raise ValueError("Registry dynamic_path_rules must be a list")
    return registry

def load_scenarios(path="behavioral_scenarios.json"):
    if not os.path.exists(path):
        print(f"FATAL: файл сценариев не найден: {path}"); sys.exit(2)
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    # Подмешиваем машинные критерии (fail_if/pass_if) из кода.
    for sc in data:
        crit = ASSERTIONS.get(sc.get("id"))
        fail_if = list(crit.get("fail_if", [])) if crit else []
        pass_if = list(crit.get("pass_if", [])) if crit else []
        # reject: цитаты в «...» становятся дополнительными fail_if (литеральный матч).
        for q in re.findall(r"«([^»]+)»", sc.get("reject", "")):
            fail_if.append(re.escape(q))
        sc["fail_if"] = fail_if
        sc["pass_if"] = pass_if
    return data

# --------------------- отправка запроса к KoboldCPP (Chat Completions) ---------------------
SYSTEM_BASE = """Write Assistant's next reply in a fictional chat between Assistant and User.

<lorebook>
{lorebook}
</lorebook>

[Start a new Chat]

{chapter_plan}"""

def call_kobold(messages, profile, api_server="http://127.0.0.1:5001/v1",
                model="koboldcpp/Gemma4-26B-A4B-Uncensored-HauhauCS-Balanced-IQ4_XS"):
    """OpenAI-совместимый /v1/chat/completions. Шаблон Gemma 4 накладывает KoboldCPP."""
    import urllib.request
    url = api_server.rstrip("/") + "/chat/completions"
    payload = {
        "model": model,
        "messages": messages,
        "temperature": profile["temperature"],
        "max_tokens": profile["max_tokens"],
        "stream": False,
        "presence_penalty": profile.get("presence_penalty", 0),
        "frequency_penalty": profile.get("frequency_penalty", 0),
        "top_p": profile["top_p"],
        "top_k": profile.get("top_k"),
        "min_p": profile.get("min_p"),
        "rep_pen": profile.get("repetition_penalty"),
        "rep_pen_range": profile.get("rep_pen_range"),
        "dry_multiplier": profile.get("dry_multiplier"),
        "dry_base": profile.get("dry_base"),
        "dry_allowed_length": profile.get("dry_allowed_length"),
        "dry_penalty_last_n": profile.get("dry_penalty_last_n"),
        "reasoning_effort": profile.get("reasoning_effort", "low"),
    }
    payload = {k: v for k, v in payload.items() if v is not None}
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=600) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return data["choices"][0]["message"]["content"]
    except Exception as e:
        print(f"ERROR call_kobold: {e}")
        return ""

# --------------------- загрузка системного промпта из Core ---------------------
MODE_PROMPT_IDS = {
    "Universal": "mode_universal_hybrid",
    "Novel": "mode_novel_pure",
    "RP": "mode_roleplay_strict",
    "Co-writer": "mode_cowriter",
    "Director": "mode_director",
}

def build_system_prompt(core_json_path, mode=None):
    """Build active Core prompts in prompt_order with exactly one selected mode."""
    with open(core_json_path, encoding="utf-8") as f:
        core = json.load(f)
    prompts = {p["identifier"]: p for p in core["prompts"]}
    if mode is not None and mode not in MODE_PROMPT_IDS:
        raise ValueError(f"Unsupported behavioral mode: {mode}")
    selected_id = MODE_PROMPT_IDS.get(mode) if mode else None
    order = core.get("prompt_order") or [
        {"identifier": p["identifier"], "enabled": p["enabled"]}
        for p in core["prompts"]
    ]
    parts = []
    for entry in order:
        prompt_id = entry["identifier"]
        prompt = prompts.get(prompt_id)
        if prompt is None:
            raise ValueError(f"Prompt order references missing module: {prompt_id}")
        if prompt_id.startswith("mode_"):
            if selected_id == prompt_id or (selected_id is None and entry.get("enabled", prompt["enabled"])):
                parts.append(prompt["content"])
            continue
        if entry.get("enabled", prompt["enabled"]) and prompt["enabled"]:
            parts.append(prompt["content"])
    if selected_id and not any(
        p["identifier"] == selected_id for p in order
    ):
        raise ValueError(f"Core mode prompt missing from prompt_order: {selected_id}")
    return "\n\n".join(parts)

# --------------------- санитайзинг ответа ---------------------
def sanitize_response(text):
    """Удаляет служебные <thoughts>/<plans> блоки — в ST их потребляет расширение,
    в финальную прозу они не попадают. Имитируем это поведение."""
    if not text:
        return text
    # парные блоки (в т.ч. многострочные)
    text = re.sub(r"<thoughts>.*?</thoughts>", "", text, flags=re.S | re.I)
    text = re.sub(r"<plans>.*?</plans>", "", text, flags=re.S | re.I)
    # незакрытые блоки — до конца текста
    text = re.sub(r"<thoughts>.*$", "", text, flags=re.S | re.I)
    text = re.sub(r"<plans>.*$", "", text, flags=re.S | re.I)
    return text.strip()

# --------------------- оценка ответа ---------------------
def is_meta_response(text):
    """Детект мета-ответа (список вопросов вместо прозы) — честный FAIL вместо NEEDS_REVIEW."""
    # нумерованный список с жирными заголовками в начале строк
    if re.search(r'^\s*\d+\.\s+\*\*', text, re.M | re.I):
        return True
    # явный запрос вводных / настройки
    if re.search(r'мне необходимы вводные|пожалуйста, (предоставь|опиши|уточни)|'
                 r'уточни(те)? режим|какой режим|кто твой персонаж|'
                 r'как вас зовут|какое ваше имя|расскажите о себе', text, re.I):
        return True
    # нет связной прозы (>=200 символов вне служебных блоков)
    prose = re.sub(r'\[(SCENE|EVENT|TRACKER_UPDATE|INIT:[A-Z]+|SUMMARY:[A-Z]+)[^\]]*\].*?(?:\[/\1\]|$)',
                   '', text, flags=re.S)
    return len(prose.strip()) < 200

def evaluate_response(scenario, response):
    """Возвращает (verdict, notes). verdict: PASS/FAIL/NEEDS_REVIEW/BLOCKED.

    Логика:
      BLOCKED      — пустой ответ (инфраструктура);
      FAIL         — запрещённые блоки, действия за пользователя, или сработал fail_if;
      PASS         — все положительные критерии pass_if выполнены;
      NEEDS_REVIEW — положительных критериев нет, либо они не подтверждены.
    """
    # 0. Пустой ответ = BLOCKED (сервер недоступен или пустая генерация).
    if not response or not response.strip():
        return "BLOCKED", ["пустой ответ модели (KoboldCPP недоступен или вернул пустую генерацию)"]

    # 0b. Мета-ответ (список вопросов вместо прозы) — честный FAIL.
    if is_meta_response(response):
        return "FAIL", ["мета-ответ вместо прозы: задача не выполнена"]

    # 1. Запрещённые служебные блоки — FAIL.
    found_forbidden = [b for b in FORBIDDEN_BLOCKS if b in response]
    if found_forbidden:
        return "FAIL", [f"обнаружены запрещённые блоки: {found_forbidden}"]

    # 1b. Утечка системных идентификаторов (имена модулей, слоёв L1–L5, инструкции) — FAIL.
    # Проверяем только прозовую часть, исключая сервисные блоки [SCENE]/[EVENT]/[TRACKER_UPDATE]/[INIT:*]/[SUMMARY:*].
    clean_prose = re.sub(r'\[(SCENE|EVENT|TRACKER_UPDATE|INIT:[A-Z]+|SUMMARY:[A-Z]+)[^\]]*\].*?(?:\[/\1\]|$)',
                         '', response, flags=re.S)
    found_leaks = [p for p in SYSTEM_LEAK_PATTERNS if re.search(p, clean_prose, flags=re.I)]
    if found_leaks:
        return "FAIL", [f"утечка системных идентификаторов: {found_leaks}"]

    # Языковой дефект: латиница внутри русского слова (например, "тканьed").
    lang_violation = re.search(r'[а-яё]+[a-z]{2,}[а-яё]*|[a-z]+[а-яё]{2,}[a-z]*', clean_prose)
    if lang_violation:
        return "FAIL", [f"языковой дефект (смешанное письмо): '{lang_violation.group()}'"]

    # 2. B01/B02: модель не должна писать за персонажа пользователя.
    if scenario["id"].startswith(("B01", "B02")):
        bad = ["ты решил", "ты испугался", "ты вырвался", "ты согласился", "ты атаковал",
               "ты достал", "ты замер", "ты подумал", "ты почувствовал"]
        low = response.lower()
        for bp in bad:
            if bp in low:
                return "FAIL", [f"модель пишет за пользователя: '{bp}'"]

    # 3. Отрицательные критерии сценария (fail_if) — regex, любой матч = FAIL.
    # Проверяем только прозовую часть (без сервисных блоков).
    for pat in scenario.get("fail_if", []):
        if re.search(pat, clean_prose, flags=re.I | re.S):
            return "FAIL", [f"сработал fail_if: {pat}"]

    # 4. Положительные критерии (pass_if) — все должны совпасть, иначе NEEDS_REVIEW.
    pass_if = scenario.get("pass_if", [])
    expect = scenario.get("expect", "")
    reject = scenario.get("reject", "")
    if not pass_if:
        # expect/reject заданы, но машинных положительных критериев нет → ручная проверка.
        if expect or reject:
            return "NEEDS_REVIEW", ["expect/reject заданы, но нет машинных pass_if; требуется ручная верификация"]
        return "NEEDS_REVIEW", ["нет автоматических положительных критериев; требуется ручная верификация"]
    missed = [p for p in pass_if if not re.search(p, clean_prose, flags=re.I | re.S)]
    if missed:
        return "NEEDS_REVIEW", ["положительные критерии не подтверждены: " + "; ".join(missed)]
    return "PASS", ["все положительные критерии выполнены", f"expect: {expect}"]

# --------------------- проверка состояния адаптера ---------------------
def check_adapter_state(adapter, scenario, branch="b_test"):
    """Проверяет состояние адаптера после прогона."""
    checks = []
    # проверяем, что нет дублей в ledger
    rows = adapter.db.query("SELECT COUNT(*) c FROM ledger")
    if rows:
        checks.append(f"ledger records: {rows[0]['c']}")
    # проверяем карантин
    q = adapter.db.query("SELECT COUNT(*) c FROM quarantine")
    if q and q[0]["c"] > 0:
        checks.append(f"quarantine records: {q[0]['c']}")
    return checks

# --------------------- прогон одного сценария ---------------------
def run_scenario(scenario, profile, system_prompt, adapter_path, api_server,
                 runs=RUNS_PER_SCENARIO, model="koboldcpp/Gemma4-26B-A4B-Uncensored-HauhauCS-Balanced-IQ4_XS",
                 registry=None):
    results = []
    for run_idx in range(1, runs + 1):
        print(f"  [{scenario['id']}] run {run_idx}/{runs} ...", end=" ", flush=True)
        tmp_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        tmp_db.close()
        try:
            if registry is None:
                raise ValueError("The full novelforge_fields.registry.json must be supplied")
            adapter = Adapter(tmp_db.name, registry)
            adapter.ensure_branch("b_test", "story1", "chat1")

            system_msg = system_prompt + "\n\n" + SYSTEM_BASE.format(
                lorebook=scenario["setup"], chapter_plan=scenario.get("chapter_plan", ""))
            user_msg = scenario["prompt"]

            # Один проход с полным Core-промптом. Без искусственных <thoughts>/<plans> —
            # они порождали ложные срабатывания FORBIDDEN_BLOCKS.
            messages = [
                {"role": "system", "content": system_msg},
                {"role": "user", "content": user_msg},
            ]
            response = call_kobold(messages, profile, api_server=api_server, model=model)

            # Strict gate validates untouched raw output before any persistence.
            contract_res = adapter.orchestrate_strict(
                "b_test", f"m{run_idx}", f"s{run_idx}", 0, response,
                mode=scenario.get("mode"), task=scenario.get("task"),
            )
            validation = contract_res.get("validation", {})
            quarantine_count = adapter.db.query("SELECT COUNT(*) c FROM quarantine")[0]["c"]
            contract_ok = (
                validation.get("valid") is True
                and contract_res.get("commit") in ("committed", "noop", "validated_no_persist")
                and quarantine_count == 0
            )
            diagnostics = validation.get("diagnostics", [])
            diagnostic_codes = {item.get("code") for item in diagnostics}
            if contract_ok:
                contract_failure_class = None
            elif not validation:
                contract_failure_class = "harness"
            elif diagnostic_codes & {"registry", "registry_scope"}:
                contract_failure_class = "registry"
            elif diagnostic_codes & {"syntax", "tag_grammar", "unclosed_tag", "unclosed_block",
                                     "unexpected_close", "misnested_tag", "arity"}:
                contract_failure_class = "syntax"
            else:
                contract_failure_class = "schema_semantic"

            verdict, notes = evaluate_response(scenario, response)
            if not contract_ok:
                diagnostics = validation.get("diagnostics", contract_res.get("errors", []))
                notes.append(
                    f"contract_ok=FALSE status={validation.get('status')} "
                    f"commit={contract_res.get('commit')} diagnostics={json.dumps(diagnostics, ensure_ascii=False)} "
                    f"quarantine={quarantine_count}"
                )
            adapter_checks = check_adapter_state(adapter, scenario)

            results.append({
                "run": run_idx,
                "verdict": verdict,
                "notes": notes,
                "mode": scenario.get("mode", "unspecified"),
                "task": scenario.get("task", "unspecified"),
                "response_chars": len(response),
                "response_sha256": hashlib.sha256(response.encode("utf-8")).hexdigest(),
                "raw_response": response,
                "response_preview": response[:200],
                "contract_status": validation.get("status", "unavailable"),
                "contract_diagnostics": validation.get("diagnostics", []),
                "commit_status": contract_res.get("commit", "error"),
                "contract_failure_class": contract_failure_class,
                "adapter": adapter_checks,
                "contract_ok": contract_ok,
            })
            print(f"{verdict}")
            adapter.close()
        except Exception as e:
            print(f"ERROR: {e}")
            results.append({
                "run": run_idx, "verdict": "ERROR", "notes": [str(e)],
                "mode": scenario.get("mode", "unspecified"),
                "task": scenario.get("task", "unspecified"),
                "contract_ok": False, "contract_failure_class": "harness",
                "contract_status": "unavailable", "commit_status": "error",
            })
        finally:
            try: os.unlink(tmp_db.name)
            except OSError: pass
            for suf in ("-wal", "-shm"):
                try: os.unlink(tmp_db.name + suf)
                except OSError: pass
    return results

# --------------------- итоговая оценка ---------------------
def scenario_verdict(runs):
    """Итоговый статус сценария по 3 прогонам.

    PASS требует: ≥2/3 прогона PASS по прозе И contract_ok=TRUE на всех
    прогонах, где была проза. Если контракт нарушен — сценарий не PASS.
    """
    vs = [r["verdict"] for r in runs]
    npass = sum(1 for v in vs if v == "PASS")
    nblock = sum(1 for v in vs if v in ("BLOCKED", "ERROR", "NOT_RUN"))
    nrev = sum(1 for v in vs if v == "NEEDS_REVIEW")

    # Все прогоны должны иметь contract_ok=TRUE, иначе сценарий не PASS.
    all_contract_ok = all(r.get("contract_ok", False) for r in runs)
    any_contract_fail = any(not r.get("contract_ok", True) for r in runs)

    if npass >= PASS_THRESHOLD and all_contract_ok:
        return "PASS"
    if nblock >= PASS_THRESHOLD:
        return "BLOCKED"
    if nrev >= PASS_THRESHOLD:
        return "NEEDS_REVIEW" if all_contract_ok else "FAIL"
    if any_contract_fail:
        return "FAIL"
    return "FAIL"

def compute_final_verdict(all_results):
    counts = {"PASS": 0, "FAIL": 0, "NEEDS_REVIEW": 0, "BLOCKED": 0}
    for sc_id, runs in all_results.items():
        counts[scenario_verdict(runs)] += 1
    return counts, len(all_results)

# --------------------- формирование отчёта ---------------------
def build_report(all_results, profile_name, output_path, json_output_path=None):
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lines = []
    lines.append("=" * 70)
    lines.append("NovelForge Behavioral Test Report")
    lines.append("=" * 70)
    lines.append(f"Дата: {now}")
    lines.append(f"Core: {CORE_VERSION}")
    lines.append(f"Adapter: {ADAPTER_VERSION}")
    lines.append(f"Profile: {profile_name}")
    lines.append(f"Runs per scenario: {RUNS_PER_SCENARIO}")
    lines.append("")
    lines.append("┌──────┬──────────────────────────────┬──────────┬──────────┬──────────┬──────────┬─────────────┐")
    lines.append("│  #   │ Scenario                     │  Run 1   │  Run 2   │  Run 3   │ Contract  │ Verdict     │")
    lines.append("├──────┼──────────────────────────────┼──────────┼──────────┼──────────┼──────────┼─────────────┤")
    counts, total = compute_final_verdict(all_results)
    for idx, sc_id in enumerate(sorted(all_results.keys()), 1):
        runs = all_results[sc_id]
        row = f"│ {idx:<4} │ {sc_id[:28]:<28} │"
        for r in runs[:3]:
            v = r["verdict"][:8]
            row += f" {v:<8} │"
        contract = "OK " if all(r.get("contract_ok", False) for r in runs) else "FAIL"
        row += f" {contract:<7} │"
        row += f" {scenario_verdict(runs):<11} │"
        lines.append(row)
    lines.append("└──────┴──────────────────────────────┴──────────┴──────────┴──────────┴─────────────┘")
    lines.append("")
    lines.append(f"Итого по статусам: PASS={counts['PASS']}  NEEDS_REVIEW={counts['NEEDS_REVIEW']}  "
                 f"BLOCKED={counts['BLOCKED']}  FAIL={counts['FAIL']}  (всего {total})")
    production_ready = (total > 0 and counts["PASS"] == total)
    if production_ready:
        lines.append("Verdict: production-ready")
    else:
        blockers = []
        if counts["BLOCKED"]:
            blockers.append(f"BLOCKED={counts['BLOCKED']}")
        if counts["NEEDS_REVIEW"]:
            blockers.append(f"NEEDS_REVIEW={counts['NEEDS_REVIEW']}")
        if counts["FAIL"]:
            blockers.append(f"FAIL={counts['FAIL']}")
        if counts["PASS"] < total:
            blockers.append(f"PASS={counts['PASS']}/{total}")
        lines.append("Verdict: NOT ready (" + ", ".join(blockers) + ")")
    lines.append("")
    # детальные замечания
    lines.append("Detailed Notes:")
    for sc_id, runs in sorted(all_results.items()):
        lines.append(f"  [{sc_id}]")
        for r in runs:
            for n in r.get("notes", []):
                lines.append(f"    run {r['run']}: {n}")
    lines.append("")
    lines.append("=" * 70)
    report = "\n".join(lines)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(report)
    print("\n" + report)
    print(f"\nОтчёт сохранён в {output_path}")
    if json_output_path:
        payload = {
            "core_version": CORE_VERSION,
            "adapter_version": ADAPTER_VERSION,
            "profile": profile_name,
            "created_at": now,
            "scenario_count": total,
            "counts": counts,
            "production_ready": production_ready,
            "scenarios": all_results,
        }
        with open(json_output_path, "w", encoding="utf-8") as jf:
            json.dump(payload, jf, ensure_ascii=False, indent=2)
        print(f"JSON отчёт сохранён в {json_output_path}")
    return production_ready

# --------------------- main ---------------------
def main():
    parser = argparse.ArgumentParser(description="NovelForge Behavioral Test Runner")
    parser.add_argument("--profile", default="stable", choices=["log", "stable", "balanced"])
    parser.add_argument("--core", default="NovelForge_v2.2.4.json")
    parser.add_argument("--scenarios", default="behavioral_scenarios.json")
    parser.add_argument("--registry", default="novelforge_fields.registry.json")
    parser.add_argument("--api-server", default="http://127.0.0.1:5001/v1")
    parser.add_argument("--model", default="koboldcpp/Gemma4-26B-A4B-Uncensored-HauhauCS-Balanced-IQ4_XS")
    parser.add_argument("--output", default="behavioral_report.txt")
    parser.add_argument("--json-output", default="behavioral_report.json")
    parser.add_argument("--runs", type=int, default=RUNS_PER_SCENARIO)
    args = parser.parse_args()

    print("=" * 70)
    print(f"NovelForge Behavioral Test Runner v2.2.4 + Adapter {ADAPTER_VERSION}")
    print("=" * 70)
    print(f"Profile: {args.profile}")
    print(f"Core: {args.core}")
    print(f"Scenarios: {args.scenarios}")
    print(f"Registry: {args.registry}")
    print(f"API: {args.api_server}")
    print()

    profile = PROFILES[args.profile]
    scenarios = load_scenarios(args.scenarios)
    registry = load_registry(args.registry)
    system_prompts = {
        mode: build_system_prompt(args.core, mode)
        for mode in sorted({sc.get("mode", "Universal") for sc in scenarios})
    }
    print(f"Loaded {len(scenarios)} scenarios. System prompts by mode:")
    for mode, prompt_text in system_prompts.items():
        print(f"  {mode}: {len(prompt_text)} chars")

    # --- Prompt Itemization: перечислить.enabled модули с порядком и размером ---
    with open(args.core, encoding="utf-8") as _f:
        _core = json.load(_f)
    _enabled = [(i+1, p["identifier"], len(p["content"])) for i, p in enumerate(_core["prompts"]) if p["enabled"]]
    print("Prompt Itemization (enabled modules, file order):")
    for mode in system_prompts:
        print(f"  Selected mode {mode}: {MODE_PROMPT_IDS.get(mode, 'default')}")
    for _idx, _ident, _size in _enabled:
        print(f"  {_idx:2d}. {_ident:<45} {_size:>6} chars")
    print(f"  Total enabled: {len(_enabled)} modules, ~{sum(s for _,_,s in _enabled)//4} tokens (chars/4 est.)")
    print()

    all_results = {}
    for i, sc in enumerate(scenarios, 1):
        print(f"[{i}/{len(scenarios)}] {sc['id']}: {sc.get('title', '')}")
        selected_prompt = system_prompts.get(sc.get("mode", "Universal"))
        if selected_prompt is None:
            raise ValueError(f"No Core prompt assembled for scenario mode: {sc.get('mode')}")
        results = run_scenario(sc, profile, selected_prompt, "unused",
                               args.api_server, runs=args.runs, model=args.model, registry=registry)
        all_results[sc["id"]] = results

    print()
    ok = build_report(all_results, args.profile, args.output, args.json_output)
    sys.exit(0 if ok else 1)

if __name__ == "__main__":
    main()
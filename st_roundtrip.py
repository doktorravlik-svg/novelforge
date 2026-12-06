"""
Round-trip ST: импортируй ПРЕСЕТ NovelForge_v2.2.4.json в SillyTavern
(Advanced Formatting → Preset → Export), затем экспортируй ЭТОТ ЖЕ пресет
обратно как exported.json. Скрипт сравнит критичные поля.

Жёсткий гейт: идентификаторы, порядок prompt_order, содержимое модулей.
NOTE (не ошибка): enabled-флаги — SillyTavern при импорте/экспорте может
сбрасывать enabled:false обратно в true (известное ограничение ST).
"""
import json, sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
with open(BASE_DIR / "NovelForge_v2.2.4.json", encoding="utf-8") as fh:
    orig = json.load(fh)
with open(BASE_DIR / "exported.json", encoding="utf-8") as fh:
    exp = json.load(fh)

def ids_of(preset):
    return [p["identifier"] for p in preset["prompts"]]

def enabled_map(preset):
    return {p["identifier"]: p["enabled"] for p in preset["prompts"]}

def order_ids(preset):
    return [o["identifier"] for o in preset["prompt_order"]]

if "prompts" not in exp:
    print("ROUND-TRIP FAIL: exported.json не содержит 'prompts'.")
    print("  Это экспорт sampler-настроек (temp/top_p/...), а не пресета.")
    sys.exit(1)

errs = []
if ids_of(orig) != ids_of(exp):
    errs.append("prompts: набор/порядок identifiers разошёлся")
if order_ids(orig) != order_ids(exp):
    errs.append("prompt_order: набор/порядок identifiers разошёлся")

orig_content = {p["identifier"]: p["content"] for p in orig["prompts"]}
exp_content = {p["identifier"]: p["content"] for p in exp["prompts"]}
for k, v in orig_content.items():
    if exp_content.get(k) != v:
        errs.append(f"content разошёлся: {k}")

# enabled-флаги — отдельно, как NOTE.
oe, ee = enabled_map(orig), enabled_map(exp)
flag_diffs = [k for k in oe if oe.get(k) != ee.get(k)]
if flag_diffs:
    print("NOTE: enabled-флаги изменены ST при round-trip (ожидаемо для ST):")
    for k in flag_diffs:
        print(f"  - {k}: orig={oe.get(k)} exp={ee.get(k)}")

if "novelforge_meta" in exp:
    if exp["novelforge_meta"] != orig.get("novelforge_meta"):
        errs.append("novelforge_meta изменился (ST может его не сохранять)")
else:
    print("NOTE: ST не сохранил novelforge_meta — это ожидаемо для кастомных метаданных.")

if errs:
    print("ROUND-TRIP FAIL:"); [print("  -", e) for e in errs]; sys.exit(1)
else:
    print("ROUND-TRIP OK: структура (identifiers/order/content) идентична.")
    sys.exit(0)
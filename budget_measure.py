"""
Измерение бюджета активных инструкций NovelForge v2.2.4.
Требует: pip install transformers sentencepiece protobuf
Стратегия: PreTrainedTokenizerFast (обходит сломанный lazy AutoTokenizer в transformers 5.x),
затем raw tokenizers, затем символьная оценка с флагом ESTIMATE.
Кандидаты: --tokenizer <id> | NOVELFORGE_TOKENIZER | google/gemma-4-26b-it | google/gemma-2-9b-it | google/gemma-2-2b-it
"""
import argparse
import json, sys, os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description="Измерение бюджета активных инструкций NovelForge.")
parser.add_argument("--tokenizer", help="ID токенизатора (например google/gemma-4-26b-it)")
args = parser.parse_args()
with open(BASE_DIR / "NovelForge_v2.2.4.json", encoding="utf-8") as fh:
    preset = json.load(fh)
active = [p for p in preset["prompts"] if p["enabled"]]

candidates = []
if args.tokenizer:
    candidates.append(args.tokenizer)
if os.environ.get("NOVELFORGE_TOKENIZER"):
    candidates.append(os.environ["NOVELFORGE_TOKENIZER"])
candidates += ["google/gemma-4-26B-A4B-it", "google/gemma-2-9b-it", "google/gemma-2-2b-it"]

def try_load():
    # 1) PreTrainedTokenizerFast — не использует сломанный lazy-путь AutoTokenizer.
    try:
        from transformers import PreTrainedTokenizerFast
        for cid in candidates:
            try:
                tok = PreTrainedTokenizerFast.from_pretrained(cid)
                return (lambda s, t=tok: len(t.encode(s, add_special_tokens=False))), f"REAL PreTrainedTokenizerFast ({cid})"
            except Exception as e:
                last = e
    except Exception as e:
        last = e
    # 2) raw tokenizers (independent of transformers lazy imports)
    try:
        from tokenizers import Tokenizer
        for cid in candidates:
            try:
                tok = Tokenizer.from_pretrained(cid)
                return (lambda s, t=tok: len(t.encode(s).ids)), f"REAL tokenizers ({cid})"
            except Exception as e:
                last = e
    except Exception as e:
        last = e
    return None, last

count, mode = try_load()
if count is None:
    print("WARNING: реальный токенизатор недоступен:", mode)
    print("         Использую символьную оценку (RU ~4 симв/токен) — это ПРИКИДКА.")
    def count(s): return round(len(s) / 4)
    mode = "ESTIMATE (chars/4)"

total = 0
print(f"\n{'Module':<45} {'tokens':>8}")
print("-" * 55)
for p in active:
    n = count(p["content"])
    total += n
    print(f"{p['identifier']:<45} {n:>8}")
print("-" * 55)
print(f"{'TOTAL ACTIVE':<45} {total:>8}   ({mode})")
print()

if total > 6000:
    print("WARNING: активный бюджет выше 6k токенов — риск перегрузки MoE.")
    print("         Компенсация: отключить engine_theme_consistency и engine_chapter_structure.")
    sys.exit(1)
print("OK: бюджет в пределах нормы.")
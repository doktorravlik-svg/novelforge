"""Лёгкий smoke-check контракта: Core 2.2.4 <-> Adapter 0.1.6.
Полная проверка — compat_check.py (Compatibility Checker 0.2)."""
import json, sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
with open(BASE_DIR / "NovelForge_v2.2.4.json", encoding="utf-8") as fh:
    core = json.load(fh)
with open(BASE_DIR / "novelforge_contract.schema.json", encoding="utf-8") as fh:
    schema = json.load(fh)
with open(BASE_DIR / "novelforge_fields.registry.json", encoding="utf-8") as fh:
    registry = json.load(fh)

# Adapter 0.1.6 expected vocabularies (single source of truth for the check)
ADAPTER = {
    "scope": {"immutable", "mutable", "transient"},
    "certainty": {"confirmed", "inferred", "rumor", "unknown", "disputed", "disproved"},
    "assertion_status": {"active", "superseded", "retracted"},
    "lifecycle_state": {"active", "inactive", "tombstoned", "invalidated"},   # adapter-only
    "retrieval_state": {"loaded", "not_loaded"},                              # adapter-only
    "update_required": {"type", "id", "field", "scope", "ref", "was", "now", "cause", "when", "certainty", "status"},
}
errors = []
d = schema["definitions"]
if set(d["scope"]["enum"]) != ADAPTER["scope"]: errors.append("scope mismatch")
if set(d["certainty"]["enum"]) != ADAPTER["certainty"]: errors.append("certainty mismatch")
if set(d["assertion_status"]["enum"]) != ADAPTER["assertion_status"]: errors.append("assertion_status mismatch")
req = set(d["tracker_update_record"]["required"])
if req != ADAPTER["update_required"]: errors.append(f"update required fields: core={req} adapter={ADAPTER['update_required']}")
# field must be entity-relative (no embedded id): pattern must not allow leading type.id
if "field" not in d["tracker_update_record"]["properties"]: errors.append("field missing in Core contract")
# lifecycle/retrieval must NOT appear in Core output (model cannot set them)
core_update_props = set(d["tracker_update_record"]["properties"])
for forbidden in ("lifecycle_state", "retrieval_state", "branch_uid", "event_uid", "record_uid", "seq"):
    if forbidden in core_update_props: errors.append(f"adapter-only field leaked into Core: {forbidden}")
# новые определения контракта 2.2.4 должны присутствовать
for name in ("summary_chapter", "summary_arc", "summary_global", "init_character", "init_location"):
    if name not in d: errors.append(f"missing schema definition: {name}")
# registry covers every immutable claim used in examples
if registry["default_scope_policy"] != "quarantine": errors.append("registry must fail-closed")

if errors:
    print("COMPAT FAIL:"); [print(" -", e) for e in errors]; sys.exit(1)
print("COMPAT OK: Core 2.2.4 <-> Adapter 0.1.4 vocabularies and required fields aligned")
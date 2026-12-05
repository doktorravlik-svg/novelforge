"""NovelForge Compatibility Checker 0.2.
Проверяет соответствие Core 2.2.4 <-> Adapter 0.1.5 <-> Schema <-> Registry <-> SQL.
Запуск: python compat_check.py  (exit 0 = совместимо)."""
import json, os, re, sys, tempfile, importlib.util

HERE = os.path.dirname(os.path.abspath(__file__))
CORE_FILE = os.path.join(HERE, "NovelForge_v2.2.4.json")
SCHEMA_FILE = os.path.join(HERE, "novelforge_contract.schema.json")
REGISTRY_FILE = os.path.join(HERE, "novelforge_fields.registry.json")
SQL_FILE = os.path.join(HERE, "novelforge_adapter.sql")
ADAPTER_FILE = os.path.join(HERE, "novelforge_adapter0.1.4.py")

results = []
def check(name, cond):
    results.append((name, bool(cond)))

def load_adapter():
    spec = importlib.util.spec_from_file_location("nf_adapter013", ADAPTER_FILE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

def main():
    core = json.load(open(CORE_FILE, encoding="utf-8"))
    schema = json.load(open(SCHEMA_FILE, encoding="utf-8"))
    registry = json.load(open(REGISTRY_FILE, encoding="utf-8"))
    sql = open(SQL_FILE, encoding="utf-8").read()
    ad = load_adapter()

    # --- Core version ---
    check("core version == 2.2.4", core.get("version") == "2.2.4")

    prompts = {m["identifier"]: m for m in core.get("prompts", [])}
    tuc = prompts.get("tracker_update_contract", {}).get("content", "")
    mc = prompts.get("memory_compression", {}).get("content", "")
    tel = prompts.get("tracker_event_log", {}).get("content", "")

    # --- tracker_update_contract ---
    check("tuc has normative '---'", "---" in tuc and "ONLY normative separator" in tuc)
    check("tuc known_by is array", "known_by: array" in tuc)
    check("tuc links is array", "links: array" in tuc)
    check("tuc secret requires known_by", "non-empty known_by array" in tuc)

    # --- memory_compression ---
    check("last_event_id numeric normative",
          "last_event_id is ALWAYS the numeric seq" in mc and "never a string event_uid" in mc)
    check("summary arc grammar", "[SUMMARY:ARC|" in mc)
    check("summary global grammar", "[SUMMARY:GLOBAL|" in mc)

    # --- event actors array ---
    check("event actors documented as array/list",
          ("array" in tel) or ("comma-separated list" in tel))

    # --- schema vocabularies vs adapter ---
    d = schema["definitions"]
    check("schema scope == adapter", set(d["scope"]["enum"]) == ad.SCOPE)
    check("schema certainty == adapter", set(d["certainty"]["enum"]) == ad.CERTAINTY)
    check("schema assertion == adapter", set(d["assertion_status"]["enum"]) == ad.ASSERTION)
    check("schema required == adapter",
          set(d["tracker_update_record"]["required"]) == set(ad.REQUIRED_UPDATE))

    # --- schema arrays ---
    props = d["tracker_update_record"]["properties"]
    check("schema links is array", props.get("links", {}).get("type") == "array")
    check("schema known_by is array", props.get("known_by", {}).get("type") == "array")
    check("schema event.actors is array", d["event"]["properties"]["actors"]["type"] == "array")
    secret_rule = [r for r in d["tracker_update_record"]["allOf"]
                   if r.get("if", {}).get("properties", {}).get("type", {}).get("const") == "secret"]
    check("schema secret requires known_by",
          bool(secret_rule) and "known_by" in secret_rule[0]["then"]["required"])

    # --- summary/init schema definitions ---
    check("schema summary_arc defined", "summary_arc" in d)
    check("schema summary_global defined", "summary_global" in d)
    check("schema init_character defined", "init_character" in d)
    check("schema init_location defined", "init_location" in d)
    check("schema last_event_id integer",
          d["summary_chapter"]["properties"]["last_event_id"]["type"] == "integer"
          and d["summary_arc"]["properties"]["last_event_id"]["type"] == "integer"
          and d["summary_global"]["properties"]["last_event_id"]["type"] == "integer")

    # --- registry ---
    check("registry fail-closed", registry.get("default_scope_policy") == "quarantine")
    check("registry field scopes valid",
          all(v in ad.SCOPE for v in registry.get("fields", {}).values()))
    check("registry dynamic rules valid",
          all(r.get("scope") in ad.SCOPE for r in registry.get("dynamic_path_rules", [])))

    # --- parser <-> schema arrays ---
    pr = ad.parse_message(
        "[TRACKER_UPDATE]\ntype: secret\nid: s1\nfield: known_by\nscope: mutable\n"
        "ref: E0001\nwas: \nnow: x\ncause: c\nwhen: Day 1, 10:00\ncertainty: confirmed\n"
        "status: active\nsource: src\nreveal_condition: rc\nknown_by: [chr_a, chr_b]\n"
        "links: [chr_1, chr_2]\n[/TRACKER_UPDATE]")
    ok_parse = (not pr.errors) and len(pr.updates) == 1
    rec0 = pr.updates[0] if pr.updates else {}
    known = ad.parse_known(rec0.get("known_by"))
    check("parser keeps known_by array", ok_parse and isinstance(known, list) and len(known) == 2)
    check("parser keeps links array text", rec0.get("links", "").startswith("["))
    ev = ad.parse_message("[EVENT|E0001|Day 1, 10:00|chr_a,chr_b|act|out|cons|P1]")
    check("parser event actors array", bool(ev.events) and ev.events[0]["actors"] == ["chr_a", "chr_b"])

    # --- adapter events table + resolution ---
    f = tempfile.NamedTemporaryFile(suffix=".db", delete=False); f.close()
    a = ad.Adapter(f.name, registry)
    try:
        a.ensure_branch("b1", "s", "c")
        tables = {r["name"] for r in a.db.query("SELECT name FROM sqlite_master WHERE type='table'")}
        check("adapter events table", "events" in tables)
        m = a.ingest_events("b1", [{"seq": 1, "when": "Day 1, 10:00", "actors": "a",
                                    "action": "x", "outcome": "y", "consequence": "z", "priority": "P2"}], "m0")
        check("adapter resolves E#->event_uid", a.resolve_ref("b1", "E0001") == m[1])
        ver = a.db.query("SELECT value FROM meta WHERE key='schema_version'")[0]["value"]
        check("adapter schema_version set", ver == ad.SCHEMA_VERSION)
    finally:
        a.close(); os.unlink(f.name)

    # --- SQL schema: tables, constraints, init_cards and 0.1.5 provenance ---
    for t in ("meta","branches","messages","entities","events","ledger",
              "record_deps","wal","quarantine","summaries","init_cards","scene_state","message_revisions"):
        check("sql table %s" % t, re.search(r"CREATE TABLE IF NOT EXISTS %s\b" % t, sql) is not None)
    check("sql ledger unique idempotency",
          "UNIQUE (branch_uid, idempotency_key)" in sql)
    check("sql events unique seq", "UNIQUE (branch_uid, seq)" in sql)
    check("sql source provenance", all(x in sql for x in ("source_swipe_uid", "source_revision", "source_state_version")))
    check("sql revision registry", "CREATE TABLE IF NOT EXISTS message_revisions" in sql)
    check("sql summaries last_event_id not null",
          "last_event_id INTEGER NOT NULL" in sql)

    # --- prompt_order & requires ---
    po = {e["identifier"]: e.get("enabled") for e in core.get("prompt_order", [])}
    check("prompt_order present", len(po) > 0)
    check("prompt_order has tracker_update_contract", "tracker_update_contract" in po)
    req = core.get("requires") or core.get("novelforge_meta", {}).get("requires", {})
    check("requires tracker_update_contract->core_output_contract",
          "core_output_contract" in req.get("tracker_update_contract", []))

    passed = sum(1 for _, ok in results if ok)
    for name, ok in results:
        print(("PASS " if ok else "FAIL ") + name)
    print("\n%d/%d — Compatibility Checker 0.2 (Core 2.2.4 <-> Adapter 0.1.5)" % (passed, len(results)))
    return passed == len(results)

if __name__ == "__main__":
    sys.exit(0 if main() else 1)
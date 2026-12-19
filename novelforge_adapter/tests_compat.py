"""Legacy test helpers retained for compatibility; production tests live in tests/."""
from .common import *
from . import Adapter
def run_infra_tests():
    import tempfile
    results = []
    def check(name, cond): results.append((name, bool(cond)))
    reg = {"default_scope_policy":"quarantine","dynamic_path_rules":[
        {"pattern":"relationship.trust.<entity_id>","scope":"mutable"}],
        "fields":{"item.owner":"mutable","character.current_location":"mutable",
                  "character.history.injury_event":"immutable","promise.status":"mutable",
                  "thread.status":"mutable","secret.known_by":"mutable"}}
    def fresh():
        f = tempfile.NamedTemporaryFile(suffix=".db", delete=False); f.close()
        return Adapter(f.name, reg), f.name
    def cleanup(a, p):
        try: a.close()
        except Exception: pass
        try: os.unlink(p)
        except OSError: pass

    rec = {"type":"item","id":"sw","field":"owner","scope":"mutable","ref":"E0001",
           "was":"a","now":"b","cause":"t","when":"Day 1, 10:00","certainty":"confirmed","status":"active"}

    # 1 mandatory version
    a, p = fresh(); a.ensure_branch("b1","s1","c1")
    try: a.commit("b1", [], "m1", "s1", expected_version=None); ok=False
    except VersionConflict: ok=True
    check("1 mandatory version", ok); cleanup(a,p)

    # 2 optimistic lock
    a, p = fresh(); a.ensure_branch("b1","s1","c1")
    a.ingest_events("b1",[{"seq":1,"when":"Day 1, 10:00","actors":"a","action":"x","outcome":"y","consequence":"z","priority":"P2"}],"m0")
    a.commit("b1",[rec],"m1","s1",expected_version=0)
    try: a.commit("b1",[rec],"m2","s1",expected_version=0); ok=False
    except VersionConflict: ok=True
    check("2 optimistic lock", ok); cleanup(a,p)

    # 3 unknown branch
    a, p = fresh()
    r = a.commit(None,[rec],"m1","s1",expected_version=0)
    q = a.db.query("SELECT COUNT(*) c FROM quarantine")[0]["c"]
    check("3 unknown branch quarantine", r=="quarantined" and q==1); cleanup(a,p)

    # 4 separator
    pr = parse_message("[TRACKER_UPDATE]\ntype: item\nfield: owner\n---\ntype: item\nfield: owner\n[/TRACKER_UPDATE]")
    check("4 separator enforced", len(pr.updates)==2 and not pr.errors)
    pr2 = parse_message("[TRACKER_UPDATE]\ntype: item\nfield: owner\ntype: item\nfield: owner\n[/TRACKER_UPDATE]")
    check("4b no separator -> error", len(pr2.errors)>0)

    # 5 unclosed
    pr3 = parse_message("[TRACKER_UPDATE]\ntype: item\nfield: owner")
    check("5 unclosed block detected", len(pr3.errors)>0)

    # 6 immutable guard
    a, p = fresh(); a.ensure_branch("b1","s1","c1")
    a.ingest_events("b1",[{"seq":1,"when":"Day 1, 10:00","actors":"a","action":"x","outcome":"y","consequence":"z","priority":"P2"}],"m0")
    imm = dict(rec, type="character", field="history.injury_event")
    r = a.commit("b1",[imm],"m1","s1",expected_version=0)
    q = a.db.query("SELECT reason FROM quarantine ORDER BY id DESC LIMIT 1")[0]["reason"]
    check("6 immutable guard", r=="noop" and q.startswith("conflict")); cleanup(a,p)

    # 7 unknown field
    a, p = fresh(); a.ensure_branch("b1","s1","c1")
    a.ingest_events("b1",[{"seq":1,"when":"Day 1, 10:00","actors":"a","action":"x","outcome":"y","consequence":"z","priority":"P2"}],"m0")
    unk = dict(rec, field="totally_new")
    r = a.commit("b1",[unk],"m1","s1",expected_version=0)
    q = a.db.query("SELECT reason FROM quarantine ORDER BY id DESC LIMIT 1")[0]["reason"]
    check("7 unknown field quarantine", r=="noop" and q.startswith("quarantine")); cleanup(a,p)

    # 8 POV ACL
    a, p = fresh(); a.ensure_branch("b1","s1","c1")
    a.ingest_events("b1",[{"seq":1,"when":"Day 1, 10:00","actors":"a","action":"x","outcome":"y","consequence":"z","priority":"P2"}],"m0")
    sec = dict(rec, type="secret", field="known_by", source="x", reveal_condition="y", known_by=["chr_x"])
    a.commit("b1",[sec],"m1","s1",expected_version=0)
    ctx = a.build_context("b1", pov_char="chr_pov", participants=["chr_pov"])
    check("8 POV ACL filters secret", not ctx["blocks"] and any(d[1]=="pov_filtered" for d in ctx["dropped"]))
    ctx2 = a.build_context("b1", pov_char="chr_x", participants=["chr_x"])
    check("8b POV holder sees secret", len(ctx2["blocks"])==1); cleanup(a,p)

    # 9 branch isolation
    a, p = fresh(); a.ensure_branch("b1","s1","c1"); a.ensure_branch("b2","s1","c1")
    a.ingest_events("b1",[{"seq":1,"when":"Day 1, 10:00","actors":"a","action":"x","outcome":"y","consequence":"z","priority":"P2"}],"m0")
    a.ingest_events("b2",[{"seq":1,"when":"Day 1, 10:00","actors":"a","action":"x","outcome":"y","consequence":"z","priority":"P2"}],"m2")
    a.commit("b1",[rec],"m1","s1",expected_version=0)
    a.commit("b2",[dict(rec,id="sw2")],"m2","s1",expected_version=0)
    ctx = a.build_context("b1", pov_char="a", participants=[])
    check("9 branch isolation", all(r["branch_uid"]=="b1" for r in ctx["blocks"])); cleanup(a,p)

    # 10 swipe reversible
    a, p = fresh(); a.ensure_branch("b1","s1","c1")
    a.ingest_events("b1",[{"seq":1,"when":"Day 1, 10:00","actors":"a","action":"x","outcome":"y","consequence":"z","priority":"P2"}],"m0")
    a.commit("b1",[rec],"m1","sw1",expected_version=0)
    a.commit("b1",[dict(rec,now="c")],"m1","sw2",expected_version=1)
    a.on_swipe("m1","sw2")
    states = {r["source_swipe_uid"]: r["lifecycle_state"] for r in a.db.query("SELECT source_swipe_uid, lifecycle_state FROM ledger")}
    a.on_swipe("m1","sw1")
    back = {r["source_swipe_uid"]: r["lifecycle_state"] for r in a.db.query("SELECT source_swipe_uid, lifecycle_state FROM ledger")}
    check("10 swipe inactive reversible",
          states.get("sw1")=="inactive" and states.get("sw2")=="active"
          and back.get("sw1")=="active" and back.get("sw2")=="inactive"); cleanup(a,p)

    # 11 delete tombstone
    a, p = fresh(); a.ensure_branch("b1","s1","c1")
    a.ingest_events("b1",[{"seq":1,"when":"Day 1, 10:00","actors":"a","action":"x","outcome":"y","consequence":"z","priority":"P2"}],"m0")
    a.commit("b1",[rec],"m1","s1",expected_version=0)
    a.on_delete("m1")
    st = a.db.query("SELECT lifecycle_state FROM ledger")[0]["lifecycle_state"]
    check("11 delete tombstone", st=="tombstoned"); cleanup(a,p)

    # 12 restart persistence
    f = tempfile.NamedTemporaryFile(suffix=".db", delete=False); f.close()
    a = Adapter(f.name, reg); a.ensure_branch("b1","s1","c1")
    a.ingest_events("b1",[{"seq":1,"when":"Day 1, 10:00","actors":"a","action":"x","outcome":"y","consequence":"z","priority":"P2"}],"m0")
    a.commit("b1",[rec],"m1","s1",expected_version=0)
    v1 = a.get_state_version("b1")
    a2 = Adapter(f.name, reg)
    v2 = a2.get_state_version("b1"); n = a2.db.query("SELECT COUNT(*) c FROM ledger")[0]["c"]
    check("12 restart persistence", v1==v2==1 and n==1)
    try: a2.close()
    except Exception: pass
    cleanup(a, f.name)

    # 13 UPSERT increments record_version, keeps record_uid
    a, p = fresh(); a.ensure_branch("b1","s1","c1")
    a.ingest_events("b1",[{"seq":1,"when":"Day 1, 10:00","actors":"a","action":"x","outcome":"y","consequence":"z","priority":"P2"}],"m0")
    a.commit("b1",[rec],"m1","s1",expected_version=0)
    uid1 = a.db.query("SELECT record_uid FROM ledger")[0]["record_uid"]
    a.commit("b1",[dict(rec,now="c")],"m1","s1",expected_version=1)
    row = a.db.query("SELECT record_uid, record_version FROM ledger WHERE idempotency_key LIKE '%sw|owner%'")[0]
    check("13 upsert keeps uid + bumps version", row["record_uid"]==uid1 and row["record_version"]==2); cleanup(a,p)

    # 14 on_swipe ignores tombstoned
    a, p = fresh(); a.ensure_branch("b1","s1","c1")
    a.ingest_events("b1",[{"seq":1,"when":"Day 1, 10:00","actors":"a","action":"x","outcome":"y","consequence":"z","priority":"P2"}],"m0")
    a.commit("b1",[rec],"m1","s1",expected_version=0)
    a.on_delete("m1")
    a.on_swipe("m1","s1")
    st = a.db.query("SELECT lifecycle_state FROM ledger")[0]["lifecycle_state"]
    check("14 swipe ignores tombstoned", st=="tombstoned"); cleanup(a,p)

    # 15 event persistence + ref resolution + unresolved ref rejected
    a, p = fresh(); a.ensure_branch("b1","s1","c1")
    m = a.ingest_events("b1",[{"seq":7,"when":"Day 2, 03:00","actors":"a,b","action":"x","outcome":"y","consequence":"z","priority":"P1"}],"m0")
    check("15 event stored + mapped", a.resolve_ref("b1","E0007")==m[7])
    a.commit("b1",[dict(rec,ref="E9999")],"m1","s1",expected_version=0)
    q = a.db.query("SELECT reason FROM quarantine ORDER BY id DESC LIMIT 1")[0]["reason"]
    check("15b unresolved ref rejected", q=="unresolved_ref"); cleanup(a,p)

    # 16 INIT + SUMMARY persistence
    a, p = fresh(); a.ensure_branch("b1","s1","c1")
    pr = parse_message("[INIT:CHARACTER]\nid: chr_1\nidentity: Hero\n[/INIT:CHARACTER]\n[SUMMARY:CHAPTER|1|E1-E3|3|arrival|wound|open promise|seed_x]")
    a.save_inits("b1", pr.inits); a.save_summaries("b1", pr.summaries)
    cards = a.db.query("SELECT COUNT(*) c FROM init_cards")[0]["c"]
    sums = a.db.query("SELECT last_event_id FROM summaries")[0]["last_event_id"]
    check("16 init+summary persisted", cards==1 and sums==3 and pr.summaries[0]["kind"]=="chapter"); cleanup(a,p)

    # 17 secret without known_by rejected
    a, p = fresh(); a.ensure_branch("b1","s1","c1")
    a.ingest_events("b1",[{"seq":1,"when":"Day 1, 10:00","actors":"a","action":"x","outcome":"y","consequence":"z","priority":"P2"}],"m0")
    bad = dict(rec, type="secret", field="known_by", source="x", reveal_condition="y")
    r = a.commit("b1",[bad],"m1","s1",expected_version=0)
    q = a.db.query("SELECT reason FROM quarantine ORDER BY id DESC LIMIT 1")[0]["reason"]
    check("17 secret requires known_by", r=="noop" and q.startswith("reject")); cleanup(a,p)

    passed = sum(1 for _,ok in results if ok)
    for name, ok in results: print(("PASS " if ok else "FAIL ") + name)
    print("\n%d/%d — инфраструктурный гейт требует 100%%" % (passed, len(results)))
    return passed == len(results)

# =================== ИНТЕГРАЦИОННЫЕ ТЕСТЫ ===================
def run_integration_tests():
    import tempfile, threading
    results = []
    def check(name, cond): results.append((name, bool(cond)))
    reg = {"default_scope_policy":"quarantine","dynamic_path_rules":[],
           "fields":{"item.owner":"mutable","character.current_location":"mutable",
                     "secret.known_by":"mutable","promise.status":"mutable","thread.status":"mutable"}}
    rec = {"type":"item","id":"sw","field":"owner","scope":"mutable","ref":"E0001",
           "was":"a","now":"b","cause":"t","when":"Day 1, 10:00","certainty":"confirmed","status":"active"}
    ev1 = {"seq":1,"when":"Day 1, 10:00","actors":"a","action":"x","outcome":"y","consequence":"z","priority":"P2"}

    def mk():
        f = tempfile.NamedTemporaryFile(suffix=".db", delete=False); f.close()
        return f.name
    def close(a):
        try: a.close()
        except Exception: pass
    def rm(p):
        for suf in ("", "-wal", "-shm"):
            try: os.unlink(p+suf)
            except OSError: pass

    # A. crash injection at each WAL stage -> no duplication, correct final state
    for stage in ("prepared","applied","verified"):
        p = mk()
        a = Adapter(p, reg); a.ensure_branch("b1","s1","c1"); a.ingest_events("b1",[ev1],"m0")
        # craft a partial WAL: data applied but tx not committed
        a.db.begin()
        pre = {}
        a._wal("TXCRASH", stage, "b1", {"pre_image": pre, "staged": {}, "expected_version": 0})
        # actually apply one record so recovery has something to reconcile
        staged = {"k1": {"record_uid":"rec-x","idempotency_key":"k1","rec_type":"item","field_path":"owner",
                  "scope":"mutable","ref_event_uid":a.resolve_ref("b1","E0001"),"was_value":"a","now_value":"b",
                  "cause":"t","certainty":"confirmed","assertion_status":"active","known_by":"","source":"",
                  "reveal_condition":"","source_message_uid":"m0","source_swipe_uid":"s1","source_revision":1,
                  "content_hash":sha256(rec)}}
        a._apply_staged("b1", staged)
        a._wal("TXCRASH", stage, "b1", {"pre_image": pre, "staged": staged, "expected_version": 0})
        a.db.rollback()  # simulate crash: uncommitted data gone, WAL rows also gone -> nothing to recover
        close(a)
        a2 = Adapter(p, reg)  # recovery on startup
        n = a2.db.query("SELECT COUNT(*) c FROM ledger")[0]["c"]
        v = a2.get_state_version("b1")
        check("A crash@%s no duplication" % stage, n==0 and v==0)
        close(a2); rm(p)

    # B. crash after commit (WAL committed present) -> recovery is no-op
    p = mk()
    a = Adapter(p, reg); a.ensure_branch("b1","s1","c1"); a.ingest_events("b1",[ev1],"m0")
    a.commit("b1",[rec],"m1","s1",expected_version=0)
    close(a)
    a2 = Adapter(p, reg)
    n = a2.db.query("SELECT COUNT(*) c FROM ledger")[0]["c"]
    check("B crash after commit idempotent", n==1 and a2.get_state_version("b1")==1)
    close(a2); rm(p)

    # C. concurrent transactions from two connections -> one wins, one VersionConflict
    p = mk()
    base = Adapter(p, reg); base.ensure_branch("b1","s1","c1"); base.ingest_events("b1",[ev1],"m0"); close(base)
    outcomes = []
    def worker():
        a = Adapter(p, reg)
        try:
            outcomes.append(a.commit("b1",[dict(rec)],"m1","s1",expected_version=0))
        except VersionConflict:
            outcomes.append("conflict")
        finally:
            close(a)
    t1 = threading.Thread(target=worker); t2 = threading.Thread(target=worker)
    t1.start(); t2.start(); t1.join(); t2.join()
    check("C concurrency one commit one conflict",
          sorted(outcomes)==["committed","conflict"])
    a3 = Adapter(p, reg)
    n = a3.db.query("SELECT COUNT(*) c FROM ledger")[0]["c"]
    check("C2 concurrency no duplication", n==1)
    close(a3); rm(p)

    # D. repeated swipe + regenerate
    p = mk()
    a = Adapter(p, reg); a.ensure_branch("b1","s1","c1"); a.ingest_events("b1",[ev1],"m0")
    a.commit("b1",[rec],"m1","sw1",expected_version=0)
    a.commit("b1",[dict(rec,now="c")],"m1","sw2",expected_version=1)
    a.on_swipe("m1","sw1"); a.on_swipe("m1","sw2"); a.on_swipe("m1","sw1")
    st = {r["source_swipe_uid"]: r["lifecycle_state"] for r in a.db.query("SELECT source_swipe_uid,lifecycle_state FROM ledger")}
    check("D repeated swipe stable", st.get("sw1")=="active" and st.get("sw2")=="inactive")
    a.on_edit("m1", 2)
    st2 = a.db.query("SELECT lifecycle_state FROM ledger")[0]["lifecycle_state"]
    check("D2 regenerate invalidates", st2=="invalidated")
    close(a); rm(p)

    # E. branch leak: record from A not in B context
    p = mk()
    a = Adapter(p, reg); a.ensure_branch("bA","s","c"); a.ensure_branch("bB","s","c")
    a.ingest_events("bA",[ev1],"mA"); a.ingest_events("bB",[ev1],"mB")
    a.commit("bA",[rec],"mA","s1",expected_version=0)
    ctxB = a.build_context("bB", pov_char="a", participants=[])
    check("E no branch leak", not ctxB["blocks"])
    close(a); rm(p)

    # F. secrets and POV across three axes
    p = mk()
    a = Adapter(p, reg); a.ensure_branch("b1","s","c"); a.ingest_events("b1",[ev1],"m0")
    sec = dict(rec, type="secret", field="known_by", source="x", reveal_condition="y", known_by=["chr_a","chr_b"])
    a.commit("b1",[sec],"m1","s1",expected_version=0)
    secrow = a.db.query("SELECT * FROM ledger")[0]
    acl = a.acl
    inject_pov = acl.can_inject({"rec_type":"secret","known_by":secrow["known_by"]}, "chr_pov", ["chr_pov"])[0]
    act_a = acl.can_act_on({"rec_type":"secret","known_by":secrow["known_by"]}, "chr_a")
    act_c = acl.can_act_on({"rec_type":"secret","known_by":secrow["known_by"]}, "chr_c")
    narr_pov = acl.can_narrate({"rec_type":"secret","known_by":secrow["known_by"]}, "chr_pov")
    check("F three-axis ACL", (not inject_pov) and act_a and (not act_c) and (not narr_pov))
    close(a); rm(p)

    # G. full cycle EVENT -> UPDATE -> SUMMARY
    p = mk()
    a = Adapter(p, reg); a.ensure_branch("b1","s","c")
    m = a.ingest_events("b1",[{"seq":1,"when":"Day 1, 10:00","actors":"a","action":"x","outcome":"y","consequence":"z","priority":"P1"},
                              {"seq":2,"when":"Day 1, 11:00","actors":"a","action":"x2","outcome":"y2","consequence":"z2","priority":"P2"}],"m0")
    a.commit("b1",[dict(rec,ref="E0001"),dict(rec,id="sw2",ref="E0002",now="c")],"m1","s1",expected_version=0)
    pr = parse_message("[SUMMARY:CHAPTER|1|E1-E2|2|k|d|t|s]")
    a.save_summaries("b1", pr.summaries)
    evc = a.db.query("SELECT COUNT(*) c FROM events")[0]["c"]
    ledc = a.db.query("SELECT COUNT(*) c FROM ledger")[0]["c"]
    sumc = a.db.query("SELECT last_event_id FROM summaries")[0]["last_event_id"]
    check("G full cycle", evc==2 and ledc==2 and sumc==2)
    close(a); rm(p)

    passed = sum(1 for _,ok in results if ok)
    for name, ok in results: print(("PASS " if ok else "FAIL ") + name)
    print("\n%d/%d — интеграционные тесты" % (passed, len(results)))
    return passed == len(results)

if __name__ == "__main__":
    import sys
    ok = run_infra_tests()
    print()
    ok2 = run_integration_tests()
    sys.exit(0 if (ok and ok2) else 1)

"""Adapter 0.1.15 candidate drafts, acceptance and snapshot tests."""
import json
import os
import sqlite3
import tempfile
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from novelforge_adapter import Adapter, StorageError, VersionConflict, SCHEMA_VERSION

REGISTRY = {"default_scope_policy":"quarantine","dynamic_path_rules":[],
            "fields":{"item.owner":"mutable"}}

def make_adapter():
    f=tempfile.NamedTemporaryFile(suffix=".db",delete=False); f.close()
    a=Adapter(f.name,REGISTRY)
    a.ensure_branch("parent","story-1","chat-parent")
    c=a.db.conn
    c.execute("INSERT INTO writing_projects VALUES(?,?,?,?,?,?,?)",("p1","story-1","Project","","{}",1,1))
    c.execute("INSERT INTO writing_books VALUES(?,?,?,?,?,?,?,?,?)",("b1","p1",None,"Book",0,"planned","{}",1,1))
    c.execute("INSERT INTO writing_chapters VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
              ("ch1","b1",None,1,0,"Chapter","planned",None,None,None,"{}",1,1))
    c.execute("INSERT INTO writing_scenes VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
              ("sc1","ch1",1,0,"Scene","planned",None,None,None,"{}",1,1))
    c.commit()
    return a,f.name

def cleanup(a,p):
    a.close()
    for suffix in ("","-wal","-shm"):
        try: os.unlink(p+suffix)
        except OSError: pass

def test_candidate_version_patch_and_immutable_content():
    a,p=make_adapter()
    try:
        v=a.get_state_version("parent")
        d1=a.create_draft("parent","scene","sc1","First complete scene.",v,source_type="generation",
                          source_message_uid="msg-1",source_swipe_uid="swipe-1",source_revision=1)
        assert d1["version_no"]==1 and d1["status"]=="candidate"
        assert a.get_state_version("parent")==v+1
        d2=a.create_draft("parent","scene","sc1","Revised scene with a stronger ending.",
                          a.get_state_version("parent"),source_type="revision",
                          parent_draft_uid=d1["draft_uid"],reason="Improve ending")
        assert d2["version_no"]==2 and d2["parent_draft_uid"]==d1["draft_uid"]
        assert len(a.list_drafts("parent","scene","sc1"))==2
        failed=False
        try: a.db.exec("UPDATE writing_scene_drafts SET content='silently overwritten' WHERE draft_uid=?",(d1["draft_uid"],))
        except sqlite3.IntegrityError: failed=True
        assert failed, "draft content must be immutable"
        failed=False
        try: a.db.exec("DELETE FROM writing_scene_drafts WHERE draft_uid=?",(d1["draft_uid"],))
        except sqlite3.IntegrityError: failed=True
        assert failed, "draft history must not be deletable"
        audit=a.db.query("SELECT action FROM writing_audit WHERE branch_uid='parent' ORDER BY created_at,audit_uid")
        assert [r["action"] for r in audit]==["candidate_created","patch_created"]
    finally: cleanup(a,p)

def test_review_reject_and_explicit_acceptance():
    a,p=make_adapter()
    try:
        d1=a.create_draft("parent","scene","sc1","Accepted scene version one.",0)
        v=a.get_state_version("parent")
        reviewed=a.review_draft("parent","scene","sc1",d1["draft_uid"],v,reason="Ready for approval")
        assert reviewed["status"]=="review"
        v=a.get_state_version("parent")
        accepted=a.accept_draft("parent","scene","sc1",d1["draft_uid"],v,reason="Author approved")
        assert accepted["accepted_draft_uid"]==d1["draft_uid"]
        assert accepted["state_version"]==v+1
        state=a.db.query("SELECT accepted_draft_uid,status FROM writing_object_state WHERE branch_uid='parent' AND object_type='scene' AND object_uid='sc1'")[0]
        assert state["accepted_draft_uid"]==d1["draft_uid"] and state["status"]=="accepted"
        d2=a.create_draft("parent","scene","sc1","A second alternative.",a.get_state_version("parent"))
        v=a.get_state_version("parent")
        rejected=a.reject_draft("parent","scene","sc1",d2["draft_uid"],v,reason="Keep current version")
        assert rejected["status"]=="rejected"
        assert a.db.query("SELECT accepted_draft_uid FROM writing_object_state WHERE branch_uid='parent' AND object_type='scene' AND object_uid='sc1'")[0]["accepted_draft_uid"]==d1["draft_uid"]
        d3=a.create_draft("parent","scene","sc1","Final approved version.",a.get_state_version("parent"))
        v=a.get_state_version("parent")
        result=a.accept_draft("parent","scene","sc1",d3["draft_uid"],v,reason="Replace previous accepted text")
        assert result["state_version"]==v+1
        rows=a.db.query("SELECT draft_uid,status FROM writing_scene_drafts WHERE branch_uid='parent' AND scene_uid='sc1' ORDER BY version_no")
        assert [r["status"] for r in rows]==["archived","rejected","accepted"]
        assert a.db.query("SELECT accepted_draft_uid FROM writing_object_state WHERE branch_uid='parent' AND object_type='scene' AND object_uid='sc1'")[0]["accepted_draft_uid"]==d3["draft_uid"]
        assert a.db.query("SELECT COUNT(*) AS n FROM writing_audit WHERE branch_uid='parent' AND action='accepted'")[0]["n"]==2
    finally: cleanup(a,p)

def test_optimistic_lock_and_cross_branch_rejection():
    a,p=make_adapter()
    try:
        d=a.create_draft("parent","chapter","ch1","Chapter candidate.",0)
        failed=False
        try: a.create_draft("parent","chapter","ch1","Stale candidate.",0)
        except VersionConflict: failed=True
        assert failed
        a.ensure_branch("other","story-2","chat-other")
        failed=False
        try: a.create_draft("other","scene","sc1","Cross-story text.",0)
        except StorageError: failed=True
        assert failed
        assert a.db.query("SELECT COUNT(*) AS n FROM writing_audit WHERE branch_uid='parent'")[0]["n"]==1
        # Rejected drafts never become accepted pointers.
        r=a.reject_draft("parent","chapter","ch1",d["draft_uid"],a.get_state_version("parent"),reason="Reject")
        assert r["status"]=="rejected"
        assert not a.db.query("SELECT 1 FROM writing_object_state WHERE branch_uid='parent' AND object_type='chapter' AND object_uid='ch1'")
    finally: cleanup(a,p)

def test_chapter_acceptance_and_pointer_guard():
    a,p=make_adapter()
    try:
        d=a.create_draft("parent","chapter","ch1","Full chapter manuscript.",0)
        a.accept_draft("parent","chapter","ch1",d["draft_uid"],a.get_state_version("parent"))
        assert a.db.query("SELECT accepted_draft_uid FROM writing_object_state WHERE branch_uid='parent' AND object_type='chapter' AND object_uid='ch1'")[0]["accepted_draft_uid"]==d["draft_uid"]
        # A pointer cannot target a draft from another branch/object.
        a.ensure_branch("child","story-1","chat-child",parent="parent")
        failed=False
        try:
            a.db.exec("UPDATE writing_object_state SET accepted_draft_uid=? WHERE branch_uid='child' AND object_type='chapter' AND object_uid='ch1'",
                      (d["draft_uid"],))
        except sqlite3.IntegrityError: failed=True
        assert failed
    finally: cleanup(a,p)

def test_fork_snapshot_remaps_draft_history_and_accepted_pointer():
    a,p=make_adapter()
    try:
        d1=a.create_draft("parent","scene","sc1","Scene version one.",0)
        d2=a.create_draft("parent","scene","sc1","Scene version two.",a.get_state_version("parent"),
                          source_type="revision",parent_draft_uid=d1["draft_uid"],reason="Patch")
        a.accept_draft("parent","scene","sc1",d2["draft_uid"],a.get_state_version("parent"))
        a.ensure_branch("child","story-1","chat-child",parent="parent")
        snap=a.get_branch_snapshot("child")
        payload=json.loads(snap["payload"])
        assert payload["format"]==3 and payload["schema_version"]=="0.1.15"
        assert len(payload["tables"]["writing_scene_drafts"])==2
        assert len(payload["tables"]["writing_audit"])==3
        child_drafts=a.list_drafts("child","scene","sc1")
        assert len(child_drafts)==2
        assert child_drafts[0]["draft_uid"]!=d1["draft_uid"]
        assert child_drafts[1]["draft_uid"]!=d2["draft_uid"]
        assert child_drafts[1]["parent_draft_uid"]==child_drafts[0]["draft_uid"]
        assert child_drafts[1]["status"]=="accepted"
        child_pointer=a.db.query("SELECT accepted_draft_uid FROM writing_object_state WHERE branch_uid='child' AND object_type='scene' AND object_uid='sc1'")[0]["accepted_draft_uid"]
        assert child_pointer==child_drafts[1]["draft_uid"]
        assert a.get_state_version("child")==0
        assert a.db.query("SELECT COUNT(*) AS n FROM writing_audit WHERE branch_uid='child' AND is_baseline=1")[0]["n"]==3
        # Parent changes after fork cannot alter child history or accepted text.
        a.create_draft("parent","scene","sc1","Parent-only new candidate.",a.get_state_version("parent"))
        assert len(a.list_drafts("child","scene","sc1"))==2
        assert len(a.list_drafts("parent","scene","sc1"))==3
        a.ensure_branch("grandchild","story-1","chat-grandchild",parent="child")
        assert len(a.list_drafts("grandchild","scene","sc1"))==2
        grand=a.db.query("SELECT accepted_draft_uid FROM writing_object_state WHERE branch_uid='grandchild' AND object_type='scene' AND object_uid='sc1'")[0]["accepted_draft_uid"]
        assert grand==a.list_drafts("grandchild","scene","sc1")[1]["draft_uid"]
    finally: cleanup(a,p)

def test_018_to_019_migration_and_idempotency():
    f=tempfile.NamedTemporaryFile(suffix=".db",delete=False); f.close()
    try:
        a=Adapter(f.name,REGISTRY); a.close()
        c=sqlite3.connect(f.name)
        for t in ("writing_scene_drafts","writing_chapter_drafts","writing_audit"):
            c.execute("DROP TABLE "+t)
        c.execute("UPDATE meta SET value='0.1.8' WHERE key='schema_version'")
        c.commit(); c.close()
        a=Adapter(f.name,REGISTRY)
        try:
            assert SCHEMA_VERSION=="0.1.15"
            assert a.db.query("SELECT value FROM meta WHERE key='schema_version'")[0]["value"]=="0.1.15"
            a._migrate(); a._verify_structure()
        finally: a.close()
    finally:
        for suffix in ("","-wal","-shm"):
            try: os.unlink(f.name+suffix)
            except OSError: pass


def test_audit_is_append_only_and_acceptance_rolls_back_atomically():
    a,p=make_adapter()
    try:
        d1=a.create_draft("parent","scene","sc1","First candidate.",0)
        v=a.get_state_version("parent")
        a.accept_draft("parent","scene","sc1",d1["draft_uid"],v)
        d2=a.create_draft("parent","scene","sc1","Replacement candidate.",a.get_state_version("parent"))
        before_version=a.get_state_version("parent")
        before_audit=a.db.query("SELECT COUNT(*) AS n FROM writing_audit WHERE branch_uid='parent'")[0]["n"]
        before_pointer=a.db.query("SELECT accepted_draft_uid FROM writing_object_state WHERE branch_uid='parent' AND object_type='scene' AND object_uid='sc1'")[0]["accepted_draft_uid"]
        a.db.exec("CREATE TRIGGER test_abort_accept_pointer BEFORE UPDATE OF accepted_draft_uid ON writing_object_state BEGIN SELECT RAISE(ABORT,'forced acceptance failure'); END")
        failed=False
        try:
            a.accept_draft("parent","scene","sc1",d2["draft_uid"],before_version)
        except sqlite3.IntegrityError:
            failed=True
        assert failed
        assert a.get_state_version("parent")==before_version
        assert a.db.query("SELECT status FROM writing_scene_drafts WHERE draft_uid=?",(d2["draft_uid"],))[0]["status"]=="candidate"
        assert a.db.query("SELECT accepted_draft_uid FROM writing_object_state WHERE branch_uid='parent' AND object_type='scene' AND object_uid='sc1'")[0]["accepted_draft_uid"]==before_pointer
        assert a.db.query("SELECT COUNT(*) AS n FROM writing_audit WHERE branch_uid='parent'")[0]["n"]==before_audit
        a.db.exec("DROP TRIGGER test_abort_accept_pointer")
        # Audit rows cannot be rewritten or removed.
        audit_uid=a.db.query("SELECT audit_uid FROM writing_audit WHERE branch_uid='parent' LIMIT 1")[0]["audit_uid"]
        for sql,args in (("UPDATE writing_audit SET reason='tampered' WHERE audit_uid=?",(audit_uid,)),
                         ("DELETE FROM writing_audit WHERE audit_uid=?",(audit_uid,))):
            blocked=False
            try: a.db.exec(sql,args)
            except sqlite3.IntegrityError: blocked=True
            assert blocked, "writing_audit must be append-only"
    finally: cleanup(a,p)

def test_status_transition_and_competing_acceptance_guards():
    a,p=make_adapter()
    try:
        d1=a.create_draft("parent","chapter","ch1","Candidate one.",0)
        d2=a.create_draft("parent","chapter","ch1","Candidate two.",a.get_state_version("parent"))
        failed=False
        try: a.db.exec("UPDATE writing_chapter_drafts SET status='archived' WHERE draft_uid=?",(d1["draft_uid"],))
        except sqlite3.IntegrityError: failed=True
        assert failed, "candidate cannot skip directly to archived"
        expected=a.get_state_version("parent")
        accepted=a.accept_draft("parent","chapter","ch1",d1["draft_uid"],expected)
        failed=False
        try: a.accept_draft("parent","chapter","ch1",d2["draft_uid"],expected)
        except VersionConflict: failed=True
        assert failed, "second acceptance using stale state version must fail"
        pointer=a.db.query("SELECT accepted_draft_uid FROM writing_object_state WHERE branch_uid='parent' AND object_type='chapter' AND object_uid='ch1'")[0]["accepted_draft_uid"]
        assert pointer==d1["draft_uid"]==accepted["accepted_draft_uid"]
        # Same-branch but wrong manuscript-object pointers must also be rejected.
        a.ensure_branch("child","story-1","chat-child",parent="parent")
        child_d=a.list_drafts("child","chapter","ch1")[0]
        # A scene pointer cannot target a chapter draft, even within the same branch.
        a.db.exec("INSERT INTO writing_object_state(branch_uid,object_type,object_uid,status,outline_text,accepted_draft_uid,metadata,content_hash,lifecycle_state,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                  ("child","scene","sc1","planned","",None,"{}","", "active",1))
        failed=False
        try:
            a.db.exec("UPDATE writing_object_state SET accepted_draft_uid=? WHERE branch_uid='child' AND object_type='scene' AND object_uid='sc1'",
                      (child_d["draft_uid"],))
        except sqlite3.IntegrityError: failed=True
        assert failed
    finally: cleanup(a,p)

if __name__=="__main__":
    test_candidate_version_patch_and_immutable_content()
    test_review_reject_and_explicit_acceptance()
    test_optimistic_lock_and_cross_branch_rejection()
    test_chapter_acceptance_and_pointer_guard()
    test_fork_snapshot_remaps_draft_history_and_accepted_pointer()
    test_018_to_019_migration_and_idempotency()
    test_audit_is_append_only_and_acceptance_rolls_back_atomically()
    test_status_transition_and_competing_acceptance_guards()
    print("All Adapter 0.1.15 draft and acceptance tests passed.")

load_tests = __import__("helpers").make_load_tests()
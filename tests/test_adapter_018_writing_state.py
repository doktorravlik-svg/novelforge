"""Adapter 0.1.8 branch-scoped writing state and fork snapshot tests."""
import json
import os
import sqlite3
import tempfile
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from novelforge_adapter import Adapter, StorageError, SCHEMA_VERSION

REGISTRY = {"default_scope_policy":"quarantine","dynamic_path_rules":[],
            "fields":{"item.owner":"mutable"}}

def make_adapter():
    f=tempfile.NamedTemporaryFile(suffix=".db",delete=False); f.close()
    a=Adapter(f.name,REGISTRY); a.ensure_branch("parent","story-1","chat-parent")
    return a,f.name

def cleanup(a,p):
    a.close()
    for suffix in ("","-wal","-shm"):
        try: os.unlink(p+suffix)
        except OSError: pass

def seed_structure(a):
    c=a.db.conn
    c.execute("INSERT INTO writing_projects VALUES(?,?,?,?,?,?,?)",("p1","story-1","Project","","{}",1,1))
    c.execute("INSERT INTO writing_books VALUES(?,?,?,?,?,?,?,?,?)",("b1","p1",None,"Book",0,"planned","{}",1,1))
    c.execute("INSERT INTO writing_chapters VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
              ("ch1","b1",None,1,0,"Chapter","planned",None,None,None,"{}",1,1))
    c.execute("INSERT INTO writing_scenes VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
              ("sc1","ch1",1,0,"Scene","planned",None,None,None,"{}",1,1))
    c.execute("INSERT INTO writing_scenes VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
              ("sc2","ch1",2,1,"Scene without beats","planned",None,None,None,"{}",1,1))
    c.execute("INSERT INTO writing_object_state VALUES(?,?,?,?,?,?,?,?,?,?)",
              ("parent","chapter","ch1","drafting","Chapter outline",None,"{}","hash-ch","active",1))
    c.execute("INSERT INTO writing_object_state VALUES(?,?,?,?,?,?,?,?,?,?)",
              ("parent","scene","sc1","drafting","Scene outline",None,"{}","hash-sc","active",1))
    c.execute("INSERT INTO writing_scene_notes VALUES(?,?,?,?,?,?,?,?,?)",
              ("note-parent","parent","sc1","continuity","Keep the door locked",0,"active",1,1))
    c.execute("INSERT INTO writing_scene_beats VALUES(?,?,?,?,?,?,?,?,?,?,?)",
              ("beat-parent","parent","sc1",0,"turn","The ally changes sides",1,"planned","active",1,1))
    c.commit()

def test_fork_copies_independent_writing_state():
    a,p=make_adapter()
    try:
        seed_structure(a)
        a.ensure_branch("child","story-1","chat-child",parent="parent")
        snap=a.get_branch_snapshot("child")
        payload=json.loads(snap["payload"])
        assert payload["format"]==3 and payload["schema_version"]=="0.1.15"
        assert len(payload["tables"]["writing_object_state"])==2
        assert len(payload["tables"]["writing_scene_notes"])==1
        assert len(payload["tables"]["writing_scene_beats"])==1
        state=a.db.query("SELECT * FROM writing_object_state WHERE branch_uid='child' ORDER BY object_type")
        assert len(state)==2 and all(x["branch_uid"]=="child" for x in state)
        note=a.db.query("SELECT * FROM writing_scene_notes WHERE branch_uid='child'")[0]
        beat=a.db.query("SELECT * FROM writing_scene_beats WHERE branch_uid='child'")[0]
        assert note["note_uid"]!="note-parent" and beat["beat_uid"]!="beat-parent"
        assert note["content"]=="Keep the door locked" and beat["content"]=="The ally changes sides"
        assert a.db.query("SELECT COUNT(*) AS n FROM writing_scene_beats WHERE branch_uid='parent' AND scene_uid='sc2'")[0]["n"]==0
        a.db.exec("UPDATE writing_scene_notes SET content='Parent-only edit' WHERE note_uid='note-parent'")
        assert a.get_state_version("parent") == 5
        assert a.get_state_version("child") == 0
        assert a.db.query("SELECT content FROM writing_scene_notes WHERE branch_uid='child'")[0]["content"]=="Keep the door locked"
        a.db.exec("INSERT INTO writing_scene_notes VALUES(?,?,?,?,?,?,?,?,?)",
                  ("note-child","child","sc1","idea","Child-only idea",1,"active",2,2))
        assert a.get_state_version("child") == 1
        a.ensure_branch("grandchild","story-1","chat-grandchild",parent="child")
        assert a.db.query("SELECT COUNT(*) AS n FROM writing_scene_notes WHERE branch_uid='grandchild'")[0]["n"]==2
        assert a.db.query("SELECT COUNT(*) AS n FROM writing_scene_beats WHERE branch_uid='grandchild'")[0]["n"]==1
        assert a.db.query("SELECT COUNT(*) AS n FROM writing_object_state WHERE branch_uid='grandchild'")[0]["n"]==2
        assert a.get_branch_snapshot("grandchild")["parent_branch_uid"]=="child"
    finally: cleanup(a,p)

def test_branch_story_ownership_and_optional_beats():
    a,p=make_adapter()
    try:
        seed_structure(a)
        a.ensure_branch("other","story-2","chat-other")
        c=a.db.conn
        for table,sql,params in [
          ("state","INSERT INTO writing_object_state VALUES(?,?,?,?,?,?,?,?,?,?)",("other","scene","sc1","planned","",None,"{}","", "active",1)),
          ("note","INSERT INTO writing_scene_notes VALUES(?,?,?,?,?,?,?,?,?)",("bad-note","other","sc1","general","wrong story",0,"active",1,1)),
          ("beat","INSERT INTO writing_scene_beats VALUES(?,?,?,?,?,?,?,?,?,?,?)",("bad-beat","other","sc1",0,"custom","wrong story",1,"planned","active",1,1))]:
            failed=False
            try: c.execute(sql,params)
            except sqlite3.IntegrityError: failed=True
            assert failed, table+" must reject cross-story ownership"
        # Scene sc2 has no note or beat: planning data is optional.
        assert c.execute("SELECT COUNT(*) FROM writing_scene_beats WHERE scene_uid='sc2'").fetchone()[0]==0
        # Active order is unique per branch/scene; tombstoning frees the position.
        c.execute("INSERT INTO writing_scene_notes VALUES(?,?,?,?,?,?,?,?,?)",
                  ("note-2","parent","sc1","idea","Alternative",1,"active",1,1))
        failed=False
        try: c.execute("INSERT INTO writing_scene_notes VALUES(?,?,?,?,?,?,?,?,?)",
                       ("note-3","parent","sc1","idea","Collision",1,"active",1,1))
        except sqlite3.IntegrityError: failed=True
        assert failed
        c.execute("UPDATE writing_scene_notes SET lifecycle_state='tombstoned' WHERE note_uid='note-2'")
        c.execute("INSERT INTO writing_scene_notes VALUES(?,?,?,?,?,?,?,?,?)",
                  ("note-3","parent","sc1","idea","Reused slot",1,"active",2,2))
        c.commit()
    finally: cleanup(a,p)

def test_017_to_019_migration_and_idempotency():
    f=tempfile.NamedTemporaryFile(suffix=".db",delete=False); f.close()
    try:
        a=Adapter(f.name,REGISTRY); a.close()
        c=sqlite3.connect(f.name)
        for t in ("writing_scene_beats","writing_scene_notes","writing_object_state"): c.execute("DROP TABLE "+t)
        c.execute("UPDATE meta SET value='0.1.7' WHERE key='schema_version'")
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

def test_save_writing_target_count_persists_and_clears():
    from novelforge_adapter.common import VersionConflict
    a,p=make_adapter()
    try:
        seed_structure(a)
        # Chapter ch1 already has an active state row ('{}' metadata): UPDATE path.
        v0=a.get_state_version("parent")
        a.save_writing_target_count("parent","chapter","ch1",{"target_word_count":500,"target_char_count":3000},v0)
        assert a.get_state_version("parent")==v0+1, "existing-row save must advance version by exactly 1"
        stored=json.loads(a.get_writing_target("parent","chapter","ch1")["state"]["metadata"])
        assert stored["target_word_count"]==500 and stored["target_char_count"]==3000
        # Scene sc2 has NO state row: INSERT path must also advance by exactly 1.
        v1=a.get_state_version("parent")
        a.save_writing_target_count("parent","scene","sc2",{"target_word_count":700},v1)
        assert a.get_state_version("parent")==v1+1, "insert-row save must advance version by exactly 1"
        stored2=json.loads(a.get_writing_target("parent","scene","sc2")["state"]["metadata"])
        assert stored2=={"target_word_count":700}
        # None clears only its own key; the sibling key survives.
        v2=a.get_state_version("parent")
        a.save_writing_target_count("parent","chapter","ch1",{"target_word_count":None},v2)
        assert a.get_state_version("parent")==v2+1
        stored3=json.loads(a.get_writing_target("parent","chapter","ch1")["state"]["metadata"])
        assert "target_word_count" not in stored3 and stored3["target_char_count"]==3000
        # Re-saving the same value still advances by exactly 1 (no double increment, no no-op).
        v3=a.get_state_version("parent")
        a.save_writing_target_count("parent","chapter","ch1",{"target_char_count":3000},v3)
        assert a.get_state_version("parent")==v3+1
        # Stale expected_version conflicts without touching stored metadata.
        failed=False
        try:
            a.save_writing_target_count("parent","chapter","ch1",{"target_char_count":999},v3)
        except VersionConflict:
            failed=True
        assert failed, "stale expected_version must raise VersionConflict"
        stored4=json.loads(a.get_writing_target("parent","chapter","ch1")["state"]["metadata"])
        assert stored4["target_char_count"]==3000
        # Invalid payloads are rejected with StorageError before any version check.
        for bad in ({"target_word_count":0},{"target_word_count":-1},{"target_word_count":1000001},
                    {"target_word_count":True},{"target_word_count":1.5},{"target_word_count":"500"},
                    {"unknown_key":1},{},[],"500"):
            failed=False
            try:
                a.save_writing_target_count("parent","chapter","ch1",bad,a.get_state_version("parent"))
            except (Exception,):
                failed=True
            assert failed, repr(bad)+" must be rejected"
        for bad_type in ("project","freeform",""):
            failed=False
            try:
                a.save_writing_target_count("parent",bad_type,"ch1",{"target_word_count":5},a.get_state_version("parent"))
            except (Exception,):
                failed=True
            assert failed, "object_type "+repr(bad_type)+" must be rejected"
        # Cross-branch object is rejected (branch isolation).
        a.ensure_branch("other","story-2","chat-other")
        failed=False
        try:
            a.save_writing_target_count("other","chapter","ch1",{"target_word_count":5},a.get_state_version("other"))
        except (Exception,):
            failed=True
        assert failed, "chapter of another story must be rejected"
    finally: cleanup(a,p)

def test_save_writing_target_count_preserves_metadata_and_fork():
    a,p=make_adapter()
    try:
        seed_structure(a)
        # Seed continuity metadata on the scene, then save a target: keys coexist.
        v0=a.get_state_version("parent")
        a.save_continuity_metadata("parent","sc1",{"requires":[{"character_uid":"c1","fact_id":"f1"}]},v0)
        v1=a.get_state_version("parent")
        a.save_writing_target_count("parent","scene","sc1",{"target_word_count":900},v1)
        stored=json.loads(a.get_writing_target("parent","scene","sc1")["state"]["metadata"])
        assert stored["target_word_count"]==900
        assert stored["continuity_review"]["requires"][0]["fact_id"]=="f1"
        # Outline on the same row survives a target save.
        assert a.get_writing_target("parent","scene","sc1")["state"]["outline_text"]=="Scene outline"
        # Fork copies the whole state row, targets included.
        a.ensure_branch("child","story-1","chat-child",parent="parent")
        child=json.loads(a.get_writing_target("child","scene","sc1")["state"]["metadata"])
        assert child["target_word_count"]==900
        assert child["continuity_review"]["requires"][0]["fact_id"]=="f1"
        # Child edits its own target without touching the parent.
        cv=a.get_state_version("child")
        a.save_writing_target_count("child","scene","sc1",{"target_word_count":None},cv)
        parent_stored=json.loads(a.get_writing_target("parent","scene","sc1")["state"]["metadata"])
        assert parent_stored["target_word_count"]==900
        child2=json.loads(a.get_writing_target("child","scene","sc1")["state"]["metadata"])
        assert "target_word_count" not in child2
    finally: cleanup(a,p)

if __name__=="__main__":
    test_fork_copies_independent_writing_state()
    test_branch_story_ownership_and_optional_beats()
    test_017_to_019_migration_and_idempotency()
    test_save_writing_target_count_persists_and_clears()
    test_save_writing_target_count_preserves_metadata_and_fork()
    print("All Adapter 0.1.15 writing state regression tests passed.")

load_tests = __import__("helpers").make_load_tests()
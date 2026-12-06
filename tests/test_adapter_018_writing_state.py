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

if __name__=="__main__":
    test_fork_copies_independent_writing_state()
    test_branch_story_ownership_and_optional_beats()
    test_017_to_019_migration_and_idempotency()
    print("All Adapter 0.1.15 writing state regression tests passed.")

load_tests = __import__("helpers").make_load_tests()
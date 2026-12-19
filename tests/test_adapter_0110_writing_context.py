"""P1.7-D bounded manuscript-aware Context Builder tests."""
import os, sqlite3, tempfile, sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from novelforge_adapter import Adapter, StorageError, SCHEMA_VERSION, ADAPTER_RELEASE

REGISTRY={"default_scope_policy":"quarantine","dynamic_path_rules":[],"fields":{"item.owner":"mutable"}}

def setup():
    f=tempfile.NamedTemporaryFile(suffix=".db",delete=False); f.close()
    a=Adapter(f.name,REGISTRY)
    a.ensure_branch("parent","story-1","chat-parent")
    c=a.db.conn
    c.execute("INSERT INTO writing_projects VALUES(?,?,?,?,?,?,?)",("p1","story-1","Project","","{}",1,1))
    c.execute("INSERT INTO writing_books VALUES(?,?,?,?,?,?,?,?,?)",("b1","p1",None,"Book",0,"planned","{}",1,1))
    c.execute("INSERT INTO writing_chapters VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
              ("ch1","b1",None,1,0,"Chapter","planned",None,None,None,"{}",1,1))
    c.execute("INSERT INTO writing_scenes VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
              ("sc1","ch1",1,1,"Scene One","planned","pov-a","loc-a","Day 1","{}",1,1))
    c.execute("INSERT INTO writing_scenes VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
              ("sc0","ch1",2,0,"Scene Before","accepted","pov-a","loc-a","Day 1","{}",1,1))
    c.execute("INSERT INTO writing_scenes VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
              ("sc2","ch1",3,2,"Scene After","planned","pov-b","loc-b","Day 2","{}",1,1))
    c.commit()
    return a,f.name

def close(a,p):
    a.close()
    for suffix in ("","-wal","-shm"):
        try: os.unlink(p+suffix)
        except OSError: pass

def test_novel_context_selects_relevant_manuscript_data():
    a,p=setup()
    try:
        c=a.db.conn
        c.execute("INSERT INTO writing_object_state(branch_uid,object_type,object_uid,outline_text,updated_at) VALUES(?,?,?,?,?)",
                  ("parent","chapter","ch1","Chapter goal: reveal the hidden alliance.",2))
        c.execute("INSERT INTO writing_object_state(branch_uid,object_type,object_uid,status,outline_text,updated_at) VALUES(?,?,?,?,?,?)",
                  ("parent","scene","sc1","drafting","Scene goal: confront the courier.",2))
        c.execute("INSERT INTO writing_scene_notes VALUES(?,?,?,?,?,?,?,?,?)",
                  ("n1","parent","sc1","continuity","The courier has a broken left hand.",0,"active",2,2))
        c.execute("INSERT INTO writing_scene_beats VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                  ("b1","parent","sc1",0,"turn","The courier refuses the offer.",0,"planned","active",2,2))
        c.commit()
        pack=a.build_writing_context("parent","pov-a",["pov-a"],object_type="scene",object_uid="sc1",budget=3000)
        assert not pack["fail_closed"]
        values=[x.get("now_value","") for x in pack["blocks"]]
        assert any("Scene goal: confront the courier." in x for x in values)
        assert any("Chapter goal: reveal the hidden alliance." in x for x in values)
        assert any("broken left hand" in x for x in values)
        assert not any("The courier refuses the offer." in x for x in values), "beats are opt-in"
        assert any(x["reason"]=="bounded_previous_current_next_scene_index" for x in pack["source_map"])
        assert pack["writing_context"] is True and pack["writing"]["scene_uid"]=="sc1"
        target_block=next(x for x in pack["blocks"] if x["rec_type"]=="writing_target")
        assert '"branch_status": "drafting"' in target_block["now_value"]
        neighbor_block=next(x for x in pack["blocks"] if x["rec_type"]=="writing_scene_index")
        assert '"status": "drafting"' in neighbor_block["now_value"]
        pack_beats=a.build_writing_context("parent","pov-a",["pov-a"],object_type="scene",object_uid="sc1",
                                           budget=3000,include_beats=True)
        assert any("The courier refuses the offer." in x.get("now_value","") for x in pack_beats["blocks"])
    finally: close(a,p)

def test_revision_injects_only_explicit_selected_draft():
    a,p=setup()
    try:
        d=a.create_draft("parent","scene","sc1","Full scene text that must be revised.",0)
        normal=a.build_writing_context("parent","pov-a",["pov-a"],object_type="scene",object_uid="sc1",budget=3000)
        assert not any("Full scene text" in x.get("now_value","") for x in normal["blocks"])
        revision=a.build_writing_context("parent","pov-a",["pov-a"],object_type="scene",object_uid="sc1",
                                         task="revision",selected_draft_uid=d["draft_uid"],budget=3000)
        assert not revision["fail_closed"]
        selected=[x for x in revision["blocks"] if x["rec_type"]=="selected_draft"]
        assert len(selected)==1 and selected[0]["now_value"]=="Full scene text that must be revised."
        assert any(x["reason"]=="explicitly_selected_revision_source" for x in revision["source_map"])
        invalid=a.build_writing_context("parent","pov-a",["pov-a"],object_type="scene",object_uid="sc1",
                                        selected_draft_uid=d["draft_uid"],budget=3000)
        assert invalid["fail_closed"]
    finally: close(a,p)

def test_freeform_revision_injects_only_explicit_same_branch_draft():
    a,p=setup()
    try:
        document=a.create_freeform_document("parent",title="Short Story")
        version=a.get_state_version("parent")
        draft=a.create_freeform_draft("parent",document["document_uid"],
            "The original Freeform manuscript text.",version)
        normal=a.build_writing_context("parent","pov-a",["pov-a"],
            object_type="freeform",object_uid=document["document_uid"],budget=3000)
        assert not normal["fail_closed"]
        assert not any("original Freeform manuscript" in x.get("now_value","") for x in normal["blocks"])
        revision=a.build_writing_context("parent","pov-a",["pov-a"],
            object_type="freeform",object_uid=document["document_uid"],task="revision",
            selected_draft_uid=draft["draft_uid"],budget=3000)
        assert not revision["fail_closed"]
        selected=[x for x in revision["blocks"] if x["rec_type"]=="selected_draft"]
        assert len(selected)==1 and selected[0]["now_value"]=="The original Freeform manuscript text."
        assert revision["writing"]["object_type"]=="freeform"
        a.ensure_branch("child","story-1","chat-child",parent="parent")
        a.create_freeform_document("child",document_uid=document["document_uid"],title="Short Story")
        foreign=a.build_writing_context("child","pov-a",["pov-a"],
            object_type="freeform",object_uid=document["document_uid"],task="revision",
            selected_draft_uid=draft["draft_uid"],budget=3000)
        assert foreign["fail_closed"]
    finally: close(a,p)


def test_rp_has_no_unsolicited_manuscript_context_and_missing_outline_is_ok():
    a,p=setup()
    try:
        rp=a.build_writing_context("parent","pov-a",["pov-a"],object_type="scene",object_uid="sc1",
                                   mode="rp",budget=1000)
        assert rp["writing_context"] is False and rp["writing"] is None
        novel=a.build_writing_context("parent","pov-a",["pov-a"],object_type="scene",object_uid="sc1",budget=1000)
        assert not novel["fail_closed"]
        assert any(x["rec_type"]=="writing_target" for x in novel["blocks"])
    finally: close(a,p)

def test_rp_uses_requested_budget_without_manuscript_lookup():
    a,p=setup()
    try:
        captured={}
        def fake_context(branch_uid,pov_char,participants,budget,tokenizer=None):
            captured["budget"]=budget
            return {"blocks":[],"dropped":[],"est_tokens":0,"layers":{},"sources":[]}
        a.build_context=fake_context
        rp=a.build_writing_context("parent",mode="rp",budget=777)
        assert captured["budget"]==777
        assert rp["writing_context"] is False and rp["writing"] is None
        assert rp["est_tokens"]==0
    finally: close(a,p)

def test_scene_window_validation_fails_closed():
    a,p=setup()
    try:
        for value in (-1,4,1.5,"2"):
            failed=False
            try:
                a.build_writing_context("parent","pov-a",["pov-a"],object_type="scene",
                                        object_uid="sc1",scene_window=value)
            except StorageError:
                failed=True
            assert failed, "invalid scene_window must be rejected"
    finally: close(a,p)

def test_budget_fail_closed_for_required_revision_and_branch_scope():
    a,p=setup()
    try:
        d=a.create_draft("parent","scene","sc1","A"*1200,0)
        pack=a.build_writing_context("parent","pov-a",["pov-a"],object_type="scene",object_uid="sc1",
                                     task="revision",selected_draft_uid=d["draft_uid"],budget=40)
        assert pack["fail_closed"] and "token budget" in pack["reason"]
        a.ensure_branch("child","story-1","chat-child",parent="parent")
        foreign=a.build_writing_context("child","pov-a",["pov-a"],object_type="scene",object_uid="sc1",
                                        task="revision",selected_draft_uid=d["draft_uid"],budget=3000)
        assert foreign["fail_closed"]
        invalid=a.build_writing_context("child","pov-a",["pov-a"],object_type="scene",object_uid="missing",budget=3000)
        assert invalid["fail_closed"]
    finally: close(a,p)

def test_kv_cache_deterministic_block_order():
    """Context blocks serialize static/lore first, dynamic/user last so the
    provider KV-cache prefix stays stable across generations of the same target."""
    a,p=setup()
    try:
        c=a.db.conn
        c.execute("INSERT INTO writing_object_state(branch_uid,object_type,object_uid,outline_text,updated_at) VALUES(?,?,?,?,?)",
                  ("parent","chapter","ch1","Chapter goal: reveal the hidden alliance.",2))
        c.execute("INSERT INTO writing_object_state(branch_uid,object_type,object_uid,status,outline_text,updated_at) VALUES(?,?,?,?,?,?)",
                  ("parent","scene","sc1","drafting","Scene goal: confront the courier.",2))
        c.execute("INSERT INTO writing_scene_notes VALUES(?,?,?,?,?,?,?,?,?)",
                  ("n1","parent","sc1","continuity","The courier has a broken left hand.",0,"active",2,2))
        c.execute("INSERT INTO writing_scene_beats VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                  ("b1","parent","sc1",0,"turn","The courier refuses the offer.",0,"planned","active",2,2))
        c.commit()
        pack=a.build_writing_context("parent","pov-a",["pov-a"],object_type="scene",object_uid="sc1",budget=3000,include_beats=True,include_notes=True)
        assert not pack["fail_closed"]
        order=[(x["rec_type"], x.get("field_path")) for x in pack["blocks"]]
        kv={"writing_scene_index":38,"writing_outline":50,"writing_beat":60,"writing_note":70,"writing_target":80,"writing_retrieval":100}
        keys=[kv.get(rt,900) for rt,_ in order]
        assert keys==sorted(keys), f"blocks not in KV order: {order}"
        # Static-ish lore/outline before the mutable target and user instruction.
        assert order.index(("writing_outline","scene_outline")) < order.index(("writing_target","scene"))
        assert order.index(("writing_note","continuity")) < order.index(("writing_target","scene"))
    finally: close(a,p)

if __name__=="__main__":
    assert SCHEMA_VERSION=="0.1.17" and ADAPTER_RELEASE=="0.1.17.0-rc1"
    test_novel_context_selects_relevant_manuscript_data()
    test_revision_injects_only_explicit_selected_draft()
    test_freeform_revision_injects_only_explicit_same_branch_draft()
    test_rp_has_no_unsolicited_manuscript_context_and_missing_outline_is_ok()
    test_rp_uses_requested_budget_without_manuscript_lookup()
    test_scene_window_validation_fails_closed()
    test_budget_fail_closed_for_required_revision_and_branch_scope()
    test_kv_cache_deterministic_block_order()
    print("All P1.7-D Writing Context tests passed.")

load_tests = __import__("helpers").make_load_tests()
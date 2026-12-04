#!/usr/bin/env python3
"""Persistent JSON-lines worker for the local SillyTavern server-plugin bridge."""
import json
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from novelforge_adapter0_1_10 import Adapter, StorageError, VersionConflict, SCHEMA_VERSION, ADAPTER_RELEASE  # noqa: E402


def _required(args, key):
    value = args.get(key)
    if value is None or value == "":
        raise StorageError(f"missing required argument: {key}")
    return value


def _dispatch(adapter, op, args):
    if op == "health":
        rows = adapter.db.query("SELECT value FROM meta WHERE key='schema_version'")
        return {"schema_version": rows[0]["value"], "adapter_release": ADAPTER_RELEASE, "code_schema_version": SCHEMA_VERSION}
    if op == "ensure_branch":
        adapter.ensure_branch(_required(args, "branch_uid"), _required(args, "story_uid"),
                              _required(args, "chat_uid"), args.get("parent"))
        return {"status": "ready"}
    if op == "get_state_version":
        return {"state_version": adapter.get_state_version(_required(args, "branch_uid"))}
    if op == "validate_output_contract":
        return adapter.validate_output_contract(_required(args, "branch_uid"),
            _required(args, "raw_text"), mode=args.get("mode", "Novel"),
            task=args.get("task", "scene_generation"),
            user_correction=bool(args.get("user_correction", False)))
    if op == "orchestrate_strict":
        branch_uid = _required(args, "branch_uid")
        expected_version = args.get("expected_version")
        if expected_version is None:
            expected_version = adapter.get_state_version(branch_uid)
        return adapter.orchestrate_strict(
            branch_uid, _required(args, "message_uid"), _required(args, "swipe_uid"),
            expected_version, _required(args, "raw_text"),
            source_revision=args.get("source_revision"),
            mode=args.get("mode", "RP"), task=args.get("task", "rp_turn"),
            persist_state=bool(args.get("persist_state", True)))
    if op == "list_writing_targets":
        branch_uid = _required(args, "branch_uid")
        branch = adapter.db.query("SELECT story_uid FROM branches WHERE branch_uid=?", (branch_uid,))
        if not branch:
            raise StorageError("unknown branch")
        story_uid = branch[0]["story_uid"]
        chapters = [dict(row) for row in adapter.db.query(
            "SELECT c.chapter_uid,c.chapter_number,c.title,b.title AS book_title,p.title AS project_title "
            "FROM writing_chapters c JOIN writing_books b ON b.book_uid=c.book_uid "
            "JOIN writing_projects p ON p.project_uid=b.project_uid WHERE p.story_uid=? "
            "ORDER BY p.title,b.title,c.chapter_number,c.order_index", (story_uid,))]
        scenes = [dict(row) for row in adapter.db.query(
            "SELECT s.scene_uid,s.scene_number,s.title,c.chapter_number,c.title AS chapter_title,"
            "b.title AS book_title,p.title AS project_title FROM writing_scenes s "
            "JOIN writing_chapters c ON c.chapter_uid=s.chapter_uid "
            "JOIN writing_books b ON b.book_uid=c.book_uid "
            "JOIN writing_projects p ON p.project_uid=b.project_uid WHERE p.story_uid=? "
            "ORDER BY p.title,b.title,c.chapter_number,s.order_index", (story_uid,))]
        return {"chapters":chapters,"scenes":scenes}
    if op == "list_drafts":
        return {"drafts":adapter.list_drafts(_required(args,"branch_uid"),
            _required(args,"object_type"),_required(args,"object_uid"))}
    if op in ("review_draft","reject_draft","accept_draft"):
        branch_uid = _required(args,"branch_uid")
        method = getattr(adapter,op)
        expected_version = args.get("expected_version")
        if expected_version is None:
            expected_version = adapter.get_state_version(branch_uid)
        return method(branch_uid,_required(args,"object_type"),_required(args,"object_uid"),
            _required(args,"draft_uid"),expected_version,
            reason=args.get("reason",""),actor=args.get("actor","user"))
    if op == "create_freeform_document":
        return adapter.create_freeform_document(_required(args, "branch_uid"),
            title=args.get("title", ""), document_uid=args.get("document_uid"),
            metadata=args.get("metadata"), actor=args.get("actor", "user"))
    if op == "create_candidate_from_raw":
        return adapter.create_candidate_from_raw(
            _required(args, "branch_uid"), _required(args, "object_type"),
            _required(args, "object_uid"), _required(args, "raw_text"),
            args.get("expected_version") if args.get("expected_version") is not None
            else adapter.get_state_version(_required(args, "branch_uid")),
            mode=args.get("mode", "Novel"),
            task=args.get("task", "scene_generation"),
            source_message_uid=args.get("source_message_uid"),
            source_swipe_uid=args.get("source_swipe_uid"),
            source_revision=args.get("source_revision"),
            parent_draft_uid=args.get("parent_draft_uid"),
            reason=args.get("reason", "generated candidate"),
            actor=args.get("actor", "assistant"),
            capture_fidelity=args.get("capture_fidelity", "raw_input"))
    if op == "list_freeform_drafts":
        return {"drafts": adapter.list_freeform_drafts(_required(args, "branch_uid"),
                                                       _required(args, "document_uid"))}
    if op == "create_freeform_draft":
        return adapter.create_freeform_draft(
            _required(args, "branch_uid"), _required(args, "document_uid"),
            _required(args, "content"), _required(args, "expected_version"),
            source_type=args.get("source_type", "manual"),
            parent_draft_uid=args.get("parent_draft_uid"), reason=args.get("reason", ""),
            actor=args.get("actor", "user"), metadata=args.get("metadata"))
    if op in ("review_freeform_draft", "reject_freeform_draft", "accept_freeform_draft"):
        method = getattr(adapter, op)
        return method(_required(args, "branch_uid"), _required(args, "document_uid"),
            _required(args, "draft_uid"),
            args.get("expected_version") if args.get("expected_version") is not None
            else adapter.get_state_version(_required(args, "branch_uid")),
            reason=args.get("reason", ""), actor=args.get("actor", "user"))
    if op == "on_swipe":
        adapter.on_swipe(_required(args, "message_uid"), _required(args, "active_swipe_uid"))
        return {"status": "updated"}
    if op == "on_edit":
        adapter.on_edit(_required(args, "message_uid"), _required(args, "new_revision"))
        return {"status": "updated"}
    if op == "on_swipe_delete":
        adapter.on_swipe_delete(_required(args, "message_uid"),
            _required(args, "deleted_swipe_uid"), _required(args, "active_swipe_uid"))
        return {"status": "swipe_tombstoned"}
    if op == "on_delete":
        adapter.on_delete(_required(args, "message_uid"))
        return {"status": "tombstoned"}
    raise StorageError(f"unsupported operation: {op}")


def main():
    db_path = os.environ.get("NOVELFORGE_DB_PATH")
    registry_path = os.environ.get("NOVELFORGE_REGISTRY_PATH", str(REPO_ROOT / "novelforge_fields.registry.json"))
    if not db_path:
        raise RuntimeError("NOVELFORGE_DB_PATH must be set by the local server plugin")
    registry_file = Path(registry_path).resolve()
    if not registry_file.is_file():
        raise RuntimeError(f"NovelForge Registry not found: {registry_file}")
    Path(db_path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
    with registry_file.open("r", encoding="utf-8") as stream:
        registry = json.load(stream)
    adapter = Adapter(str(Path(db_path).expanduser()), registry)
    try:
        for line in sys.stdin:
            if not line.strip():
                continue
            request_id = None
            try:
                request = json.loads(line)
                request_id = request.get("id")
                op = request.get("op")
                args = request.get("args") or {}
                if not isinstance(args, dict):
                    raise StorageError("args must be a JSON object")
                result = _dispatch(adapter, op, args)
                response = {"id": request_id, "ok": True, "result": result}
            except Exception as exc:
                response = {"id": request_id, "ok": False,
                            "error": {"type": type(exc).__name__, "message": str(exc)}}
            sys.stdout.write(json.dumps(response, ensure_ascii=False, default=str) + "\n")
            sys.stdout.flush()
    finally:
        adapter.close()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"NovelForge worker startup failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise
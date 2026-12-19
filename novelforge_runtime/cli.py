"""Standalone NovelForge Runtime CLI with configurable model providers."""
import argparse
import json
import os
from pathlib import Path

from novelforge_adapter import Adapter
from .providers import (create_provider, load_provider_config,
                        load_role_provider_config)
from .diagnostics import RuntimeDiagnostics
from .runtime import NovelForgeRuntime
from .agent_roles import AgentRoleRunner
from .web import create_server
from .backup import create_backup, restore_backup
from .profiles import load_profiles, get_profile, save_profile, delete_profile


def _root():
    return Path(__file__).resolve().parents[1]


def _settings(args):
    root = _root()
    return {
        "db": args.db or os.environ.get("NOVELFORGE_DB_PATH", str(root / "data" / "novelforge.db")),
        "registry": args.registry or os.environ.get("NOVELFORGE_REGISTRY_PATH", str(root / "novelforge_fields.registry.json")),
        "core": args.core or os.environ.get("NOVELFORGE_CORE_PATH", str(root / "NovelForge_v2.2.4.json")),
        "provider": args.provider or os.environ.get("NOVELFORGE_PROVIDER", ""),
        "providers": args.providers or os.environ.get("NOVELFORGE_PROVIDERS_PATH", str(root / "data" / "providers.json")),
        "api": args.api, "model": args.model,
        "profiles": args.profiles or os.environ.get("NOVELFORGE_PROFILES_PATH", str(root / "data" / "runtime_profiles.json")),
        "connect_timeout": args.connect_timeout, "read_timeout": args.read_timeout,
        "diagnostics": args.diagnostics or os.environ.get("NOVELFORGE_DIAGNOSTICS_PATH", str(root / "data" / "runtime_diagnostics.jsonl")),
    }


def _add_draft_target_arguments(command):
    command.add_argument("--branch", required=True)
    command.add_argument("--target-type", choices=["freeform", "scene", "chapter"], default="freeform")
    command.add_argument("--document", "--target", dest="target_uid",
                         help="Freeform document UID, or Scene/Chapter UID according to --target-type")


def _resolve_draft_target(args, parser):
    if not args.target_uid:
        parser.error("--document is required for Freeform; --target is required for Scene/Chapter")
    return args.target_uid


def _create_manual_revision(adapter, args):
    """Create a new immutable child Candidate from an author's edited text file."""
    content_path = Path(args.content_file).expanduser()
    content = content_path.read_text(encoding="utf-8")
    expected_version = adapter.get_state_version(args.branch)
    if args.target_type == "freeform":
        return adapter.create_freeform_draft(
            args.branch, args.target_uid, content, expected_version,
            source_type="revision", parent_draft_uid=args.draft,
            reason=args.reason, actor="standalone_cli")
    return adapter.create_draft(
        args.branch, args.target_type, args.target_uid, content, expected_version,
        source_type="revision", parent_draft_uid=args.draft,
        reason=args.reason, actor="standalone_cli")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="novelforge", description="Standalone local NovelForge Runtime")
    parser.add_argument("--db")
    parser.add_argument("--registry")
    parser.add_argument("--core")
    parser.add_argument("--api", help="override selected provider base URL")
    parser.add_argument("--model", help="override selected provider model")
    parser.add_argument("--provider", help="provider id from providers.json")
    parser.add_argument("--providers", help="path to provider configuration JSON")
    parser.add_argument("--profiles", help="path to the named Runtime profiles JSON file")
    parser.add_argument("--connect-timeout", type=float, help="provider connection timeout in seconds")
    parser.add_argument("--read-timeout", type=float, help="provider socket inactivity timeout in seconds")
    parser.add_argument("--diagnostics", help="privacy-preserving JSONL diagnostics path")
    sub = parser.add_subparsers(dest="command", required=True)

    init = sub.add_parser("init", help="create a local story branch and Freeform document")
    init.add_argument("--branch", required=True)
    init.add_argument("--story", required=True)
    init.add_argument("--chat", default="standalone")
    init.add_argument("--title", default="Untitled NovelForge Draft")

    sub.add_parser("health", help="check selected model provider and Adapter storage")

    role = sub.add_parser("role", help="list or explicitly run one Agent Role")
    role.add_argument("action", choices=["list", "run"])
    role.add_argument("--role", dest="role_id", choices=["planner", "writer", "continuity_editor", "line_editor", "reader"])
    role.add_argument("--branch")
    role.add_argument("--prompt")
    role.add_argument("--target-type", choices=["freeform", "scene", "chapter"], default="freeform")
    role.add_argument("--target")
    role.add_argument("--draft", help="source Candidate UID for review roles")
    role.add_argument("--mode", choices=["Novel", "Co-writer", "Universal"], default="Novel")
    role.add_argument("--pov")
    role.add_argument("--participants", default="")
    role.add_argument("--stream", action="store_true")
    role.add_argument("--request-uid")
    role.add_argument("--profile-name", default="stable")

    profile_cmd = sub.add_parser("profile", help="list, inspect, import or delete Runtime profiles")
    profile_cmd.add_argument("action", choices=["list", "show", "import", "delete"])
    profile_cmd.add_argument("--name", default="stable")
    profile_cmd.add_argument("--file", help="JSON file used by the import action")

    backup = sub.add_parser("backup", help="create a verified SQLite database backup")
    backup.add_argument("--output", required=True)

    restore = sub.add_parser("restore", help="restore a verified SQLite backup (destructive)")
    restore.add_argument("--input", required=True)
    restore.add_argument("--confirm-restore", action="store_true",
                         help="required confirmation; the previous DB is preserved as .pre-restore")

    canon = sub.add_parser("canon", help="review and explicitly apply Canon Proposals")
    canon.add_argument("action", choices=["list", "extract", "approve", "reject", "apply"])
    canon.add_argument("--branch", required=True)
    canon.add_argument("--target-type", choices=["freeform", "scene", "chapter"])
    canon.add_argument("--target")
    canon.add_argument("--draft")
    canon.add_argument("--proposal")
    canon.add_argument("--reason", default="")

    serve = sub.add_parser("serve", help="start the standalone local authoring UI")
    serve.add_argument("--host", choices=["127.0.0.1"], default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8765)
    serve.add_argument("--profile-name", default="stable")

    gen = sub.add_parser("generate", help="generate a Candidate without SillyTavern")
    gen.add_argument("--branch", required=True)
    gen.add_argument("--prompt", required=True)
    gen.add_argument("--mode", choices=["Novel", "Co-writer", "Universal", "RP"], default="Universal")
    gen.add_argument("--task", default="scene_generation",
                     help="Core task label; use revision when selecting an existing Scene/Chapter Candidate")
    gen.add_argument("--target-type", choices=["freeform", "scene", "chapter"], default="freeform")
    gen.add_argument("--target")
    gen.add_argument("--title", default="Untitled NovelForge Draft")
    gen.add_argument("--pov")
    gen.add_argument("--participants", default="")
    gen.add_argument("--stream", action="store_true")
    gen.add_argument("--quiet-stream", action="store_true", help="consume SSE chunks without echoing model text to stdout (for automation)")
    gen.add_argument("--request-uid")
    gen.add_argument("--selected-draft", help="existing Freeform/Scene/Chapter Candidate included as revision source")
    gen.add_argument("--parent-draft", help="Candidate ancestry; defaults to --selected-draft")
    gen.add_argument("--include-beats", action="store_true")
    gen.add_argument("--no-notes", action="store_true")
    gen.add_argument("--scene-window", type=int, default=1)
    gen.add_argument("--profile-name", default="stable")

    drafts = sub.add_parser("drafts", help="list Freeform, Scene or Chapter Candidates")
    _add_draft_target_arguments(drafts)

    for command in ("review", "reject", "accept"):
        item = sub.add_parser(command)
        _add_draft_target_arguments(item)
        item.add_argument("--draft", required=True)
        item.add_argument("--reason", default="")

    edit = sub.add_parser("edit", help="create a new immutable Candidate from an edited text file")
    _add_draft_target_arguments(edit)
    edit.add_argument("--draft", required=True, help="parent Candidate UID")
    edit.add_argument("--content-file", required=True, help="UTF-8 file containing the revised manuscript text")
    edit.add_argument("--reason", default="manual revision")

    args = parser.parse_args(argv)
    cfg = _settings(args)
    def make_client(role_id=None):
        if role_id:
            pcfg = load_role_provider_config(cfg["providers"], role_id, cfg["provider"] or None)
        else:
            pcfg = load_provider_config(cfg["providers"], cfg["provider"] or None)
        if not role_id:
            if cfg["api"]: pcfg["base_url"] = cfg["api"]
            if cfg["model"]: pcfg["model"] = cfg["model"]
            if cfg["connect_timeout"]: pcfg["connect_timeout"] = cfg["connect_timeout"]
            if cfg["read_timeout"]: pcfg["read_timeout"] = cfg["read_timeout"]
        diagnostics = RuntimeDiagnostics(cfg["diagnostics"])
        return pcfg, create_provider(pcfg, diagnostics=diagnostics)

    _role_client_cache = {}

    def role_provider_factory(role_id):
        if role_id not in _role_client_cache:
            pcfg, client = make_client(role_id)
            _role_client_cache[role_id] = (
                client, pcfg["model"], pcfg["id"], pcfg.get("system_prompt_lang", "en"))
        return _role_client_cache[role_id]

    if args.command == "role" and args.action == "list":
        print(json.dumps(AgentRoleRunner.list_roles(), ensure_ascii=False, indent=2))
        return 0

    if args.command == "health":
        pcfg, client = make_client()
        print(json.dumps({"provider": {"id": pcfg["id"], "type": pcfg["type"], "model": pcfg["model"], "health": client.health()}, "database": cfg["db"],
                          "core_exists": Path(cfg["core"]).is_file(),
                          "registry_exists": Path(cfg["registry"]).is_file()}, ensure_ascii=False, indent=2))
        return 0
    if args.command == "backup":
        print(json.dumps(create_backup(cfg["db"], args.output), ensure_ascii=False, indent=2))
        return 0
    if args.command == "profile":
        if args.action == "list":
            result = {name: value for name, value in sorted(load_profiles(cfg["profiles"]).items())}
        elif args.action == "show":
            result = {args.name: get_profile(cfg["profiles"], args.name)}
        elif args.action == "import":
            if not args.file:
                parser.error("profile import requires --file")
            with open(args.file, "r", encoding="utf-8") as stream:
                result = {args.name: save_profile(cfg["profiles"], args.name, json.load(stream))}
        else:
            delete_profile(cfg["profiles"], args.name)
            result = {"deleted": args.name}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "restore":
        if not args.confirm_restore:
            parser.error("restore is destructive; pass --confirm-restore after closing NovelForge")
        print(json.dumps(restore_backup(cfg["db"], args.input, keep_current=True),
                         ensure_ascii=False, indent=2))
        return 0

    if not Path(cfg["registry"]).is_file():
        parser.error("Registry file not found: %s" % cfg["registry"])
    with open(cfg["registry"], "r", encoding="utf-8") as stream:
        registry = json.load(stream)
    Path(cfg["db"]).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
    adapter = Adapter(cfg["db"], registry)
    try:
        if args.command == "role":
            if not all((args.role_id, args.branch, args.prompt)):
                parser.error("role run requires --role, --branch and --prompt")
            pcfg, client = make_client()
            runtime = NovelForgeRuntime(adapter, client, cfg["core"], pcfg["model"],
                                        profile=get_profile(cfg["profiles"], args.profile_name),
                                        system_prompt_lang=pcfg.get("system_prompt_lang", "en"),
                                        role_provider_factory=role_provider_factory,
                                        is_reasoning=bool(pcfg.get("reasoning", False)))
            runner = AgentRoleRunner(runtime)
            result = runner.run(
                args.role_id, args.branch, args.prompt,
                target_type=args.target_type, target_uid=args.target,
                source_draft_uid=args.draft, mode=args.mode, pov_char=args.pov,
                participants=[x.strip() for x in args.participants.split(",") if x.strip()],
                stream=args.stream, request_uid=args.request_uid,
                on_update=(lambda text: print(text, end="\r", flush=True)) if args.stream and not args.quiet_stream else None)
            print(json.dumps(result, ensure_ascii=False, indent=2))
        elif args.command == "canon":
            if args.action == "list":
                result = adapter.list_canon_proposals(args.branch)
            elif args.action == "extract":
                if not all((args.target_type, args.target, args.draft)):
                    parser.error("canon extract requires --target-type, --target and --draft")
                result = adapter.create_canon_proposals_from_candidate(
                    args.branch, args.target_type, args.target, args.draft,
                    adapter.get_state_version(args.branch), actor="standalone_cli")
            elif args.action in ("approve", "reject"):
                if not args.proposal:
                    parser.error("canon approve/reject requires --proposal")
                result = adapter.review_canon_proposal(
                    args.branch, args.proposal, "approved" if args.action == "approve" else "rejected",
                    adapter.get_state_version(args.branch), reason=args.reason, actor="standalone_cli")
            else:
                if not args.proposal:
                    parser.error("canon apply requires --proposal")
                result = adapter.apply_canon_proposal(args.branch, args.proposal,
                    adapter.get_state_version(args.branch), reason=args.reason, actor="standalone_cli")
            print(json.dumps(result, ensure_ascii=False, indent=2))
        elif args.command == "serve":
            pcfg, client = make_client()
            runtime = NovelForgeRuntime(adapter, client, cfg["core"], pcfg["model"],
                                        profile=get_profile(cfg["profiles"], args.profile_name),
                                        system_prompt_lang=pcfg.get("system_prompt_lang", "en"),
                                        role_provider_factory=role_provider_factory,
                                        is_reasoning=bool(pcfg.get("reasoning", False)))
            runtime.profile_name = args.profile_name
            runtime.profiles = load_profiles(cfg["profiles"])
            server = create_server(adapter, runtime, host=args.host, port=args.port)
            diagnostics = getattr(client, "diagnostics", None)
            # Phase 6 slice 7 (p. 299): first-run-of-the-day rolling snapshot
            # in the background (fail-soft; never blocks startup).
            try:
                from .rolling_backup import start_daily_snapshot_thread
                start_daily_snapshot_thread(cfg["db"], diagnostics=diagnostics)
            except Exception:
                pass
            if diagnostics is not None:
                diagnostics.record("web_server_started", provider=pcfg["id"],
                    profile=args.profile_name, route="%s:%d" % (args.host, server.server_port),
                    stage="startup")
            print("NovelForge Authoring UI: http://%s:%d" % (args.host, server.server_port), flush=True)
            print("Local-only server; keep it bound to loopback.", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                server.server_close()
                if diagnostics is not None:
                    diagnostics.record("web_server_stopped", provider=pcfg["id"],
                        profile=args.profile_name, route="%s:%d" % (args.host, server.server_port),
                        stage="shutdown")
        elif args.command == "init":
            adapter.ensure_branch(args.branch, args.story, args.chat)
            document = adapter.create_freeform_document(args.branch, title=args.title)
            print(json.dumps({"branch_uid": args.branch, "document": document}, ensure_ascii=False, indent=2))
        elif args.command == "generate":
            pcfg, client = make_client()
            runtime = NovelForgeRuntime(adapter, client, cfg["core"], pcfg["model"],
                                        profile=get_profile(cfg["profiles"], args.profile_name),
                                        system_prompt_lang=pcfg.get("system_prompt_lang", "en"),
                                        is_reasoning=bool(pcfg.get("reasoning", False)))
            runtime.profile_name = args.profile_name
            result = runtime.generate(args.branch, args.prompt, mode=args.mode, task=args.task,
                target_type=args.target_type, target_uid=args.target, title=args.title,
                pov_char=args.pov,
                participants=[x.strip() for x in args.participants.split(",") if x.strip()],
                stream=args.stream, request_uid=args.request_uid,
                selected_draft_uid=args.selected_draft, parent_draft_uid=args.parent_draft,
                include_notes=not args.no_notes, include_beats=args.include_beats,
                scene_window=args.scene_window,
                on_update=(lambda text: print(text, end="\r", flush=True)) if args.stream and not args.quiet_stream else None)
            print("\n" + json.dumps(result, ensure_ascii=False, indent=2))
        elif args.command == "drafts":
            target_uid = _resolve_draft_target(args, parser)
            if args.target_type == "freeform":
                result = adapter.list_freeform_drafts(args.branch, target_uid)
            else:
                result = adapter.list_drafts(args.branch, args.target_type, target_uid)
            print(json.dumps(result, ensure_ascii=False, indent=2))
        elif args.command == "edit":
            args.target_uid = _resolve_draft_target(args, parser)
            result = _create_manual_revision(adapter, args)
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            target_uid = _resolve_draft_target(args, parser)
            expected_version = adapter.get_state_version(args.branch)
            if args.target_type == "freeform":
                method = getattr(adapter, args.command + "_freeform_draft")
                result = method(args.branch, target_uid, args.draft, expected_version,
                                reason=args.reason, actor="standalone_cli")
            else:
                method = getattr(adapter, args.command + "_draft")
                result = method(args.branch, args.target_type, target_uid, args.draft,
                                expected_version, reason=args.reason, actor="standalone_cli")
            print(json.dumps(result, ensure_ascii=False, indent=2))
    finally:
        adapter.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

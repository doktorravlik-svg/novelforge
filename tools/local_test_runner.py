#!/usr/bin/env python3
"""Semi-automated, privacy-conscious local validation for NovelForge.

The default suite never calls a model and never modifies the user's story database.
--live-generation opts into a real provider request against a temporary SQLite DB.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DIAGNOSTICS = ROOT / "data" / "runtime_diagnostics.jsonl"


def git_snapshot() -> dict:
    """Return non-sensitive source revision/worktree metadata for reproducible reports."""
    try:
        revision = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT,
            capture_output=True, text=True, timeout=5, check=True).stdout.strip()
        status = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT,
            capture_output=True, text=True, timeout=5, check=True).stdout
        return {"source_revision": revision if re.fullmatch(r"[0-9a-f]{40}", revision) else None,
                "working_tree_clean": not bool(status.strip())}
    except (OSError, subprocess.SubprocessError):
        return {"source_revision": None, "working_tree_clean": None}
MANUAL_CHECKLIST = [
    "Start KoboldCPP and confirm the expected model is loaded.",
    "Start NovelForge with novelforge_menu.bat; confirm the UI opens and provider status is connected.",
    "Open Runtime diagnostics; confirm events are visible and no prompt/manuscript text or credentials appear.",
    "Open a branch and document; verify Navigator, hierarchy, editor and Inspector load without console errors.",
    "Resize all three panes, collapse/restore panes, switch themes, reload and confirm the layout/session restores.",
    "Open Context Preview; verify estimated token budget, included blocks and dropped records are plausible and no unrelated branch content is included.",
    "Switch Runtime profiles; verify the active profile and sampling parameters match the selected profile.",
    "Run Planner and Writer Agent Roles; verify Writer creates a Candidate while review roles return reports only.",
    "Run a short Agent Pipeline; verify stages are sequential, progress is visible and cancellation stops remaining stages.",
    "Generate a short Candidate; confirm it appears in Candidates and the accepted manuscript remains unchanged.",
    "Open Candidate Diff in both available modes; verify additions/deletions and selection remain correct.",
    "Accept one test Candidate only in a disposable test branch; confirm manuscript/version changes exactly once.",
    "Reject a separate test Candidate; confirm the accepted manuscript does not change.",
    "Open a saved and an unsaved Agent Report; test Markdown Preview and the Preview/Plain text toggle with tables, lists, code and long text.",
    "Verify unsafe HTML, scripts, SVG/MathML, remote images and javascript: links are inert or absent in Preview.",
    "Start a long generation and cancel it; confirm cancellation completes, no partial Candidate is accepted, and UI remains responsive.",
    "Retry generation after cancellation; confirm exactly one new Candidate is persisted and no stale response overwrites the current target.",
    "Check browser DevTools Console and Network: no CSP violations, missing assets, failed module loads or unexpected external requests.",
    "Close NovelForge normally; confirm the process exits and the diagnostic log is readable JSONL.",
]
GUIDED_MANUAL_CASES = [
    {"id":"M01","area":"Startup","title":"KoboldCPP model readiness","steps":"Start KoboldCPP, wait for model loading to finish, and open its local API/model status.","expected":"The intended model is loaded; the configured API endpoint responds; no model-loading error remains."},
    {"id":"M02","area":"Startup","title":"Windows launcher startup","steps":"Double-click novelforge_menu.bat, choose Start Authoring UI, and wait for the browser.","expected":"Python starts without traceback; UI opens on 127.0.0.1:8765; server remains running."},
    {"id":"M03","area":"Startup","title":"Provider health","steps":"Check the NovelForge connection indicator, then click Test model response. This sends a minimal one-token inference request without creating a Candidate.","expected":"Adapter is ready; expected provider/model is reported; connected state agrees with KoboldCPP."},
    {"id":"M04","area":"Diagnostics","title":"Runtime log capture","steps":"Open Runtime diagnostics; run health, Test model response and one short generation; inspect data/runtime_diagnostics.jsonl for provider_version_detected, provider_probe_completed and generation lifecycle events.","expected":"Valid JSONL contains timestamps, request UID, provider/model, elapsed time and lifecycle events; no prompt, output, context or credentials."},
    {"id":"M05","area":"Diagnostics","title":"Browser error capture","steps":"Open DevTools Console; inspect normal requests and confirm UI diagnostic events appear after a controlled recoverable API failure.","expected":"Only error type, source filename, line/column and HTTP status are logged; no message, stack, request body or response body."},
    {"id":"M06","area":"Diagnostics","title":"Diagnostic rotation and export","steps":"Run the test runner and inspect report.json, sanitized JSONL, step logs and ZIP. If testing rotation, use a disposable diagnostics file only.","expected":"Export is valid JSONL; secrets, home paths and endpoint paths are absent; rotated events are retained; ZIP contains no database/config/manuscript."},
    {"id":"M07","area":"UI","title":"Three-panel layout","steps":"Open a branch and document. Inspect Navigator, Writing Surface and Inspector; resize both splitters.","expected":"All three panes render; minimum/maximum widths hold; no overlap, blank panel or stuck splitter."},
    {"id":"M08","area":"UI","title":"Pane visibility and Zen mode","steps":"Collapse and restore Navigator and Inspector; toggle Zen mode; repeat twice.","expected":"Workspace remains usable; pane state and focus restore; no JavaScript error."},
    {"id":"M09","area":"UI","title":"Themes and session restore","steps":"Switch Obsidian, Paper and Sepia; change pane widths and selected target; reload the page.","expected":"Theme, widths, branch, target and selected writing view restore without stale data."},
    {"id":"M10","area":"UI","title":"Navigation race guard","steps":"Start a generation or Agent Role, immediately switch branch and target, then wait for the original request to finish/cancel.","expected":"Old output is discarded; new target remains selected; no Candidate/Report is attached to the wrong branch."},
    {"id":"M11","area":"Context","title":"Context Preview scope","steps":"Open Context Preview for a disposable scene; compare included records, token estimate and dropped items with the selected branch.","expected":"Only eligible records from the selected branch/target appear; token and dropped counts are plausible."},
    {"id":"M12","area":"Profiles","title":"Runtime profile selection","steps":"Switch between available Runtime profiles, inspect the active profile and run a short generation for each.","expected":"Selected profile name and sampling parameters match the profile file; no stale profile leaks into the next request."},
    {"id":"M13","area":"Writing","title":"Writer versus review Agent Roles","steps":"Run Writer once and run Planner/Continuity Editor/Line Editor/Reader separately on a disposable target.","expected":"Writer creates a Candidate; review roles create reports only and do not mutate manuscript or Canon."},
    {"id":"M14","area":"Writing","title":"Agent Pipeline sequence","steps":"Run a short Pipeline; observe stage order/progress; cancel one run before completion.","expected":"Stages execute sequentially; progress advances; cancellation prevents later stages and leaves no partial accepted text."},
    {"id":"M15","area":"Candidate","title":"Candidate creation integrity","steps":"Generate a short Candidate in a disposable branch; compare accepted manuscript and state version before/after.","expected":"Exactly one Candidate is stored; accepted manuscript/state version is unchanged by generation alone."},
    {"id":"M16","area":"Candidate","title":"Diff modes and selection","steps":"Open the Candidate Diff in each available mode; select another Candidate and switch targets.","expected":"Insertions/deletions and line markers align; selection does not leak to another target."},
    {"id":"M17","area":"Candidate","title":"Accept and reject lifecycle","steps":"Accept one disposable Candidate once; reject a different Candidate; inspect manuscript/version/history after each action.","expected":"Accept changes accepted text/version exactly once; reject changes Candidate status only; no accidental double-apply."},
    {"id":"M18","area":"Candidate","title":"Manual revision ancestry","steps":"Edit a Candidate manually, save as a revision, restart NovelForge and inspect its parent/child history.","expected":"New immutable revision is linked to the intended parent and remains available after restart."},
    {"id":"M19","area":"KoboldCPP","title":"Real streaming generation","steps":"Run a short and then a longer generation with streaming enabled; watch progress and UI responsiveness.","expected":"Text/progress arrives incrementally; UI stays responsive; final Candidate is persisted once."},
    {"id":"M20","area":"KoboldCPP","title":"Cancel active inference","steps":"Start a long generation and cancel while the model is actively waiting/streaming, not after it completes.","expected":"Same request UID records cancellation; socket/request closes; no partial Candidate is persisted or accepted."},
    {"id":"M21","area":"KoboldCPP","title":"Retry after cancellation","steps":"Immediately retry generation on the same disposable target after M20.","expected":"Exactly one new Candidate appears; cancelled response does not overwrite or reappear."},
    {"id":"M22","area":"KoboldCPP","title":"Provider disconnect and recovery","steps":"Stop KoboldCPP, attempt one request, restart KoboldCPP and repeat the request.","expected":"First request gives a recoverable connection error; second succeeds; UI/server do not crash."},
    {"id":"M23","area":"KoboldCPP","title":"Timeout behavior","steps":"If safe, test connection timeout and socket inactivity timeout separately; distinguish a stalled socket from slow but active token streaming.","expected":"Connect timeout and read timeout are reported as distinct failures; no false timeout while data continues."},
    {"id":"M24","area":"Reports","title":"Markdown Preview toggle","steps":"Open saved and unsaved Agent Reports; switch Plain text → Preview → Plain text repeatedly.","expected":"Plain text is default; toggle preserves report text, copy/export and saved report state."},
    {"id":"M25","area":"Reports","title":"Markdown layout","steps":"Preview headings, lists, tables, blockquotes, links, inline code and fenced code; repeat at narrow/mobile width and with a long report.","expected":"Content is readable; code/table overflow is contained; no horizontal page overflow or lost text."},
    {"id":"M26","area":"Security","title":"Markdown hostile content","steps":"Use a disposable test report containing raw HTML, script, SVG, MathML, iframe, image and javascript:/data:/vbscript: links.","expected":"No script executes; active tags/images are absent; unsafe links have no active href; raw HTML is inert text."},
    {"id":"M27","area":"Security","title":"CSP and network policy","steps":"Inspect DevTools Console and Network while loading and using the UI.","expected":"No CSP violations, missing assets, mixed content, CDN/analytics calls or unexpected external requests."},
    {"id":"M28","area":"Shutdown","title":"Clean shutdown and artifacts","steps":"Close browser, stop server with Ctrl+C, run the test runner and inspect generated report/ZIP.","expected":"Python exits; JSONL is valid; report has correct statuses; no DB, provider secrets, prompt or manuscript is bundled."},
    {"id":"M29","area":"Canon","title":"Canon Proposal author-controlled lifecycle","steps":"On a disposable branch, extract proposals from a test Candidate, review/approve one, reject another, and apply only the approved proposal.","expected":"Proposal extraction does not mutate Canon; only explicit Apply changes Canon; version/audit history is consistent."},
    {"id":"M30","area":"Backup","title":"Backup and restore round-trip","steps":"Create a backup of a disposable test database, verify its manifest/hash, restore into a separate temporary DB and compare branch/document/Candidate counts.","expected":"Backup verification succeeds; restore does not overwrite the original DB; restored test data matches the source."},
    {"id":"M31","area":"Reports","title":"Agent Report history and export","steps":"Save two reports, reload history, compare them, copy one and export Markdown; restart the UI and reopen saved reports.","expected":"History and comparison are correct; copy/export contains report text; no manuscript, Candidate or Canon state is changed."}
]

def collect_manual_results(cases, input_fn=input, output_fn=print):
    results = []
    for case in cases:
        output_fn("\\n[%s] %s — %s" % (case["id"], case["area"], case["title"]))
        output_fn("Шаги: " + case["steps"])
        output_fn("Ожидается: " + case["expected"])
        while True:
            answer = input_fn("Результат [P=passed / F=failed / S=skipped]: ").strip().lower()
            if answer in ("p", "passed", "f", "failed", "s", "skipped"):
                break
            output_fn("Введите P, F или S.")
        status = {"p":"passed","passed":"passed","f":"failed","failed":"failed","s":"skipped","skipped":"skipped"}[answer]
        note = input_fn("Примечание/evidence (Enter — пропустить): ").strip()
        results.append({**case, "status": status, "note": redact(note)[:500]})
    return results


def redact(value: str) -> str:
    text = str(value)
    text = re.sub(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+", "Bearer [REDACTED]", text)
    text = re.sub(r"""(?i)(["']?(?:api[_-]?key|access[_-]?token|refresh[_-]?token|token|password|secret)["']?\s*[=:]\s*["']?)([^"'&\s,;}]+)""", r"\1[REDACTED]", text)
    text = re.sub(r"(https?://)[^/@\s]+:[^/@\s]+@", r"\1[REDACTED]@", text)
    text = re.sub(r"([?&](?:token|key|api_key|password|secret)=)[^&\s]+", r"\1[REDACTED]", text, flags=re.I)
    home = str(Path.home())
    if home and home not in ("/", "\\"):
        text = text.replace(home, "[USER_HOME]")
    return text

def build_child_environment(extra: dict[str, str] | None = None) -> dict[str, str]:
    """Ensure child scripts can import packages from the repository root."""
    child_env = os.environ.copy()
    if extra:
        child_env.update(extra)
    root = str(ROOT)
    entries = [entry for entry in child_env.get("PYTHONPATH", "").split(os.pathsep) if entry]
    if not entries or entries[0] != root:
        entries.insert(0, root)
    child_env["PYTHONPATH"] = os.pathsep.join(entries)
    return child_env


def run_step(name: str, command: list[str], out_dir: Path, timeout: int = 600,
             env: dict[str, str] | None = None) -> dict:
    started = time.monotonic()
    result = {
        "name": name,
        "command": [Path(command[0]).name, *command[1:]],
        "status": "running",
        "exit_code": None,
        "duration_seconds": 0.0,
        "log_file": None,
    }
    try:
        completed = subprocess.run(
            command, cwd=ROOT, env=build_child_environment(env), capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout, check=False,
        )
        result["exit_code"] = completed.returncode
        result["status"] = "passed" if completed.returncode == 0 else "failed"
        log_path = out_dir / ("step_%02d_%s.log" % (len(list(out_dir.glob("step_*.log"))) + 1,
                                                   re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:40]))
        log_path.write_text(
            "COMMAND: " + " ".join(result["command"]) + "\n\nSTDOUT:\n" +
            redact(completed.stdout)[-30000:] + "\n\nSTDERR:\n" +
            redact(completed.stderr)[-30000:],
            encoding="utf-8",
        )
        result["log_file"] = log_path.name
    except subprocess.TimeoutExpired as exc:
        result["status"] = "timeout"
        result["error"] = "Timed out after %s seconds" % timeout
        log_path = out_dir / ("step_timeout_%02d.log" % (len(list(out_dir.glob("step_*.log"))) + 1))
        stdout = exc.stdout.decode("utf-8", "replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        stderr = exc.stderr.decode("utf-8", "replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        log_path.write_text("STDOUT:\n" + redact(stdout)[-30000:] + "\nSTDERR:\n" + redact(stderr)[-30000:], encoding="utf-8")
        result["log_file"] = log_path.name
    except OSError as exc:
        result["status"] = "failed"
        result["error"] = type(exc).__name__
    result["duration_seconds"] = round(time.monotonic() - started, 2)
    print("[%s] %s (%.2fs)" % (result["status"].upper(), name, result["duration_seconds"]))
    return result

def python_step(name: str, *args: str, timeout: int = 600, env=None) -> tuple[str, list[str], int, dict | None]:
    return (name, [sys.executable, *args], timeout, env)

def verify_vendor_assets() -> dict:
    vendor = ROOT / "novelforge_runtime" / "web" / "vendor"
    manifest_path = vendor / "vendor-manifest.json"
    if not manifest_path.is_file():
        return {"status": "failed", "reason": "vendor manifest missing"}
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"status": "failed", "reason": "vendor manifest is unreadable or invalid"}
    verified = []
    for package in manifest.get("packages", []):
        asset = vendor / package["asset_file"]
        if not asset.is_file():
            return {"status": "failed", "reason": "asset missing: " + asset.name}
        data = asset.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if len(data) != package["asset_size_bytes"] or digest != package["asset_sha256"]:
            return {"status": "failed", "reason": "asset hash/size mismatch: " + asset.name}
        verified.append({"file": asset.name, "bytes": len(data), "sha256": digest})
    return {"status": "passed", "assets": verified}

def check_local_ui_server() -> dict:
    url = "http://127.0.0.1:8765/api/health"
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            payload = json.loads(response.read().decode("utf-8"))
        provider = payload.get("provider", payload.get("koboldcpp", {}))
        version_info = provider.get("version_info") or {}
        return {
            "status": "passed" if payload.get("ok") and provider.get("ok") else "warning",
            "server_reachable": True,
            "adapter": payload.get("adapter"),
            "provider_id": provider.get("id"),
            "provider_ok": provider.get("ok"),
            "provider_version": version_info.get("version") if version_info.get("available") else None,
            "provider_capabilities": version_info.get("capabilities", {}) if version_info.get("available") else {},
            "model": payload.get("model"),
            "profile": payload.get("profile"),
            "branch_count": payload.get("branches"),
            "diagnostic_event_count": len((payload.get("diagnostics") or {}).get("events", [])),
        }
    except (OSError, ValueError, urllib.error.URLError):
        return {"status": "skipped", "server_reachable": False, "reason": "Start NovelForge UI to include the live /api/health check"}

def export_diagnostics(source: Path, destination: Path, run_started_at: datetime | None = None) -> dict:
    rotated = source.with_suffix(source.suffix + ".1")
    existing_sources = [path for path in (rotated, source) if path.is_file()]
    if not existing_sources:
        return {"status": "missing"}
    allowed = {
        "timestamp", "event", "request_uid", "endpoint", "model", "elapsed_ms",
        "http_status", "error_type", "cancelled", "provider", "profile", "stream",
        "context_tokens", "context_blocks", "context_dropped", "target_type",
        "task", "stage", "result_kind", "route", "line", "column",
        "provider_version", "provider_capabilities",
    }
    rows = []
    malformed = 0
    for log_path in existing_sources:
        try:
            source_lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            malformed += 1
            continue
        for line in source_lines:
            try:
                item = json.loads(line)
                if not isinstance(item, dict):
                    malformed += 1
                    continue
                row = {key: item[key] for key in allowed if key in item}
                if "endpoint" in row:
                    try:
                        parsed = urlsplit(str(row["endpoint"]))
                        host = parsed.hostname or ""
                        if parsed.port:
                            host += ":" + str(parsed.port)
                        row["endpoint"] = parsed.scheme + "://" + host
                    except ValueError:
                        row["endpoint"] = "[REDACTED_ENDPOINT]"
                rows.append(row)
            except json.JSONDecodeError:
                malformed += 1
    rows = rows[-5000:]
    destination.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")
    result = {"status": "exported", "events": len(rows), "malformed_lines": malformed,
              "rotated_file_included": rotated in existing_sources}
    parsed_times = []
    for row in rows:
        stamp = row.get("timestamp")
        if not isinstance(stamp, str):
            continue
        try:
            parsed = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            parsed_times.append(parsed.astimezone(timezone.utc))
        except ValueError:
            continue
    if parsed_times:
        latest = max(parsed_times)
        result["latest_event_timestamp"] = latest.isoformat()
        if run_started_at is not None:
            started = run_started_at if run_started_at.tzinfo else run_started_at.replace(tzinfo=timezone.utc)
            result["fresh_for_run"] = latest >= started.astimezone(timezone.utc)
            result["latest_event_age_seconds"] = max(0, int((started.astimezone(timezone.utc) - latest).total_seconds()))
    elif run_started_at is not None:
        result["fresh_for_run"] = False
        result["latest_event_age_seconds"] = None
    return result

def live_generation_smoke(out_dir: Path) -> dict:
    """Exercise the real provider and Candidate persistence in a disposable DB."""
    registry = ROOT / os.environ.get("NOVELFORGE_REGISTRY_PATH", "novelforge_fields.registry.json")
    core = ROOT / os.environ.get("NOVELFORGE_CORE_PATH", "NovelForge_v2.2.4.json")
    providers = ROOT / os.environ.get("NOVELFORGE_PROVIDERS_PATH", "data/providers.json")
    profiles = ROOT / os.environ.get("NOVELFORGE_PROFILES_PATH", "data/runtime_profiles.json")
    for label, path in (("registry", registry), ("core", core)):
        if not path.is_file():
            return {"status": "failed", "reason": label + " file missing"}
    diagnostics_path = out_dir / "live_runtime_diagnostics.jsonl"
    env = os.environ.copy()
    env["NOVELFORGE_DIAGNOSTICS_PATH"] = str(diagnostics_path)
    env["KOBOLDCPP_CONNECT_TIMEOUT"] = env.get("KOBOLDCPP_CONNECT_TIMEOUT", "10")
    env["KOBOLDCPP_READ_TIMEOUT"] = env.get("KOBOLDCPP_READ_TIMEOUT", "180")
    provider = env.get("NOVELFORGE_PROVIDER", "koboldcpp")
    db_dir = out_dir / "live_sandbox"
    db_dir.mkdir(exist_ok=True)
    db_path = db_dir / "sandbox.sqlite"
    common = [
        sys.executable, "-m", "novelforge_runtime",
        "--db", str(db_path), "--registry", str(registry), "--core", str(core),
        "--providers", str(providers), "--profiles", str(profiles),
        "--provider", provider, "--diagnostics", str(diagnostics_path),
        "--connect-timeout", env["KOBOLDCPP_CONNECT_TIMEOUT"],
        "--read-timeout", env["KOBOLDCPP_READ_TIMEOUT"],
    ]
    def invoke(args: list[str], timeout: int) -> subprocess.CompletedProcess:
        return subprocess.run(common + args, cwd=ROOT, env=env, capture_output=True,
                              text=True, encoding="utf-8", errors="replace", timeout=timeout)
    try:
        health = invoke(["health"], 20)
        if health.returncode != 0:
            return {"status": "failed", "stage": "provider_health", "exit_code": health.returncode,
                    "detail": "Provider health command failed; raw output intentionally not exported"}
        health_data = json.loads(health.stdout)
        if not health_data.get("provider", {}).get("health", {}).get("ok"):
            return {"status": "failed", "stage": "provider_health", "detail": "Provider /models endpoint is not healthy"}
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
        branch = "nf-local-test-" + stamp
        story = "nf-local-test-" + stamp
        initialized = invoke(["init", "--branch", branch, "--story", story,
                              "--title", "Disposable Local Test"], 30)
        if initialized.returncode != 0:
            return {"status": "failed", "stage": "sandbox_init", "exit_code": initialized.returncode}
        init_data = json.loads(initialized.stdout)
        document_uid = init_data["document"]["document_uid"]
        # This script is launched as tools/local_test_runner.py, so sys.path[0]
        # points at tools/ rather than the repository root on some Windows setups.
        # Add the known project root explicitly before importing the Adapter.
        root_text = str(ROOT)
        if root_text not in sys.path:
            sys.path.insert(0, root_text)
        from novelforge_adapter import Adapter
        registry_data = json.loads(registry.read_text(encoding="utf-8"))
        adapter = Adapter(str(db_path), registry_data)
        try:
            initial_state_version = adapter.get_state_version(branch)
        finally:
            adapter.close()
        generated = invoke([
            "generate", "--branch", branch, "--target-type", "freeform",
            "--target", document_uid, "--mode", "Universal",
            "--prompt", "Write a short original scene (about 100 words) in which a traveler enters a quiet library. Return prose only.",
            "--title", "Disposable Local Test", "--stream", "--quiet-stream",
        ], 660)
        if generated.returncode != 0:
            return {"status": "failed", "stage": "generation", "exit_code": generated.returncode,
                    "detail": "Generation failed; model output and raw stderr intentionally not exported"}
        result = json.loads(generated.stdout)
        raw_response = result.get("raw_response")
        if not isinstance(raw_response, str) or not raw_response.strip():
            return {"status": "failed", "stage": "generation", "detail": "Provider returned an empty response"}
        # Read back through a fresh Adapter instance; this checks actual SQLite persistence.
        adapter = Adapter(str(db_path), registry_data)
        try:
            drafts = adapter.list_freeform_drafts(branch, document_uid)
            state_version = adapter.get_state_version(branch)
        finally:
            adapter.close()
        if len(drafts) != 1:
            return {"status": "failed", "stage": "candidate_readback",
                    "detail": "Expected exactly one persisted Candidate; found %s" % len(drafts)}
        if state_version != initial_state_version:
            return {"status": "failed", "stage": "candidate_integrity",
                    "detail": "Candidate generation unexpectedly changed the accepted manuscript state version"}
        return {
            "status": "passed",
            "provider_id": provider,
            "model": health_data.get("provider", {}).get("model"),
            "generated_characters": len(raw_response),
            "candidate_count": len(drafts),
            "state_version_before_generation": initial_state_version,
            "state_version_after_generation": state_version,
            "accepted_manuscript_unchanged": state_version == initial_state_version,
            "database": "temporary sandbox (removed after run)",
            "manuscript_database_modified": False,
            "note": "Raw model output was used only in memory and was not added to the diagnostic bundle",
        }
    except subprocess.TimeoutExpired:
        return {"status": "timeout", "stage": "live_generation", "detail": "Provider exceeded the 660-second safety timeout"}
    except Exception as exc:
        return {"status": "failed", "stage": "live_generation", "detail": type(exc).__name__}
    finally:
        # Remove only the disposable DB sandbox; preserve its content-free diagnostic JSONL.
        shutil.rmtree(db_dir, ignore_errors=True)

def main() -> int:
    parser = argparse.ArgumentParser(description="NovelForge local automated and semi-automated test runner")
    parser.add_argument("--suite", choices=("quick", "full"), default="full")
    parser.add_argument("--output-dir", help="diagnostic output folder (default: data/local_test_runs)")
    parser.add_argument("--live-generation", action="store_true",
                        help="opt in to a real KoboldCPP/provider request using a temporary disposable DB")
    parser.add_argument("--skip-ui-server-check", action="store_true")
    parser.add_argument("--interactive-manual", action="store_true",
                        help="run the guided Windows/browser checklist and record each manual result")
    args = parser.parse_args()

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    base = Path(args.output_dir).expanduser() if args.output_dir else ROOT / "data" / "local_test_runs"
    base.mkdir(parents=True, exist_ok=True)
    out_dir = base / ("local-test-" + stamp)
    out_dir.mkdir(parents=True, exist_ok=False)

    run_started_at = datetime.now(timezone.utc)
    report = {
        "schema_version": "1.0",
        "created_at": run_started_at.isoformat(),
        "suite": args.suite,
        "environment": {
            "os": platform.platform(),
            "architecture": platform.machine(),
            "python": platform.python_version(),
            "node_available": bool(shutil.which("node")),
            "provider_id": os.environ.get("NOVELFORGE_PROVIDER", "koboldcpp"),
            "connect_timeout_seconds": os.environ.get("KOBOLDCPP_CONNECT_TIMEOUT", "10"),
            "read_timeout_seconds": os.environ.get("KOBOLDCPP_READ_TIMEOUT", "180"),
        },
        "checks": [],
        "manual_checklist": MANUAL_CHECKLIST,
        "manual_tests": [{**case, "status": "not_run", "note": ""} for case in GUIDED_MANUAL_CASES],
    }

    vendor = verify_vendor_assets()
    report["checks"].append({"name": "Local Markdown vendor integrity", **vendor})
    print("[%s] Local Markdown vendor integrity" % vendor["status"].upper())

    py_compile_targets = [
        "novelforge_runtime/cli.py", "novelforge_runtime/runtime.py",
        "novelforge_runtime/koboldcpp_client.py", "novelforge_runtime/providers.py",
        "novelforge_runtime/diagnostics.py", "novelforge_runtime/web.py",
        "novelforge_runtime/agent_roles.py", "novelforge_adapter/__init__.py",
    ]
    commands = [
        python_step("Python compile", "-m", "py_compile", *py_compile_targets, "tools/local_test_runner.py"),
        python_step("Test lint gate", "tools/lint_gate.py"),
        python_step("Local test runner self-tests", "tests/test_local_test_runner.py"),
        python_step("Windows launcher contract", "tests/test_windows_launcher.py"),
        python_step("Standalone Runtime and diagnostics", "tests/test_standalone_runtime.py"),
        python_step("Provider registry and configuration", "tests/test_provider_runtime.py"),
        python_step("SSE streaming and cancellation", "tests/test_provider_streaming.py"),
        python_step("Standalone UI and API", "tests/test_standalone_web.py"),
    ]
    if args.suite == "full":
        commands.extend([
            python_step("Agent Roles", "tests/test_agent_roles.py"),
            python_step("Agent Report persistence", "tests/test_agent_reports.py"),
            python_step("Canon Proposal workflow", "tests/test_canon_proposals.py"),
            python_step("SQLite backup and restore", "tests/test_standalone_backup.py"),
            python_step("Runtime profiles", "tests/test_runtime_profiles.py"),
            python_step("Authoring lists", "tests/test_authoring_lists.py"),
            python_step("Declared continuity", "tests/test_declared_continuity.py"),
            python_step("Editorial review", "tests/test_editorial_review.py"),
            python_step("Writing hierarchy API", "tests/test_writing_hierarchy_api.py"),
            python_step("Behavioral runner contract", "tests/test_behavioral_runner_contract.py"),
            python_step("Strict raw output contract", "tests/test_output_contract_raw.py"),
            python_step("Adapter output validation", "tests/test_output_contract_adapter.py"),
            python_step("SillyTavern worker bridge", "tests/test_sillytavern_worker.py"),
            python_step("Schema migration", "tests/test_adapter_015_migration.py"),
            python_step("Writing hierarchy 0.1.7", "tests/test_adapter_017_writing_hierarchy.py"),
            python_step("Writing state 0.1.8", "tests/test_adapter_018_writing_state.py"),
            python_step("Writing drafts 0.1.9", "tests/test_adapter_019_writing_drafts.py"),
            python_step("Writing Context Builder 0.1.10", "tests/test_adapter_0110_writing_context.py"),
            python_step("Source provenance", "tests/test_adapter_015_provenance.py"),
            python_step("Branch Manager", "tests/test_adapter_016_branch_manager.py"),
            python_step("Swipe integrity", "tests/test_swipe_integrity.py"),
            python_step("SQLite store recovery", "tests/test_sqlite_store_recovery.py"),
            python_step("Freeform triggers and search", "tests/test_freeform_triggers_and_search.py"),
            python_step("Multilingual search", "tests/test_multilingual_search.py"),
            python_step("Morphology", "tests/test_morphology.py"),
            python_step("Analytics", "tests/test_analytics.py"),
            python_step("MCP stdio adapter", "tests/test_mcp_server.py"),
            python_step("Complete regression suite", "test_novelforge_complete.py", timeout=900),
            python_step("Markdown HTML safety (nh3, dev-only)", "tests/test_markdown_html_safe.py"),
            python_step("Markdown preview E2E (Playwright, dev-only)", "tests/test_markdown_preview_e2e.py"),
            python_step("Compatibility checker", "compat_check.py"),
            python_step("Contract smoke check", "contract_smoke_check.py"),
        ])

    node = shutil.which("node")
    if node:
        commands.append(python_step("UI JavaScript syntax and module contracts", "tests/test_authoring_ui_js.py"))
        js_files = [
            "novelforge_runtime/web/vendor/marked-18.4.0.umd.js",
            "novelforge_runtime/web/vendor/purify-3.5.1.min.js",
        ]
        for js_file in js_files:
            commands.append(("JavaScript syntax: " + Path(js_file).name, [node, "--check", js_file], 30, None))
    else:
        report["checks"].append({"name": "Node.js syntax checks", "status": "skipped", "reason": "Node.js is not installed"})

    for name, command, timeout, env in commands:
        report["checks"].append(run_step(name, command, out_dir, timeout=timeout, env=env))

    markdown_test = ROOT / "tests" / "test_markdown_preview_security.cjs"
    markdown_checks = []
    if markdown_test.is_file() and node:
        probe = subprocess.run([node, "-e", "require.resolve('jsdom')"], cwd=ROOT, capture_output=True)
        if probe.returncode == 0:
            markdown_checks.append(run_step("Markdown DOM/XSS security tests (jsdom, legacy)",
                                             [node, str(markdown_test)], out_dir, timeout=120))
    report["checks"].extend(markdown_checks)
    if not args.skip_ui_server_check:
        report["checks"].append({"name": "Running local UI health endpoint", **check_local_ui_server()})
    if args.live_generation:
        report["checks"].append({"name": "Live provider streaming generation + Candidate SQLite read-back",
                                 **live_generation_smoke(out_dir)})

    if args.interactive_manual:
        report["manual_tests"] = collect_manual_results(GUIDED_MANUAL_CASES)

    diagnostics_source = Path(os.environ.get("NOVELFORGE_DIAGNOSTICS_PATH", str(DEFAULT_DIAGNOSTICS))).expanduser()
    diagnostics_export = export_diagnostics(diagnostics_source, out_dir / "runtime_diagnostics_sanitized.jsonl", run_started_at=run_started_at)
    report["diagnostics_export"] = diagnostics_export
    report["summary"] = {
        "passed": sum(1 for x in report["checks"] if x["status"] == "passed"),
        "failed": sum(1 for x in report["checks"] if x["status"] == "failed"),
        "timeout": sum(1 for x in report["checks"] if x["status"] == "timeout"),
        "warning": sum(1 for x in report["checks"] if x["status"] == "warning"),
        "skipped": sum(1 for x in report["checks"] if x["status"] == "skipped"),
        "manual_passed": sum(1 for x in report["manual_tests"] if x["status"] == "passed"),
        "manual_failed": sum(1 for x in report["manual_tests"] if x["status"] == "failed"),
        "manual_skipped": sum(1 for x in report["manual_tests"] if x["status"] == "skipped"),
        "manual_not_run": sum(1 for x in report["manual_tests"] if x["status"] == "not_run"),
    }
    report["overall"] = "failed" if (report["summary"]["failed"] or report["summary"]["timeout"]
        or report["summary"]["manual_failed"]) else (
        "passed_with_warnings" if (report["summary"]["warning"] or report["summary"]["skipped"]
        or report["summary"]["manual_skipped"]) else "passed"
    )
    (out_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    bundle = base / (out_dir.name + ".zip")
    with zipfile.ZipFile(bundle, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for item in sorted(out_dir.iterdir()):
            if item.is_file():
                archive.write(item, arcname=out_dir.name + "/" + item.name)
    print("")
    print("Overall: " + report["overall"])
    print("Automated: passed {passed}; failed {failed}; timeout {timeout}; warning {warning}; skipped {skipped}".format(**report["summary"]))
    print("Manual: passed {manual_passed}; failed {manual_failed}; skipped {manual_skipped}; not run {manual_not_run}".format(**report["summary"]))
    print("Report: " + str(out_dir / "report.json"))
    print("Bundle: " + str(bundle))
    return 1 if report["overall"] == "failed" else 0

if __name__ == "__main__":
    raise SystemExit(main())

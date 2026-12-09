# NovelForge — Local Testing & Diagnostics (2026-12-05)

## Purpose

Provide one repeatable Windows entry point for local validation of the standalone Authoring UI, Runtime, Candidate lifecycle, Markdown Preview and KoboldCPP connection. Automated checks must not modify the user's real manuscript database. Real model calls are opt-in and run against a disposable SQLite database.

## Current audit: what already exists

### Debug mode and health-check scope

There is currently no separate `NOVELFORGE_DEBUG=1` switch. The privacy-limited technical diagnostics logger is always attached to the Runtime provider; it is bounded and does not record prompt or manuscript content. Use `NOVELFORGE_DIAGNOSTICS_PATH` or CLI `--diagnostics` to change the output location. A verbose mode that captures prompts, contexts or generated prose is intentionally not part of the design.

The launcher menu's basic **Check selected model provider and local files** action / CLI `health` checks the provider's model-list endpoint and reports core/registry file existence. It is not a complete database + generation integration test. The running UI's `/api/health` also exercises Adapter branch listing; the optional live test goes further by initializing an isolated database, generating once, and reading the Candidate back from SQLite.

### Focused diagnostic capture

There is deliberately no verbose `DEBUG=1` mode: operational diagnostics are already enabled by default and are restricted to safe metadata. To keep a test session separate from everyday logs, set a dedicated path before starting NovelForge and run the launcher from the same command window:

```bat
set NOVELFORGE_DIAGNOSTICS_PATH=%CD%\data\runtime_diagnostics_test.jsonl
call novelforge_menu.bat
```

Run the test runner from that same command window so it exports the same log:

```bat
python tools\local_test_runner.py --suite full --interactive-manual
```

Alternatively, pass `--diagnostics <file>` to the Runtime CLI. Do not enable prompt/body logging; it is intentionally unsupported.

### Runtime diagnostics already implemented

- `novelforge_runtime/diagnostics.py` — bounded, privacy-preserving JSONL logger.
- Default path: `data/runtime_diagnostics.jsonl`; override with `NOVELFORGE_DIAGNOSTICS_PATH` or CLI `--diagnostics`.
- Maximum active log size: 512 KiB, with one rotated `.1` file.
- Best-effort writes: a diagnostics I/O failure must not interrupt generation.
- `/api/health` exposes a recent diagnostic snapshot to the local UI.
- Provider events include generation start/completion/cancellation/failure, elapsed time, request UID, model, endpoint host, HTTP status and error type.
- Existing tests cover prompt/output exclusion, URL credential/query scrubbing and logger write failure.

### Additional stage tracing added in this checkpoint

- `runtime_generation_started`
- `runtime_context_built` — token estimate, block count and dropped-block count only
- `runtime_candidate_persisted`
- `runtime_generation_failed` — stage and exception type only
- `runtime_generation_cancelled` — stage and cancellation marker
- `provider_health_passed` / `provider_health_failed` — provider `/models` reachability, elapsed time, HTTP status and exception type only
- `web_server_started` / `web_server_stopped` — loopback host/port, provider/profile and lifecycle stage
- `api_request_failed` — Web API route, HTTP status, exception type and stage
- `ui_error` — browser error/unhandled rejection/API failure/early asset-load failure type, source filename only, line/column and HTTP status where relevant

The UI reports only allowlisted event types to the loopback-only `/api/diagnostics/ui` endpoint. Error messages, stacks, source paths, prompts and response bodies are not sent. Metadata may include provider, model, profile, stream flag, target type, task, stage and result kind. Endpoint logging/export now keeps only scheme + host + port; path, username/password and query parameters are excluded.

**Never log:** prompts, assembled system/context messages, manuscript prose, generated output, Candidate text, Agent Report bodies, HTTP request/response bodies, API keys, Authorization headers, cookies or full provider config.

### Existing gaps (do not mistake these for implemented features)

- `modules/diagnostics-bootstrap.js` is loaded as a classic same-origin script before vendor files and `app.js`; it captures external script/module/style load failures by basename, even if the app module never starts. `modules/api.js` then captures runtime errors, unhandled promise rejections, API network failures and non-2xx API responses. If the bootstrap itself fails or the browser blocks all scripts, DevTools remains the source of truth.
- Exceptions handled by the Web API error path are logged with route/status/type. Deliberate direct 404 responses and failures before the local server is reachable may not produce a structured event.
- This runner's live-provider option verifies a successful generation and SQLite Candidate read-back in a disposable database. It does **not** yet automate the timing-sensitive cancel-during-live-generation/retry scenario.
- Browser visual checks, DevTools Console/Network review and real KoboldCPP cancellation remain human-confirmed gates.

## Entry points

### Windows — recommended

Double-click `local_test_runner.bat` and choose:

1. **Quick checks** — compile + focused Runtime/provider/UI/launcher tests; no model generation.
2. **Full checks** — broader automated regression and diagnostic export; no model generation.
3. **Full + LIVE streaming provider generation** — same full checks plus one real streaming request to the configured provider. The live test uses a disposable DB and removes it afterward.
4. **Full + guided manual checklist** — full automation, then 31 guided Windows/browser cases. For each case choose P (pass), F (fail) or S (skip), then optionally enter a short evidence note. Results are saved in `report.json`.
5. **Full + LIVE + guided** — combines the real streaming provider smoke with the 31 guided manual cases.

Option 3 sends a short neutral prompt to the configured model and consumes inference time/VRAM. It never points at the user's configured story DB. Do not run it while the model server is still loading.

### Command line

From the repository root:

```bat
python tools\local_test_runner.py --suite quick
python tools\local_test_runner.py --suite full
python tools\local_test_runner.py --suite full --live-generation
python tools\local_test_runner.py --suite full --interactive-manual
python tools\local_test_runner.py --suite full --live-generation --interactive-manual
```

Useful optional flags:

- `--skip-ui-server-check` — do not probe an already-running local UI.
- `--interactive-manual` — run and record the 31-case guided manual validation matrix. Each case is stored as `not_run`, `passed`, `failed` or `skipped`; a manual failure makes the overall result fail.
- `--output-dir <folder>` — choose where reports are written.

No dependencies are installed by the runner. The Markdown security gate is two-layer and dev/test-only: `tests/test_markdown_html_safe.py` (fast `nh3` layer; auto-extracts the DOMPurify allowlist from `modules/markdown.js`) plus `tests/test_markdown_preview_e2e.py` (Playwright/Chromium real-browser layer under the production CSP via the loopback server). Both are in the `full` suite and report **SKIPPED** (not silently passed) when `nh3`/Chromium is unavailable. CI installs `nh3`+Playwright and Chromium explicitly. The legacy jsdom test (`tests/test_markdown_preview_security.cjs`) remains a CI-only extra, never a local gate.

## Before testing on Windows

1. Use the current working branch build; do not mix old files from another release.
2. Confirm Python 3.10+ is on PATH.
3. Confirm the required project files exist: `NovelForge_v2.2.4.json`, `novelforge_fields.registry.json`, provider config if used, and Runtime profile file if customized.
4. Start KoboldCPP and wait until the model is fully loaded.
5. Confirm the configured API base is normally `http://127.0.0.1:5001/v1`.
6. Keep `KOBOLDCPP_CONNECT_TIMEOUT=10` and `KOBOLDCPP_READ_TIMEOUT=180` unless the local machine/model requires a deliberate change.
7. Start NovelForge through `novelforge_menu.bat`. The UI must remain loopback-only at `127.0.0.1`.
8. Do not run destructive acceptance/rejection checks on the only copy of a real manuscript. Use a disposable branch and create a backup first.

## Automated test coverage

The runner performs:

- Python compilation for Runtime, provider, diagnostics, Web API, Adapter and the local test runner itself.
- Local test-runner self-tests, including secret redaction, diagnostic rotation/export and guided checklist result recording.
- Windows launcher contract tests.
- Standalone Runtime tests, including cancellation and diagnostics.
- Provider registry/configuration and provider transport tests.
- Real-socket SSE streaming/cancellation regression tests (mock/local test server, not a live KoboldCPP inference).
- Standalone Web API tests.
- UI module syntax and module contract checks.
- Markdown vendor file size/SHA-256 checks against `vendor/vendor-manifest.json`.
- In full mode: Agent Roles, Agent Report persistence, Canon Proposal, SQLite backup/restore, Runtime profiles, authoring lists, continuity, editorial review, output contract, migration, provenance, complete regression, compatibility and contract smoke checks.
- Node syntax checks for the pinned local vendor scripts when Node is installed.
- Optional current UI `/api/health` check if a server is already running.
- Optional live **streaming** generation + Candidate persistence/read-back in a temporary SQLite sandbox. This tests the actual configured provider's `/models` health and streaming chat path; it is not a live cancellation test.

A passing automated suite does not prove browser rendering, GPU inference quality, or real socket cancellation against the currently loaded KoboldCPP model.

## Manual Windows/browser checklist

Run these after automated checks. Use a disposable branch/document for anything that creates or accepts a Candidate.

### A. Startup and connectivity

- [ ] Double-click `novelforge_menu.bat`; Python starts without a traceback.
- [ ] Browser opens `http://127.0.0.1:8765`.
- [ ] UI status reports Adapter ready and KoboldCPP connected.
- [ ] Runtime diagnostics panel opens and displays structured events.
- [ ] No credentials, prompt text, context text or manuscript text appear in diagnostics.
- [ ] Refresh does not duplicate requests or break the current selection.

### B. Three-panel UI and state

- [ ] Navigator, writing editor and Inspector all render.
- [ ] Resize left and right splitters; verify minimum/maximum widths.
- [ ] Collapse/restore Navigator and Inspector; test Zen mode.
- [ ] Switch Obsidian/Paper/Sepia themes.
- [ ] Reload the page; verify theme, pane sizes and selected session restore correctly.
- [ ] Switch branch and target during an active request; stale output must not overwrite the newly selected target.
- [ ] (2026-12-10 addendum) Compact header: provider badge dot/label states, `#connection.sr-only` present, diagnostics under `<details class="header-diagnostics">`.
- [ ] (2026-12-10 addendum) Pane toggles `#toggleNavigator`/`#toggleInspector` sync `aria-expanded`, localized labels and restore-chip visibility; collapsed restore chips sit at the writing-pane edge without pushing the title.
- [ ] (2026-12-10 addendum) Candidates tab: frameless wrapper, draft cards `8px 10px`, list preview clamped to 4 lines, single preview in serif `14px/1.6` with transparent background; side-pane controls compact (13px/30px) while Inspector tabs stay 11px/28px.
- [ ] (2026-12-10 addendum) Editor toolbar wraps by groups with natural vendor sizes (no 44px clamp, no horizontal scroller) at 390px width; dark sheet presets (`slate`/`oled`) and Obsidian app theme make vendor menus/dialogs dark.

### C. Writing and Candidate integrity

- [ ] Create a disposable branch and Freeform document.
- [ ] Open Context Preview; verify estimated token budget, included blocks and dropped records are plausible and no unrelated branch content is included.
- [ ] Switch Runtime profiles; verify the active profile and sampling parameters match the selected profile.
- [ ] Run Planner and Writer Agent Roles; verify Writer creates a Candidate while review roles return reports only.
- [ ] Run a short Agent Pipeline; verify stages are sequential, progress is visible and cancellation stops remaining stages.
- [ ] Generate a short Candidate; verify the Candidate appears in the correct target.
- [ ] Verify generation alone does not alter the accepted manuscript.
- [ ] Inspect unified and side-by-side Diff; additions/deletions and line markers must remain aligned.
- [ ] Accept a test Candidate once; verify accepted manuscript and state version change exactly once.
- [ ] Reject a separate test Candidate; verify accepted manuscript does not change.
- [ ] Create a manual revision and verify parent/child Candidate history.
- [ ] Restart NovelForge and verify Candidate history persists.

### D. Real KoboldCPP streaming, timeout and cancellation

- [ ] Run one normal generation with the expected model/profile.
- [ ] Run a longer generation; observe that progress updates continue and the UI remains responsive.
- [ ] Cancel while generation is actively waiting for output, not after it has already completed.
- [ ] Verify UI returns to an idle/recoverable state and diagnostics contain cancellation events for the same request UID.
- [ ] Verify no partial Candidate was persisted/accepted from the cancelled request.
- [ ] Retry on the same target; verify exactly one new Candidate is created and no stale cancelled response appears.
- [ ] Temporarily stop KoboldCPP and retry a request; verify a connection error is visible and logged without crashing the UI.
- [ ] Restart KoboldCPP and confirm a subsequent request succeeds.
- [ ] If testing timeout behavior, distinguish connect timeout (10 s) from socket inactivity/read timeout (180 s); do not confuse a long but active generation with a stalled socket.

### E. Markdown Preview and security

- [ ] Open a saved Agent Report and an unsaved Agent Report.
- [ ] Plain text is the initial/default mode.
- [ ] Preview / Plain text toggle works repeatedly without losing the report.
- [ ] Headings, lists, tables, blockquotes, links and code blocks render.
- [ ] Long reports and narrow/mobile layout do not overflow horizontally.
- [ ] Raw HTML is inert text; scripts do not execute.
- [ ] SVG, MathML, iframe, form controls and Markdown images do not render.
- [ ] `javascript:`, `data:`, `vbscript:` links are not clickable.
- [ ] Missing vendor/sanitizer behavior fails closed to plain text.

### F. Browser DevTools

- [ ] Console has no uncaught exceptions or unhandled promise rejections.
- [ ] No CSP violations.
- [ ] No 404/500 responses for `app.js`, `modules/*.js`, `vendor/*.js` or `style.css`.
- [ ] No unexpected CDN, analytics or third-party network requests.
- [ ] No mixed-content or insecure-origin warnings.

### G. Shutdown and artifacts

- [ ] Close the browser tab and stop the server with Ctrl+C.
- [ ] Python process exits normally.
- [ ] `data/runtime_diagnostics.jsonl` remains valid JSONL.
- [ ] Run the test runner once more after reproducing an issue to capture the latest diagnostics.
- [ ] Review the report before sharing it; do not share DB files, provider JSON, API keys, manuscript exports or raw screenshots containing private content.

## Guided semi-automated validation

The Windows runner's options 4 and 5 execute `GUIDED_MANUAL_CASES` from `tools/local_test_runner.py`. There are 31 numbered cases (M01–M31), each with:
- area and test title;
- exact actions to perform;
- expected result;
- recorded status (`passed`, `failed`, `skipped`, or `not_run`);
- optional evidence/note (redacted and length-limited).

The matrix covers startup, KoboldCPP readiness, Runtime/browser diagnostics, log export/rotation, three-panel UI, navigation races, Context Builder, profiles, Agent Roles/Pipeline, Candidate/Canon safety, live streaming, cancellation/retry, provider disconnect/recovery, Markdown Preview/XSS, CSP/network policy and clean shutdown.

**Important:** the guided runner does not pretend to inspect a browser visually. It pauses and asks the tester to perform each action, then records the tester's result. For failures, put only a short symptom and request UID in the evidence note; do not paste prompts, generated prose, API keys or full stack traces.

The `report.json` summary separates automated checks from manual outcomes. A failed manual case changes the overall result to `failed`; skipped manual cases produce `passed_with_warnings`. If guided mode was not selected, manual cases remain `not_run` and are not counted as automated passes.
## Output bundle

Default output folder:

`data/local_test_runs/local-test-YYYYMMDD-HHMMSS/`

Expected files:

- `report.json` — machine-readable PASS/FAIL/SKIPPED summary, 31 guided manual cases with statuses/evidence, and automated/manual totals.
- `step_*.log` — bounded test output, with common secret patterns and user-home paths redacted.
- `runtime_diagnostics_sanitized.jsonl` — allowlisted diagnostics; endpoint path and credentials removed; includes both active and rotated `.1` log when present.
- `live_runtime_diagnostics.jsonl` — present only after optional live-provider test; generated from the privacy-safe Runtime logger.
- `local-test-YYYYMMDD-HHMMSS.zip` — shareable report bundle.

The runner does not include the story DB, provider configuration, API keys, prompt/context, raw model output or Candidate contents. The live streaming generation's raw text is held in process memory only long enough to verify non-empty output and Candidate persistence; it is not written into the report.

## Result interpretation

- **PASSED** — all executed automated checks passed.
- **PASSED WITH WARNINGS** — no hard failures, but some optional checks were skipped or the UI/provider was unavailable.
- **FAILED** — at least one automated check failed or timed out. Open the matching `step_*.log` and correlate the request UID with the sanitized JSONL events.
- **SKIPPED** — a check could not run in this environment (for example `nh3`/Playwright Chromium is not installed locally, or the UI server was not started). A skipped check is not a pass.

Do not treat the runner's overall PASS as a substitute for the manual checklist sections C–F.

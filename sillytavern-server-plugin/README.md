# SillyTavern 1.19.1 server bridge

This folder is a server-side plugin for the NovelForge repository. It starts one persistent Python worker and exposes authenticated same-origin routes under /api/plugins/novelforge.

## Installation

1. Place the server-plugin directory (the folder containing `index.mjs` and `package.json`) at `plugins/novelforge` in SillyTavern, so `plugins/novelforge/index.mjs` exists. The ST plugin loader only scans one level deep (`plugins/<dir>/index.mjs` or `plugins/<dir>/package.json` `main`), so copying the whole repository into `plugins/novelforge` (which nests `index.mjs` under `sillytavern-server-plugin/`) will not load. Copy/symlink the contents of `sillytavern-server-plugin/` into `plugins/novelforge/` while testing on the isolated development branch.
2. Ensure Python 3.10+ is available to the ST server process. On Windows, set NOVELFORGE_PYTHON if the executable is not named python.
3. In SillyTavern config.yaml, enable `enableServerPlugins: true`. Server plugins are disabled by default in ST 1.19.1. Enabling server plugins permits trusted server-side code to execute inside the ST process; install only code you trust.
4. Restart SillyTavern. The plugin creates its SQLite database under DATA_ROOT/novelforge/novelforge.sqlite3 by default.

Optional environment overrides:
- NOVELFORGE_PYTHON: Python executable
- NOVELFORGE_DB_PATH: SQLite database path
- NOVELFORGE_REGISTRY_PATH: field Registry JSON path

## API

- GET /api/plugins/novelforge/health
- POST /api/plugins/novelforge/rpc with { op, args }

The route is mounted by the ST server plugin loader after its login middleware. Browser requests must use ST's same-origin request headers, including its CSRF token. Do not expose this route on a public interface or add CORS.

## Worker model

- One persistent Python worker owns the SQLite Adapter connection.
- Requests use newline-delimited JSON over stdin/stdout; stderr is reserved for diagnostics.
- The worker serializes operations and never starts a model or makes cloud requests.
- Only explicitly allowlisted operations are accepted.
- The browser must never access the SQLite file directly. The allowlisted operations include strict RP orchestration, Freeform and Scene/Chapter Candidate creation, target discovery, Candidate listing/review/rejection/acceptance, and message/swipe lifecycle notifications.

## Current limitation

This is the local backend bridge. The opt-in browser extension lives in the sibling sillytavern-extension folder and provides target selection, Candidate list/review controls, chat/swipe identity tagging and event wiring. Neither part has yet been runtime-tested inside a running ST 1.19.1 instance; the integration is not considered production-verified until the capture lifecycle acceptance tests in docs/SILLYTAVERN_1_19_1_INTEGRATION_AUDIT.md pass.
# NovelForge model providers

NovelForge Runtime uses a provider-neutral contract: a provider implements
`chat(messages, model, profile, stream, on_update, cancel_event, request_uid)`,
`health()`, and `cancel(request_uid)`. Runtime, Context Manager, Candidates,
and future Agent Roles consume this contract rather than a KoboldCPP-specific API.

## Built-in transports

- **KoboldCPP** — preserved as the default and backward-compatible client, including its additional sampling controls.
- **OpenAI-compatible Chat Completions** — supports compatible endpoints such as OpenAI, OpenRouter, LM Studio, llama.cpp server, vLLM, and Ollama's OpenAI-compatible endpoint. Other compatible hosts can be added by editing `data/providers.json`.

Provider configuration example: copy `data/providers.example.json` to `data/providers.json`, then set `NOVELFORGE_PROVIDER` to the chosen provider id. The Windows launcher has an **Edit model providers** menu item.

Example environment setup (PowerShell or Windows user environment; do not put secrets in JSON or BAT files):

- `OPENAI_API_KEY` for the OpenAI entry.
- `OPENROUTER_API_KEY` for the OpenRouter entry.

For other compatible services, set `base_url`, `model`, and optionally `api_key_env`, `headers`, `chat_path`, and `models_path`. Provider JSON contains only the name of the secret environment variable, never the secret itself.

### Role routing (`role_routing`, Phase 6)

`data/providers.json` may declare an optional top-level `role_routing` object mapping Agent Role ids (`writer`, `planner`, `continuity_editor`, `line_editor`, `reader`) to provider ids:

```json
"role_routing": { "writer": "koboldcpp", "continuity_editor": "openrouter" }
```

- Roles without an entry, or entries naming unknown providers, fall back to the active provider (`active` / `NOVELFORGE_PROVIDER` / `koboldcpp`). Malformed structures (non-object, non-string keys/values) fail startup with a configuration error instead of silently mis-routing.
- Report roles call their routed client/model directly; the `writer` role runs on a per-request clone of the runtime with the routed client/model, so the shared runtime is never mutated. Routed provider/model are recorded in the role result (`provider`, `model`, `routed_provider`).
- Plain generation (`/api/generate`, CLI `generate`) always uses the active provider; routing applies to Agent Roles only.
- API keys still come only from `api_key_env` environment variables.

### System prompt language (`system_prompt_lang`, Phase 6 infrastructure)

Each provider entry may set `"system_prompt_lang": "en" | "zh"` (default `en`). NovelForge Core 2.2.4 and Agent Role instructions ship in English; this field records the provider's prompt-language choice for future `zh` content profiles (useful for Qwen/DeepSeek/GLM endpoints) but does not yet render translated prompts. It never interacts with the browser UI language or the prose `output_lang` contour, and Output Contract keys stay English under any value. Invalid values fail provider loading.

Use the same sampling profile format across providers. The strict default (a generic OpenAI-compatible client with `native_parameters` off) sends only the common parameters and omits KoboldCPP-only controls such as `top_k`, `min_p`, DRY, XTC (`xtc_threshold`, `xtc_probability`), Dynatemp (`dynatemp_range`, `dynatemp_exponent`), `ignore_eos`, `stop` and `seed`, so they do not break hosted APIs that reject unknown fields. The **Direct** transport is different: it forwards the full sampling/reasoning profile (including `min_p`, `top_k`, `reasoning_effort`, `chat_template_kwargs`, `thinking_budget`, `cache_prompt`, DRY/XTC/Dynatemp) to the server while still omitting the KoboldCpp-only `genkey` abort tag. `reasoning_effort` accepts `none`, `minimal`, `low`, `medium`, `high` or `xhigh`, and `reasoning_trigger` selects the dialect (`api_effort`, `template_kwargs`, `slash_think`, `tag_think`, `budget`); hybrid reasoning models such as Qwen3/4 and Gemma 4 use `none`/`minimal` to disable or minimise thinking).

## KoboldCpp upstream compatibility note (checked 2026-12-05)

The latest published KoboldCpp release checked for this project is **1.126** (released 2026-12-04; previous 1.125.1 on 2026-11-22) ([official release notes](https://github.com/LostRuins/koboldcpp/releases)). Its OpenAI-compatible Chat Completions endpoint remains `/v1/chat/completions`, with the base URL normally set to `http://127.0.0.1:5001/v1`. KoboldCpp's official connection guide documents this endpoint and Bearer-token handling for `--password` ([connect apps](https://koboldcpp.net/src/content/docs/docs/api/connect-apps.mdoc), [API endpoints](https://koboldcpp.net/src/content/docs/docs/api/endpoints.mdoc)).

KoboldCpp 1.126 notes worth knowing for local setups:
- New textgen models including **Qwen4-35B-A3B** and Ergo. Qwen4 is usually shipped in two parts (`00001` = model, `00002` = engram); both are required, and the engram can be swapped by renaming the `00002` file.
- The GUI context slider was raised to **512k** tokens; large-context models no longer assume a 4k/8k window.
- Fixes for **Jinja explicit EOS handling** and Jinja text parsing, plus **developer role** support — relevant when a Jinja chat template is enabled.
- Improved Ollama compatibility and tool-capability reporting.

The client sends the sampling fields present in the active profile — the strict default omits native-only ones, while the Direct transport forwards them all — so older KoboldCpp builds simply ignore unknown keys. The client does not require any 1.126-only endpoint.

### Cancellation and context reporting (KoboldCpp)

- `genkey` is sent only when `native_parameters` is active (KoboldCPP/native transports); the Direct transport forwards the full profile but never sends `genkey`. When `native_parameters` is active, the client tags each request with `genkey: <request_uid>`. On **Cancel** it calls `super().cancel()` (poll-loop event) and then best-effort `POST /api/extra/abort` with `{"genkey": <request_uid>}` (Bearer token when `--password` is set), so KoboldCpp stops GPU work immediately — even during long prompt ingestion before the first token — and only for that request under `--multiuser`.
- `version_info()` also reads `GET /api/extra/true_max_context_length` (no password) and exposes it as `max_context_length` in `/api/health`, so the UI can warn when `context_budget + max_tokens` would exceed the loaded model's real context (KoboldCpp silently truncates the prompt start otherwise).

KoboldCpp also exposes an Anthropic-compatible `/v1/messages` endpoint in current releases. NovelForge does **not** yet implement that native protocol transport; the current KoboldCpp client uses Chat Completions. This is a future transport option, not a reason to make KoboldCpp or SillyTavern mandatory.

## Compatibility boundary

This first provider-neutral milestone covers OpenAI-compatible Chat Completions endpoints and keeps KoboldCPP fully supported. Native Anthropic Messages, Google Generative Language, and other non-OpenAI protocols require dedicated transport adapters; they are not falsely treated as OpenAI-compatible. The Runtime contract is ready for those adapters, but they are not included in this milestone yet.

API keys are read at process start. Restart NovelForge after changing provider selection or environment variables. Health checks may be unavailable on providers that disable the standard `/models` endpoint; generation compatibility is determined by the configured Chat Completions endpoint.

### Read-only provider catalog (§6.4 Stage A)

The Authoring Desk Generate panel shows a collapsed **Model provider** section backed by two read-only endpoints:

- `GET /api/providers` — the sanitized catalog from `data/providers.json` (falling back to `data/providers.example.json`, then the builtin `koboldcpp`). Fields per provider: `id`, `type`, display origin (scheme + host + port only — no path/query/credentials), `model`, `configured`, `active`, `api_key_env_set` (whether a key env var is *named*, never its value), `native_parameters`, and optional sanitized `limit` (`context_tokens`/`max_output_tokens`) and boolean `reasoning`. No secrets ever leave the process: there is no resolved `api_key`, no `Authorization` header, and no token field in the payload.
- `GET /api/providers/models?provider_id=...` — fetches that provider's model list from its configured `models_path` (explicit **Fetch models** action only; never auto-fetched). Model ids are display text only. Unknown provider ids fail closed (404); an unreachable endpoint returns 502 instead of a silent empty list.

Three layers stay separate and never borrow each other's controls: prompt presets (`preset_uid`, §6.2), runtime sampling profiles (`/api/profiles`, `#runtimeProfile`), and the provider/model endpoint (`data/providers.json`). A provider entry may carry optional display metadata — `"limit": {"context_tokens": 128000, "max_output_tokens": 16384}` and `"reasoning": false` — which the catalog surfaces verbatim when valid; it does not change routing or generation.

Hot-swap of the active provider/model from the browser is **Stage B** (§6.4 decisions must be fixed in `Plan.md` first). Until then, changing the endpoint means editing `data/providers.json` (or `NOVELFORGE_PROVIDER`) and restarting NovelForge; the `role_routing` file mapping is unchanged and still feeds Agent Roles only.


## Direct connection profiles (runtime sampling profiles)

Runtime sampling profiles are named, validated parameter sets stored in `data/runtime_profiles.json` and managed from the Authoring Desk **Model parameters** tab (`GET`/`POST /api/profiles`). Built-ins `stable`, `balanced`, `creative` and `precise` are read-only on the backend (`save_profile` rejects them with HTTP 400).

In **Direct** connection mode the profile picker defaults to a built-in; because built-ins cannot be overwritten, **Save profile** persists the edited values under the custom profile `direct_custom`, adds it to the picker and selects it, and promotes it to the runtime's active profile (`runtime.profile` / `runtime.profile_name`) so Generate uses the new parameters immediately. Outside Direct mode, saving refreshes the runtime only when the saved name is the currently active profile. The Direct transport then forwards that profile's full sampling/reasoning set to the server (see the parameter note above) without the KoboldCpp-only `genkey` tag. Delete removes a custom profile; built-ins cannot be deleted.

## Streaming and cancellation verification

`tests/test_provider_streaming.py` exercises the actual urllib/socket transport against a local HTTP SSE fixture. It checks chunk assembly, progress callbacks, and cancellation while the client is blocked waiting for the next SSE chunk. This is stronger than a mocked response test, but it is still not a live-provider test: KoboldCPP, LM Studio, Ollama, OpenRouter and other configured endpoints must be checked separately on the target machine.

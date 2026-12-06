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

Use the same sampling profile format across providers. Standard OpenAI-compatible parameters are sent by default. KoboldCPP-only parameters such as `top_k`, `min_p`, DRY controls, XTC (`xtc_threshold`, `xtc_probability`), Dynatemp (`dynatemp_range`, `dynatemp_exponent`), `ignore_eos`, `stop` and `seed` are sent only by the KoboldCPP transport, so they do not break hosted APIs that reject unknown fields. `reasoning_effort` accepts `none`, `minimal`, `low`, `medium` or `high` (hybrid reasoning models such as Qwen3/4 and Gemma 4 use `none`/`minimal` to disable or minimise thinking).

## KoboldCpp upstream compatibility note (checked 2026-12-05)

The latest published KoboldCpp release checked for this project is **1.126** (released 2026-12-04; previous 1.125.1 on 2026-11-22) ([official release notes](https://github.com/LostRuins/koboldcpp/releases)). Its OpenAI-compatible Chat Completions endpoint remains `/v1/chat/completions`, with the base URL normally set to `http://127.0.0.1:5001/v1`. KoboldCpp's official connection guide documents this endpoint and Bearer-token handling for `--password` ([connect apps](https://koboldcpp.net/src/content/docs/docs/api/connect-apps.mdoc), [API endpoints](https://koboldcpp.net/src/content/docs/docs/api/endpoints.mdoc)).

KoboldCpp 1.126 notes worth knowing for local setups:
- New textgen models including **Qwen4-35B-A3B** and Ergo. Qwen4 is usually shipped in two parts (`00001` = model, `00002` = engram); both are required, and the engram can be swapped by renaming the `00002` file.
- The GUI context slider was raised to **512k** tokens; large-context models no longer assume a 4k/8k window.
- Fixes for **Jinja explicit EOS handling** and Jinja text parsing, plus **developer role** support — relevant when a Jinja chat template is enabled.
- Improved Ollama compatibility and tool-capability reporting.

NovelForge sends only the sampling fields present in the active profile, so older KoboldCpp builds simply ignore unknown keys. The client does not require any 1.126-only endpoint.

### Cancellation and context reporting (KoboldCpp)

- When `native_parameters` is active, the client tags each request with `genkey: <request_uid>`. On **Cancel** it calls `super().cancel()` (poll-loop event) and then best-effort `POST /api/extra/abort` with `{"genkey": <request_uid>}` (Bearer token when `--password` is set), so KoboldCpp stops GPU work immediately — even during long prompt ingestion before the first token — and only for that request under `--multiuser`.
- `version_info()` also reads `GET /api/extra/true_max_context_length` (no password) and exposes it as `max_context_length` in `/api/health`, so the UI can warn when `context_budget + max_tokens` would exceed the loaded model's real context (KoboldCpp silently truncates the prompt start otherwise).

KoboldCpp also exposes an Anthropic-compatible `/v1/messages` endpoint in current releases. NovelForge does **not** yet implement that native protocol transport; the current KoboldCpp client uses Chat Completions. This is a future transport option, not a reason to make KoboldCpp or SillyTavern mandatory.

## Compatibility boundary

This first provider-neutral milestone covers OpenAI-compatible Chat Completions endpoints and keeps KoboldCPP fully supported. Native Anthropic Messages, Google Generative Language, and other non-OpenAI protocols require dedicated transport adapters; they are not falsely treated as OpenAI-compatible. The Runtime contract is ready for those adapters, but they are not included in this milestone yet.

API keys are read at process start. Restart NovelForge after changing provider selection or environment variables. Health checks may be unavailable on providers that disable the standard `/models` endpoint; generation compatibility is determined by the configured Chat Completions endpoint.


## Streaming and cancellation verification

`tests/test_provider_streaming.py` exercises the actual urllib/socket transport against a local HTTP SSE fixture. It checks chunk assembly, progress callbacks, and cancellation while the client is blocked waiting for the next SSE chunk. This is stronger than a mocked response test, but it is still not a live-provider test: KoboldCPP, LM Studio, Ollama, OpenRouter and other configured endpoints must be checked separately on the target machine.

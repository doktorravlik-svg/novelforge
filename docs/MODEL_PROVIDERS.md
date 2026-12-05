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

Use the same sampling profile format across providers. Standard OpenAI-compatible parameters are sent by default. KoboldCPP-only parameters such as `top_k`, `min_p`, and DRY controls are sent only by the KoboldCPP transport, so they do not break hosted APIs that reject unknown fields.

## KoboldCpp upstream compatibility note (checked 2026-12-04)

The latest published KoboldCpp release checked for this project is **1.125.1** ([official release notes](https://github.com/LostRuins/koboldcpp/releases)). Its OpenAI-compatible Chat Completions endpoint remains `/v1/chat/completions`, with the base URL normally set to `http://127.0.0.1:5001/v1`. KoboldCpp's official connection guide documents this endpoint and Bearer-token handling for `--password` ([connect apps](https://koboldcpp.net/src/content/docs/docs/api/connect-apps.mdoc), [API endpoints](https://koboldcpp.net/src/content/docs/docs/api/endpoints.mdoc)).

KoboldCpp also exposes an Anthropic-compatible `/v1/messages` endpoint in current releases. NovelForge does **not** yet implement that native protocol transport; the current KoboldCpp client uses Chat Completions. This is a future transport option, not a reason to make KoboldCpp or SillyTavern mandatory.

## Compatibility boundary

This first provider-neutral milestone covers OpenAI-compatible Chat Completions endpoints and keeps KoboldCPP fully supported. Native Anthropic Messages, Google Generative Language, and other non-OpenAI protocols require dedicated transport adapters; they are not falsely treated as OpenAI-compatible. The Runtime contract is ready for those adapters, but they are not included in this milestone yet.

API keys are read at process start. Restart NovelForge after changing provider selection or environment variables. Health checks may be unavailable on providers that disable the standard `/models` endpoint; generation compatibility is determined by the configured Chat Completions endpoint.


## Streaming and cancellation verification

`tests/test_provider_streaming.py` exercises the actual urllib/socket transport against a local HTTP SSE fixture. It checks chunk assembly, progress callbacks, and cancellation while the client is blocked waiting for the next SSE chunk. This is stronger than a mocked response test, but it is still not a live-provider test: KoboldCPP, LM Studio, Ollama, OpenRouter and other configured endpoints must be checked separately on the target machine.

# SillyTavern 1.19.1 — NovelForge Integration Audit

Audit target: official SillyTavern tag 1.19.1 (still the latest published release checked on 2026-12-05; see [official releases](https://github.com/SillyTavern/SillyTavern/releases)). This is a source-level audit plus a description of the repository bridge; it is not a claim that the extension has been runtime-verified in an installed SillyTavern instance.

## Verified extension surfaces

- Extension modules import getContext() from public/scripts/extensions.js and eventSource/event_types from public/script.js.
- getContext() exposes chat, chatId/getCurrentChatId, saveChat, eventSource/eventTypes, streamingProcessor and messageFormatter.
- getContext().messageFormatter exposes MessageFormatter.addHook().
- MessageFormatter BEFORE_REGEX is synchronous and runs before custom Regex scripts. Its documented input is the raw message text after prompt-bias stripping and before custom Regex rules. It is still before DOMPurify sanitization.
- STREAM_TOKEN_RECEIVED emits the current stream text from StreamingProcessor.generate() before onProgressStreaming() cleans/formats it. The processor stores the same text in this.result and passes it to display processing.
- MESSAGE_RECEIVED is emitted after final message processing and syncMesToSwipe(); its arguments are messageId and generation type.
- MESSAGE_SWIPED emits messageId after the selected swipe has been changed.
- MESSAGE_UPDATED emits messageId after a message update/edit is committed.
- MESSAGE_SWIPE_DELETED emits { messageId, swipeId, newSwipeId }.
- MESSAGE_DELETED emits chat.length after deletion, not the removed message UID or index.
- CHAT_CHANGED is available for resetting per-chat capture state.

## Important non-equivalences

- GENERATE_AFTER_DATA is emitted after request data has been assembled but before the request is sent. It is not a response/raw-output event.
- generateRawData() returns raw API data, but its normal public caller generateRaw() extracts and runs cleanUpMessage() before returning text.
- MESSAGE_RECEIVED is too late to claim byte-for-byte API output: ST has already passed the text through cleanup (stopping strings/name trimming/incomplete sentence handling). It is, however, a stable finalized message event.
- BEFORE_REGEX is the supported public hook for content before custom Regex. It sees ST's stored/cleaned message text, not necessarily the exact provider payload.
- MessageFormatter hooks must be synchronous. Do not perform DB writes, network calls or await inside a formatting hook.

## Recommended capture design

1. During extension init, obtain getContext() and register one BEFORE_REGEX hook through messageFormatter.addHook(). The hook only captures eligible assistant text for messageId >= 0, excluding user/system/reasoning messages, and returns the input unchanged.
2. For streaming generations, listen to STREAM_TOKEN_RECEIVED and associate the latest cumulative text snapshot with the active streamingProcessor.messageId. Replace the previous snapshot; do not concatenate if the payload is cumulative.
3. On MESSAGE_RECEIVED, resolve the final message and swipe identity, prefer the captured stream text as the raw generation source, and retain the BEFORE_REGEX/stored text as a fallback diagnostic only.
4. If no raw stream snapshot exists, mark capture fidelity as stored_pre_regex rather than raw_stream. Strict Candidate creation should either reject this fallback or require an explicit user-approved degraded-capture policy.
5. Run validation and persistence asynchronously from MESSAGE_RECEIVED, never from the synchronous formatter hook.
6. Persist stable NovelForge message_uid and swipe_uid metadata in the corresponding chat message/swipe metadata. Keep the active swipe identity distinct from the message identity.
7. On MESSAGE_UPDATED, advance the message/swipe revision and invalidate the old projection before accepting a new candidate.
8. On MESSAGE_SWIPED, resolve the selected swipe UID and revision; do not reuse the previous swipe's provenance.
9. On MESSAGE_SWIPE_DELETED, recover the deleted swipe UID from the persisted per-message swipe UID map, tombstone only that swipe's projections through on_swipe_delete(), and keep the newly selected swipe active.
10. On MESSAGE_DELETED, reconcile the previously tracked UID set with the current chat array because the event only supplies the new chat length. Tombstone removed message projections by stable UID, not by shifted array index.
11. On CHAT_CHANGED, discard in-memory stream buffers and reload message/swipe UID metadata for the newly selected chat.

## Integration boundary not yet solved

The repository's Python Adapter and SQLite backend are exposed through an optional local HTTP bridge because browser JavaScript cannot import the Python Adapter module directly.

Implemented first bridge option: a SillyTavern server-side plugin route forwards to one persistent Python JSON-lines worker, which owns the Adapter/SQLite connection. ST 1.19.1 mounts server-plugin routes under /api/plugins/<plugin-id> after its login middleware. The plugin remains opt-in because server plugins are disabled by default. The worker is local, persistent and model-free.

Do not create one Python process or one model call per message. The bridge must be persistent, local-only, version-checked, and transaction-aware. Do not expose the SQLite database directly to browser JavaScript. The browser-side extension skeleton is now implemented: opt-in settings, stream/pre-regex capture, per-chat branch and Freeform identity, Candidate creation, and edit/swipe/swipe-delete/message-delete notifications. It still needs runtime testing inside ST 1.19.1 and hardening around non-streaming and unusual generation paths.

## Official source files reviewed

- https://github.com/SillyTavern/SillyTavern/blob/1.19.1/public/scripts/events.js
- https://github.com/SillyTavern/SillyTavern/blob/1.19.1/public/scripts/st-context.js
- https://github.com/SillyTavern/SillyTavern/blob/1.19.1/public/scripts/message-formatter.js
- https://github.com/SillyTavern/SillyTavern/blob/1.19.1/public/script.js
- https://github.com/SillyTavern/SillyTavern/blob/1.19.1/public/scripts/extensions/memory/index.js

## Acceptance tests required before claiming ST integration

- capture source before Regex and prove Regex does not alter the validated raw source;
- streaming cumulative snapshots are not concatenated or duplicated;
- streaming and non-streaming capture paths are distinguished explicitly;
- message/swipe/revision IDs survive reload, edit, swipe, swipe deletion and message deletion;
- middle-message deletion does not tombstone shifted surviving messages;
- chat switch clears capture state and prevents cross-chat writes;
- async Adapter writes occur only after finalized event and are all-or-nothing;
- RP never creates a manuscript Candidate implicitly;
- bridge remains localhost-only and does not call cloud APIs or invoke extra LLM requests.

## Implemented local bridge files

- `sillytavern-server-plugin/index.mjs`: authenticated ST server-plugin routes and persistent worker lifecycle.
- `sillytavern-server-plugin/worker.py`: allowlisted JSONL RPC into the Python Adapter.
- `sillytavern-server-plugin/README.md`: installation, environment variables and security requirements.
- `tests/test_sillytavern_worker.py`: persistent process, health, branch setup, Freeform Candidate and allowlist smoke tests.

CI includes Python worker tests and Node syntax validation. This does not yet test the plugin inside a running SillyTavern instance.


## Frontend extension files

- `sillytavern-extension/manifest.json` and `index.js`: opt-in third-party extension, chat identity, capture and lifecycle hooks.
- `sillytavern-extension/README.md`: installation and capture fidelity notes.
- Candidate metadata now stores `capture_fidelity`; the Adapter does not claim every source is byte-identical provider output.
- Streaming capture uses ST 1.19.1's cumulative STREAM_TOKEN_RECEIVED text snapshot. The fallback is explicitly tagged `stored_pre_regex` or `stored_message_fallback`.


## RP integration behavior

When the extension mode is RP, it uses the same captured source text but calls the strict orchestration operation with explicit state persistence. Valid Events/Tracker Updates and other permitted state blocks are committed atomically; valid prose-only turns remain no-state-change. No Freeform/Scene/Chapter Candidate is created. The worker smoke test verifies RP state writes and zero manuscript drafts.


## Manuscript target selection

The frontend extension now offers Freeform (default), existing Chapter and existing Scene targets. The worker lists branch-story-owned Chapter/Scene objects; the Adapter still enforces ownership when creating a Candidate. Candidate listing, review, rejection and acceptance route to the corresponding Freeform or hierarchical draft manager. This is selection of existing hierarchy only inside the SillyTavern extension; create and manage the hierarchy through the standalone Authoring Desk.


## Upstream release check (2026-12-04)

- SillyTavern 1.19.1 remains the latest published release checked for this audit. Its patch notes emphasize security and robustness fixes, including sanitization of `<style>` blocks in chat/creator notes and validation of user handles in backup/delete endpoints. No newer release-specific extension API migration was identified in the published release list.
- The optional NovelForge bridge remains isolated from the primary writing workflow. The standalone Authoring Desk is the supported full authoring interface; the ST extension is an optional integration layer and still requires a live runtime test against the installed ST 1.19.1 instance.

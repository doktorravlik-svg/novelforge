# SillyTavern NovelForge frontend extension

Install this folder as `public/scripts/extensions/third-party/novelforge` in SillyTavern 1.19.1. The local server bridge in `plugins/novelforge/sillytavern-server-plugin` must also be installed and enabled.

After restarting ST, open Extensions → NovelForge and enable “Capture writing generations as Candidates”. Choose Novel, Co-writer, Universal or RP. RP mode validates and persists allowed state changes through strict orchestration but deliberately creates no manuscript Candidates.

When enabled, the extension:
- creates a stable NovelForge story/branch identity and a default Freeform document identity in the current chat metadata;
- captures streaming output snapshots before ST cleanup when available;
- captures the supported BEFORE_REGEX message text as a fallback and records its lower capture fidelity;
- assigns persistent message and per-swipe UIDs and a per-swipe revision number;
- creates a Candidate for the selected Freeform, Scene or Chapter target after finalized assistant message receipt;
- forwards edit, swipe, swipe-delete and message-delete lifecycle events to the local Adapter;
- never accepts a Candidate automatically and makes no Canon changes during writing Candidate creation;
- in RP mode, persists only validated state-bearing output and does not create manuscript drafts.

Capture fidelity is stored in Candidate metadata:
- stream_snapshot_pre_cleanup: ST's current cumulative stream text before cleanUpMessage/Regex;
- stored_pre_regex: the BEFORE_REGEX formatting-hook text, after ST cleanup but before custom Regex;
- stored_message_fallback: the chat message text if no BEFORE_REGEX snapshot was observed.

The extension includes a basic target selector and Candidate list with explicit Review, Reject and Accept actions. It does not yet provide in-place Candidate editing or a Canon-proposal review UI. It creates a default Freeform document per chat, or writes to the selected existing Scene/Chapter. The Candidate list and Review/Reject/Accept actions work for all three target types.

All API calls are same-origin to /api/plugins/novelforge and use ST request headers. No cloud service or extra model call is used.
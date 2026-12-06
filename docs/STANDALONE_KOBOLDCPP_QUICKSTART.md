# Standalone NovelForge + KoboldCPP — Quick Start

NovelForge now includes a standalone CLI and a loopback-only Authoring Desk UI. Neither requires SillyTavern. KoboldCPP remains the default local provider, while the same Runtime can also use configured OpenAI-compatible endpoints.

## Requirements

- Python 3.10 or newer.
- KoboldCPP running with its OpenAI-compatible Chat Completions API enabled (the current upstream release checked on 2026-12-05 is 1.126; see [official releases](https://github.com/LostRuins/koboldcpp/releases)). Qwen4 models ship in two parts (model `00001` + engram `00002`); load both.
- NovelForge Core JSON and full `novelforge_fields.registry.json`.
- Repository root as the working directory.

If KoboldCPP is started with `--password`, configure the same password as an environment variable and set its name in the selected provider's `api_key_env` field. NovelForge sends it as `Authorization: Bearer ...`; KoboldCPP 1.126 requires the key for text generation endpoints while `/v1/models` remains available without it. See the [official connection guide](https://koboldcpp.net/src/content/docs/docs/api/connect-apps.mdoc).

## 1. Check local services

```powershell
python -m novelforge_runtime --api http://127.0.0.1:5001/v1 health
```

The health command checks KoboldCPP's `/v1/models` endpoint and reports whether Core and Registry files exist.

## 2. Create a story branch and a Freeform document

```powershell
python -m novelforge_runtime init --branch my-story-main --story my-story --chat standalone --title "My Novel"
```

Save the returned `document_uid`; use it as the target in the next command.

## 3. Generate a manuscript Candidate

```powershell
python -m novelforge_runtime generate --branch my-story-main --target-type freeform --target YOUR_DOCUMENT_UID --mode Universal --prompt "Write the opening scene. Establish the location, introduce the protagonist through action, and end with a meaningful change."
```

Default generation profile is local and configurable in `novelforge_runtime/runtime.py`: temperature 0.75, top_p 0.90, top_k 64, min_p 0.06, max_tokens 8192, repetition and DRY controls. These are request defaults, not a claim that a live Gemma 4 generation has been verified.

For streaming output, add `--stream`. The Runtime accumulates the SSE deltas and validates the completed untouched response before Candidate creation.

## 4. Review and accept

```powershell
python -m novelforge_runtime drafts --branch my-story-main --document YOUR_DOCUMENT_UID
python -m novelforge_runtime review --branch my-story-main --document YOUR_DOCUMENT_UID --draft YOUR_DRAFT_UID
python -m novelforge_runtime accept --branch my-story-main --document YOUR_DOCUMENT_UID --draft YOUR_DRAFT_UID
```

Acceptance is explicit. Generation does not auto-accept a Candidate and does not silently persist proposed Canon/Events/INIT/SUMMARY/Scene State.

## 5. Revise a Freeform, Scene or Chapter Candidate

List candidates for a Freeform document or manuscript target:

```powershell
python -m novelforge_runtime drafts --branch my-story-main --document YOUR_DOCUMENT_UID
python -m novelforge_runtime drafts --branch my-story-main --target-type scene --target YOUR_SCENE_UID
```

Generate a Freeform revision from a selected Candidate. The selected draft is injected by the Adapter's bounded Writing Context Builder, and the new Candidate is linked to its parent; the original remains immutable:

```powershell
python -m novelforge_runtime generate --branch my-story-main --target-type freeform --target YOUR_DOCUMENT_UID --task revision --selected-draft YOUR_DRAFT_UID --prompt "Revise for stronger tension while preserving established facts."

# Or revise a Scene/Chapter Candidate by selecting that manuscript target.
python -m novelforge_runtime generate --branch my-story-main --target-type scene --target YOUR_SCENE_UID --task revision --selected-draft YOUR_SCENE_DRAFT_UID --prompt "Revise for stronger tension while preserving established facts."
```

Review or accept/reject the resulting Candidate with the same target identity:

```powershell
python -m novelforge_runtime review --branch my-story-main --target-type scene --target YOUR_SCENE_UID --draft NEW_DRAFT_UID
python -m novelforge_runtime accept --branch my-story-main --target-type scene --target YOUR_SCENE_UID --draft NEW_DRAFT_UID
```

Use `--target-type chapter` for Chapter drafts. For Freeform documents, `--document YOUR_DOCUMENT_UID` is an alias of `--target`.

To make a manual revision, save the edited text as UTF-8 and create a child Candidate; the previous version is preserved:

```powershell
python -m novelforge_runtime edit --branch my-story-main --target-type freeform --document YOUR_DOCUMENT_UID --draft PARENT_DRAFT_UID --content-file .\\revision.txt --reason "manual author revision"
```


## 6. Standalone Authoring Desk UI

Start the local authoring interface from the repository root:

```powershell
python -m novelforge_runtime serve
```

Open `http://127.0.0.1:8765`. The UI works without SillyTavern and uses the configured Runtime provider. It includes project/series/book/arc/chapter/scene hierarchy, Freeform writing, Novel/Co-writer/Universal generation, Candidate review/reject/accept, manual child revisions, Context Pack Inspector, Canon Proposal Review, Continuity declarations and timelines, Event Linking, Impact/Stale Analysis, Agent Roles, Integrity Audit, Diagnostics and Runtime Profiles.

On Windows, run `setup_novelforge.bat` once, then use `novelforge_menu.bat` for the menu-driven setup, provider selection and launch workflow. Machine-specific settings belong in the local `novelforge.local.bat` file created from the example; do not put API keys in committed files.

## 7. RP

```powershell
python -m novelforge_runtime generate --branch my-story-main --mode RP --prompt "Continue the current roleplay turn."
```

RP uses the RP context and strict state-persistence path. It does not create a manuscript Candidate.

## Current verification boundaries

- GitHub CI covers the standalone Runtime, Authoring Desk/API, provider transport, Candidate workflow, backup/restore and compatibility. It does not prove a live connection to the user's KoboldCPP instance.
- Run the separate live behavioral gate in `docs/LIVE_KOBOLDCPP_BEHAVIORAL_GATE.md` against the local model before treating prose quality and Output Contract behavior as production-verified.
- SillyTavern remains optional. The extension/bridge has source-level and worker tests, but still requires a separate runtime check inside the installed SillyTavern version.
- Native Anthropic Messages and Google Generative Language transports are not implemented; use an OpenAI-compatible endpoint or a supported provider.
- The Core prompt is assembled from Core JSON; the user still controls task-specific prompt text.
- Freeform is the default target. Existing Chapter/Scene targets can be passed with `--target-type chapter|scene --target UID`.
- If the SillyTavern bridge and standalone Runtime point at the same SQLite database, they share branch state. Optimistic state-version checks protect writes; concurrent edits can return a version conflict that must be resolved explicitly.
- No cloud service or extra model call is required.

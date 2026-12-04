# Standalone NovelForge + KoboldCPP — Quick Start

This initial CLI runs locally and does not require SillyTavern.

## Requirements

- Python 3.10 or newer.
- KoboldCPP running with its OpenAI-compatible API enabled.
- NovelForge Core JSON and full `novelforge_fields.registry.json`.
- Repository root as the working directory.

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

## 6. RP

```powershell
python -m novelforge_runtime generate --branch my-story-main --mode RP --prompt "Continue the current roleplay turn."
```

RP uses the RP context and strict state-persistence path. It does not create a manuscript Candidate.

## Important limitations of this initial Runtime

- The first interface is a CLI; there is no standalone GUI yet.
- The implementation has mock-server/unit CI coverage, not a live connection test against the user's KoboldCPP instance.
- The Core prompt is assembled from Core JSON; the user still controls task-specific prompt text.
- Freeform is the default target. Existing Chapter/Scene targets can be passed with `--target-type chapter|scene --target UID`.
- If the ST plugin and standalone CLI point at the same SQLite database, they share branch state. Do not generate concurrently on the same branch; optimistic state-version checks protect writes.
- No cloud service or extra model call is required.

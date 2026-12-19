# Review of comparable writing systems — 2026-12-04

This review records implementation patterns worth learning from, not a proposal to clone another product. The primary NovelForge workflow remains long-form novel/story writing with a local KoboldCPP runtime. SillyTavern remains optional; RP and Replay remain secondary.

## Decisions already made in NovelForge

- Separate Writing Engine (manuscript creation and editing) from Continuity Runtime (canon, character/world state, knowledge, timeline and retrieval).
- Keep Novel / Co-writer / Universal as writing modes; RP has a separate context contract.
- Generated text is an immutable Candidate. Review, rejection, manual revision and acceptance are explicit.
- Acceptance does not silently write Canon, Events, INIT, SUMMARY or invoke another LLM.
- Prefer local SQLite and deterministic / lexical retrieval first. No mandatory cloud database, embedding service, or multi-agent chain.
- Preserve author ownership: a model's assertion is a proposal, not automatically a fact.

## Projects inspected

| Project | Useful implementation ideas | Adopt selectively | Do not copy as a default |
|---|---|---|---|
| [Novel Studio AI](https://github.com/YfengJ/novel-studio-ai) | Story Bible and Style Bible; volume and five-chapter arc plans; Scene Beats; chapter Context Pack; character states and relation triples; keyword/graph/timeline retrieval; acceptance gate | Context Pack preview and source provenance; explicit style guide; graph facts and character state; continuity check as a separate review step | Automatic memory extraction as an implicit side effect of acceptance; a required multi-stage model chain |
| [NovelForge by sheengoa](https://github.com/sheengoa/novelforge) | Local SQLite; chapter CRUD; Auditor with severity and evidence quotes; plotline board and forget-risk; deviation log; backup/restore; agent chat plus manuscript workbench | Evidence-backed findings (fatal / important / suggestion); subplot and promise tracking; visible deviation log; tested backup/restore | Separate product architecture or mandatory agent chat as the only authoring interface |
| [StoryForge](https://docs.storyforge-lab.com/en/getting-started/what-is-storyforge) | Separate workbenches for longform, short fiction and adaptation; candidates before confirmation; continuity and revision impact checks; explicit confirmation; source-version checks; original model response retained | No requirement to finish worldbuilding before writing; source-change conflict detection; explicit confirmation for selected state updates; inspectable original output; backup before high-impact edits | Browser-local storage as the only persistence model; automatic adaptation ownership over source manuscript |
| [InkOS](https://github.com/Narcooo/inkos) | Plan → Compose → Write; long-lived author intent and current focus; protected/compressible context layers; cancellable background runs; explicit review/revision gates; backup and restore; narrative forecasts as isolated branches | Author Intent / Current Focus control surface; cancellable generation; branch-plan forecasts that do not mutate prose or Canon; bounded context layers; conservative length governance | Multi-agent / multiple-LLM calls as the default; Radar/Planner/Architect/Writer/Observer chain for every scene |
| [OpenWrite](https://github.com/ilrein/openwrite) | Visual story map from premise to acts, chapters and scenes; promotion of chapter nodes into manuscript; rich-text authoring; codex | Optional outline/story-map view that promotes approved nodes into the manuscript | A graph canvas as a replacement for a readable manuscript hierarchy |
| [novelWriter](https://novelwriter.io/docs/usage/introduction.html) | Plain-text documents; light markup; metadata for POV, characters and locations; cross-references; manuscript assembly | Human-readable document/export format; low-distraction editing; metadata and cross-reference affordances | Restricting NovelForge to a plain-text editor or removing its structured Candidate and Canon layers |
| [Story Studio](https://github.com/xiangyucao/story-studio-cloud) | Portable story-memory JSON; preview before import; duplicate/reference validation; idempotent second import; optimistic revision checks; full project export | Portable JSON import/export with dry-run diff, idempotency and stale-version rejection | Cloud-first account architecture or a second source of truth |

Other previously examined references remain relevant as specialized inspiration: NovelCrafter for planning and codex workflows; AI-Novel-Studio / Novel Studio for chapter review; Nexus for Change Gate; Horae for asynchronous extraction with version locks; Timeline Memory for temporal retrieval; Letta for Active / Recall / Archive memory separation; Writer's Block for mode and style control. They are not separate projects to copy wholesale.

## What this changes in the implementation order

### In progress now
1. Expose the existing Project → optional Series → Book → optional Arc → Chapter → Scene schema through a public Adapter API.
2. Make the standalone local UI browse and create that hierarchy.
3. Let Chapter and Scene use the same immutable Candidate workflow as Freeform.

### Next, in priority order
1. **Chapter / Scene editor:** readable manuscript editing, target outline, POV and story-time metadata, notes and optional beats; preserve immutable Candidate versions.
2. **Candidate comparison:** side-by-side or unified diff, parent/version lineage, source/model metadata, accepted pointer, and explicit review-state actions.
3. **Context Pack inspector:** show included sources, layers, token estimates and dropped reasons before generation; preserve the existing ACL and bounded-context behavior.
4. **Canon proposal review:** separate proposed facts from accepted Canon; show evidence, provenance, who-knows ACL and affected timeline/plotline references. Applying a proposal is an explicit author action, never an automatic acceptance side effect.
5. **Continuity Auditor:** deterministic checks first, then optional one-model review; findings need evidence spans and severity, and false positives can be marked without mutating Canon.
6. **Portable backup / restore:** project export, validation, dry-run diff, conflict detection, atomic apply and restore verification. Never include API secrets.
7. **Author Intent / Current Focus:** lightweight author-owned controls included in context without forcing a planning LLM call.
8. **Narrative forecasts:** optional isolated branch plans; selecting one changes only the plan until the author explicitly promotes it.

## Guardrails for all future work

- One model call per ordinary generation task by default. Extra review calls are opt-in.
- No hidden regeneration after a source/version conflict.
- Preserve untouched raw model output for inspection and validation.
- Do not overwrite an existing Candidate or accepted manuscript.
- Do not let a changed early chapter silently rewrite downstream Canon, summaries or plans; show stale/impact indicators and let the author decide.
- Keep freeform writing available without forcing users to create the full hierarchy first.
- Keep KoboldCPP standalone operation independent of SillyTavern.
- Treat UI maturity, automated test success and live model behavioral verification as separate release gates.

## Verification note

This is a documentation and source-inspection comparison as of 2026-12-04. It is not a claim that every third-party project was installed or executed. Current NovelForge hierarchy CRUD and UI changes still require green CI and end-to-end testing with a real KoboldCPP instance before they are considered verified.

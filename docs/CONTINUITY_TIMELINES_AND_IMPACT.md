# Continuity Timelines, Event Links and Impact Analysis

Status: read-only projections and Authoring Desk panels implemented on 2026-12-04.

## Character Location Timeline

Adapter method: `get_character_location_timeline(branch_uid, character_uid, book_uid=None)`.

The projection walks scenes in manuscript hierarchy order and reads only branch-local scene declarations:
- `arrivals`: adds the declared location to the character's current location set;
- `departures`: removes the declared location;
- `establishes_presence`: establishes declared presence at a location.

Each timeline entry includes the scene, chapter, book, story-time anchor, declaration kind, locations after the scene and a source reference to the declaring scene. Multi-location presence is retained; a departure from one location does not imply absence from all other locations. `requires_presence` is a prerequisite, not evidence of actual presence, so it is not used as a movement event.

API: `GET /api/continuity/locations?branch_uid=...&character_uid=...&book_uid=...`. A book filter is optional. Without it, books are traversed in manuscript hierarchy order; story-time anchors remain visible and no cross-book absolute chronology is inferred.

## Event Linking

New optional scene declaration: `event_links`.

Each row requires `event_id` and at least one association:
- `character_uid`
- `location_uid`
- `story_time`

Optional `relationship` values: `involves`, `occurs_at`, `time_anchor`, `related_to`.

The visual editor supports adding/removing event-link rows. Existing `requires_events` and `establishes_events` remain unchanged and appear in the event projection as requirement/establishment references. Event IDs are author-controlled stable identifiers; this feature does not auto-create or modify rows in the legacy RP `events` table.

API: `GET /api/continuity/events?branch_uid=...&event_id=...`. Omitting event_id lists all explicit event declarations and links. Each result includes scene/book/chapter identity, scene story-time, effective link story-time and source reference.

## Impact / Stale Analysis

Adapter method: `analyze_writing_impact(branch_uid, target_type, target_uid)`.

For a Scene, the scope starts at that scene. For a Chapter, it starts at the first scene in that chapter. It is limited to the same Book and proceeds in manuscript hierarchy order. It:
1. Re-runs the deterministic declared-continuity review for each downstream scene.
2. Lists saved Agent Reports and classifies them as:
   - `direct_source`: report source target is the selected Scene, or the selected Chapter / a Scene inside that Chapter;
   - `context_reference`: stored context provenance explicitly references the edited Scene, or a Scene inside the edited Chapter;
   - `downstream_source`: report was generated from a Candidate in a later affected Scene, but does not explicitly reference the edited target;
   - `branch_scope_unknown`: report is stale due to branch version change, but provenance cannot prove a direct/context/downstream relationship;
   - `not_stale`: no stale marker is currently present.
3. Returns counts and exact report/source IDs for inspection.

API: `GET /api/impact?branch_uid=...&target_type=scene|chapter&target_uid=...`.

Multi-query location/event/impact projections hold the Adapter SQLite lock for a consistent read snapshot. Explicit write transactions also hold the re-entrant connection lock until commit/rollback, preventing interleaving across HTTP/background threads.

The analysis is a read-only preview. It does not persist review snapshots, rewrite reports, change branch version, edit manuscript/Canon, or call a model. Since old continuity-review results are not stored as immutable artifacts, the feature recalculates the current deterministic findings rather than claiming a historical before/after diff. A branch-level stale flag alone is not treated as proof that a report specifically depended on the edited scene.

## Agent Role progress and cancellation

Agent Role POST now starts a background job and returns HTTP 202 with request UID. The Authoring Desk polls `GET /api/agent-roles/status?request_uid=...`; the status response exposes phase, cumulative generated character count and a bounded preview. The provider's streaming callback is used when streaming is enabled. Cancellation sets a per-job event and invokes the provider cancellation hook where supported. Completed report results remain eligible for the existing explicit Save Report action; partial output is never saved as a report.

## Boundaries

- All projections are branch-scoped and validate the branch/story relationship.
- Evidence comes from author-declared metadata and stored Agent Report provenance only.
- No prose inference, hidden LLM calls, automatic Canon updates or report rewriting.
- The projections do not claim global chronological order across books; story-time is displayed as authored.


### Metadata integrity and classification refinement

Malformed persisted Scene metadata is surfaced as an explicit `declared_continuity_metadata_malformed` finding. When earlier-scene metadata is malformed, missing knowledge/event/presence evidence is reported as unknown rather than as a confirmed unmet prerequisite. This avoids turning unreadable declarations into false continuity claims.

Impact classification distinguishes an exact source on the edited target, an explicit context reference to the edited Scene/Chapter, a Candidate source in a later affected Scene, stale reports whose relationship cannot be proven, and reports with no current stale marker. Counts include `downstream_source`. Reports remain immutable and branch-scoped; classification is read-only.

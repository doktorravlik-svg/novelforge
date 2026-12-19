# Continuity Declarations — Authoring Desk

Status: structured visual editor implemented on 2026-12-04.

## Purpose

The Scene details panel provides a visual editor for the existing author-declared continuity metadata. The editor is a UI improvement only: it uses the existing `POST /api/writing/save` action `continuity`, Adapter validation, optimistic branch version check and storage format. No schema migration or new persistence path is introduced.

## Supported declaration groups

| Group | Fields |
|---|---|
| requires | character_uid, fact_id |
| establishes | character_uid, fact_id |
| requires_presence | character_uid, location_uid |
| establishes_presence | character_uid, location_uid |
| arrivals | character_uid, location_uid |
| departures | character_uid, location_uid |
| requires_events | event_id |
| establishes_events | event_id |
| event_links | event_id, optional character_uid, location_uid, story_time, relationship |

Each ordinary row requires all fields in its group. Event-link rows require `event_id` and at least one of `character_uid`, `location_uid` or `story_time`; `relationship` is optional (`involves`, `occurs_at`, `time_anchor`, `related_to`). Empty rows are ignored. The UI serializes the rows into the same object shape accepted by `save_continuity_metadata`.

## Advanced JSON

The Advanced section retains the JSON editor. Use **Apply JSON to visual editor** to validate that the JSON is an object and load its supported arrays into the visual controls. Saving always serializes the visual controls, so JSON edits must be applied before saving. Unsupported keys and malformed entries remain subject to Adapter validation.

## Behavioral boundaries

- Declarations are explicit author metadata, not facts inferred from manuscript prose.
- Knowledge/event prerequisites are checked against earlier scenes in the same book.
- Presence checks use declared arrivals, departures and presence declarations; unknown state is not treated as proof of absence.
- Save continues to use optimistic concurrency and increments the branch state version through the existing Adapter method.
- No Canon, Candidate, accepted manuscript, Event Ledger or LLM behavior is changed.
- The editor does not require character/location/event catalogs; UIDs are entered as stable project identifiers until a validated catalog API is designed.


## Projections and read-only analysis

- `GET /api/continuity/locations?branch_uid=...&character_uid=...&book_uid=...` returns a character's declared arrival, departure and presence-establishment timeline with scene/book/chapter/story-time references. Omitting book_uid includes books in hierarchy order.
- `GET /api/continuity/events?branch_uid=...&event_id=...` returns required/established event declarations and explicit `event_links` with character, location, story-time and source scene. Omitting event_id returns all declarations.
- `GET /api/impact?branch_uid=...&target_type=scene|chapter&target_uid=...` recomputes declared continuity checks from the selected scene (or first scene of the selected chapter) through the end of that book and classifies saved Agent Reports as direct-source, context-reference, branch-scope-unknown or not-stale.

These endpoints are projections only. They do not write state, mutate reports, update Canon, or call an LLM. Reports with changed branch versions can be marked stale even when the exact changed context source is not known; such reports are labelled branch-scope-unknown rather than falsely declared affected/unaffected.

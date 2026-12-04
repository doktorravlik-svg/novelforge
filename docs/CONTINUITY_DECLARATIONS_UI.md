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

Each row requires all fields in its group. Empty rows are ignored. The UI serializes the rows into the same object shape accepted by `save_continuity_metadata`.

## Advanced JSON

The Advanced section retains the JSON editor. Use **Apply JSON to visual editor** to validate that the JSON is an object and load its supported arrays into the visual controls. Saving always serializes the visual controls, so JSON edits must be applied before saving. Unsupported keys and malformed entries remain subject to Adapter validation.

## Behavioral boundaries

- Declarations are explicit author metadata, not facts inferred from manuscript prose.
- Knowledge/event prerequisites are checked against earlier scenes in the same book.
- Presence checks use declared arrivals, departures and presence declarations; unknown state is not treated as proof of absence.
- Save continues to use optimistic concurrency and increments the branch state version through the existing Adapter method.
- No Canon, Candidate, accepted manuscript, Event Ledger or LLM behavior is changed.
- The editor does not require character/location/event catalogs; UIDs are entered as stable project identifiers until a validated catalog API is designed.

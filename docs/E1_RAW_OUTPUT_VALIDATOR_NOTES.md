# E1 — Raw Output Contract Validator: implementation notes

This document records verified source-level facts before changing parser semantics.

## Current implementation gaps

1. `parse_message()` recognizes only exact spellings of a subset of tags. It can miss malformed service-like spellings (for example, whitespace or altered separators in a control tag) rather than returning an explicit diagnostic.
2. `parse_message()` parses structure but does not enforce all Schema constraints.
3. `parse_event_body()` checks arity, sequence, priority, and off-screen marker shape, but does not enforce the Schema time pattern, non-empty actors/action/outcome/consequence, or offscreen/channel consistency beyond the presence of a channel prefix.
4. `parse_update_block()` parses key/value records and separators, but it does not enforce all field value patterns/types. `Validator.validate_update()` enforces several semantic rules but does not validate the Core time pattern, field-path pattern, identifier shape, or array syntax for `links` and `known_by`.
5. The machine Schema describes `links` and `known_by` as arrays, while the text parser currently stores their source values as strings and some downstream paths parse them later. E1 must validate the raw textual array grammar before conversion; it must not silently accept comma-joined values where Core requires arrays.
6. INIT parsing currently checks key/value syntax and duplicate keys, but not unknown keys or the required `identity` field at parse time.
7. SCENE parsing checks a subset of required fields but not the exact allowed key set or the Schema time pattern.
8. SUMMARY parsing checks arity and numeric `last_event_id`, but must also validate required non-empty values and span constraints against the Schema.
9. `orchestrate()` currently writes parser errors to quarantine and continues processing other valid parsed blocks. This is incompatible with strict all-or-nothing raw-response validation.

## Normative sources and conflict handling

- Core 2.2.4 active prompt `core_output_contract` defines when service records may be emitted and explicitly permits no blocks when nothing changed.
- Core 2.2.4 `tracker_update_contract` defines the record grammar, one TRACKER_UPDATE block, `---` as the sole record separator, and field-level requirements.
- Core 2.2.4 `tracker_event_log` defines EVENT pipe grammar, actor text as comma-separated input that the adapter converts to an array, and optional off-screen suffix.
- Core 2.2.4 `memory_compression` defines the three SUMMARY grammars and numeric `last_event_id`.
- Core 2.2.4 `tracker_character` and `tracker_location` define INIT keys and require identity.
- `novelforge_contract.schema.json` defines machine-side value types and patterns.
- `novelforge_fields.registry.json` defines permitted mutable/immutable field paths and dynamic path rules.

Important nuance: EVENT actor input is comma-separated text in the Core grammar, even though the normalized machine representation is an array. The validator must validate the textual grammar then normalize it; it must not reject the Core-defined text form.

## Required validator behavior

The raw validator must be side-effect free. It receives raw response text plus explicit mode/task context, current branch state/reference data, and the configured full Registry. It returns a structured result and never writes to the database.

Suggested result fields:
- `status`: `valid`, `valid_no_state_change`, or `invalid`
- `raw_sha256`
- `blocks`: discovered block inventory and parsed normalized values
- `diagnostics[]`: stable code, severity, block kind, start/end offsets, message, and offending field where available
- `prose_ranges[]`: ranges outside service blocks, without rewriting prose
- `state_change_present`
- `validator_version`, `core_version`, `schema_version`

No implicit repair, coercion, trimming of semantic values, or mutation is permitted. Whitespace needed to delimit grammar may be handled only where the grammar explicitly permits it.

## Test matrix required before E1 is considered complete

### Valid
- Russian prose only; no state change.
- Prose plus one valid EVENT.
- Prose plus valid EVENT and TRACKER_UPDATE referencing that event.
- Valid INIT:CHARACTER and INIT:LOCATION with identity.
- Valid SCENE with required fields and optional fields.
- Valid SUMMARY:CHAPTER, SUMMARY:ARC, SUMMARY:GLOBAL.
- Multiple update records separated by exactly `---`.
- Valid off-screen EVENT with channel.
- Empty optional prose/service values only where Schema/Core explicitly permits them.

### Invalid syntax
- Unclosed, extra, nested, crossed, duplicated, or reordered control tags.
- Malformed tag spelling resembling a service tag.
- Malformed pipe escaping, invalid arity, repeated type without separator.
- Missing required key, duplicate key, unknown key.
- Missing required identity or wrong INIT/SCENE/SUMMARY variant.
- Duplicate/conflicting blocks where Core allows only one.

### Invalid semantic/schema
- Invalid enum, scope mismatch, unknown field path, invalid field path pattern.
- Invalid chronology string.
- Invalid event sequence/priority/actor list.
- Invalid EVENT reference or reference to an event not available in the branch/current response.
- `links` or `known_by` not in the Core-defined array syntax.
- Secret without source, reveal_condition, and non-empty known_by.
- Duplicate/conflicting state deltas.
- Summary span or last_event_id invalid/out of range.
- Unsupported adapter-only fields emitted by the model.

### Atomicity contract
- If any required service block is invalid, the entire raw response is invalid for persistence.
- No subset of valid blocks may be persisted from an invalid raw response.
- Diagnostics may be recorded separately, but must not advance story state or create partial projections.
- Valid prose-only responses remain valid and must not be forced to create empty service blocks.

## Implementation sequence

1. Add raw block discovery and malformed-tag detection with offset diagnostics.
2. Add strict syntax checks without database access.
3. Add Schema/Registry semantic checks using the real files.
4. Add cross-record and branch-reference validation.
5. Add a strict orchestration facade that validates before opening a persistence transaction.
6. Add tests proving invalid responses cause zero writes.
7. Only after this gate is stable, proceed to generation-to-candidate wiring.

## Implementation status — 2026-12-04

Implemented on the isolated branch:

- Added novelforge_output_contract.py, a side-effect-free raw validator.
- Added raw tag discovery and diagnostics for malformed/unsupported tags, unclosed/misnested blocks (including nested EVENT/SUMMARY), duplicate TRACKER_UPDATE blocks and unsupported variants.
- Added strict parsers/validators for EVENT, TRACKER_UPDATE, INIT:CHARACTER, INIT:LOCATION, SCENE and SUMMARY:CHAPTER/ARC/GLOBAL.
- Added Schema-aligned checks for required fields, enums, field/time patterns, arrays, secret metadata, summary spans and duplicate state-delta identities.
- Added full Registry validation, including generic placeholder matching for both <entity_id> and <fact_id>. This also fixes the corresponding limitation in Adapter FieldRegistry.resolve().
- Added branch-aware event reference and sequence checks, summary branch-head/span checks and duplicate state-delta detection. Existing event IDs are passed through to the persistence layer for its source/content idempotency check.
- Added raw SHA-256, prose ranges, start/end tag offsets, validator/Core/Schema version stamps, and mode/task context with an explicit no-state-change policy switch.
- Added Adapter validate_output_contract() and orchestrate_strict(). The strict entry validates the untouched raw string, requires parity with the legacy persistence parser, then calls the transactional orchestrator. Invalid output returns rejected before message revisions, quarantine, events, ledger or branch version can be written. Prose-only valid output returns noop.
- Added tests for valid/invalid raw responses, registry rules, immutable corrections, branch references, nested/crossed/duplicate blocks, summary branch-head/span semantics, INIT/SCENE/SUMMARY variants, off-screen EVENT, no-write rejection for mixed valid+invalid responses, parser parity and valid event/state-delta persistence.
- Added an injected ledger-write failure test proving the transaction rolls back event insertion, ledger changes, message revision, quarantine and branch version.
- Reworked run_behavioral_tests.py to load the full production Registry, call orchestrate_strict(), preserve complete raw responses and diagnostics in JSON output, and classify syntax/registry/schema-semantic/harness failures separately. It selects exactly one matching Core mode prompt per scenario and applies explicit scenario persistence policy: RP scenarios persist state; Novel/Universal writing scenarios validate without persisting.

Latest verified CI run #303 at d9587128a8afcd8f571fe569a5bc50a7912c9145: all 17 workflow steps passed, including explicit persistence policy, validation-only state proposals, behavioral Registry/JSON tests, mode-specific prompt selection, expanded block fixtures, parser block-count parity, mixed valid/invalid zero-write proof, early/late rollback injection and the complete pre-existing regression suite.

### Remaining E1 work before sign-off

- Expand malformed-tag and paired/crossed/nested-block fixtures further; valid fixtures now cover INIT:LOCATION, SUMMARY:CHAPTER/ARC and off-screen EVENT.
- Expand mode/task-specific policy beyond the explicit allow_no_state_change switch; preserve Core semantics for Novel, Co-writer and RP without inventing mandatory blocks.
- Compare all parser/validator semantics against every active Core 2.2.4 prompt and the complete machine Schema, including edge cases not yet covered by fixtures.
- Continue auditing strict orchestration against every _stage() rejection path and expand injected-failure rollback coverage across persistence stages. Current CI proves rollback at early Ledger and late Scene State failures, not every failure point.
- Run the updated 12-scenario behavioral suite against the target KoboldCPP setup and classify the historical 0/12 result from per-case raw output and diagnostics.

The validator is an implemented first pass, not an E1 completion claim. Live KoboldCPP Output Contract compliance and narrative quality remain unverified.

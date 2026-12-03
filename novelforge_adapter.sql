-- novelforge_adapter.sql
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
-- meta: schema_version, core_compat

CREATE TABLE IF NOT EXISTS branches (
    branch_uid TEXT PRIMARY KEY,
    story_uid TEXT NOT NULL,
    chat_uid TEXT NOT NULL,
    parent_branch_uid TEXT,
    created_at INTEGER NOT NULL,
    state_version INTEGER NOT NULL DEFAULT 0
);

-- 0.1.6 immutable fork baseline. Child projections are materialized independently.
CREATE TABLE IF NOT EXISTS branch_snapshots (
    snapshot_uid TEXT PRIMARY KEY,
    child_branch_uid TEXT NOT NULL UNIQUE REFERENCES branches(branch_uid),
    parent_branch_uid TEXT NOT NULL REFERENCES branches(branch_uid),
    parent_state_version INTEGER NOT NULL,
    payload TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    created_at INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_branch_snapshots_parent
    ON branch_snapshots(parent_branch_uid, parent_state_version);

CREATE TRIGGER IF NOT EXISTS trg_branch_snapshots_immutable_update
BEFORE UPDATE ON branch_snapshots
BEGIN
    SELECT RAISE(ABORT, 'branch snapshots are immutable');
END;

CREATE TRIGGER IF NOT EXISTS trg_branch_snapshots_immutable_delete
BEFORE DELETE ON branch_snapshots
BEGIN
    SELECT RAISE(ABORT, 'branch snapshots are immutable');
END;


CREATE TABLE IF NOT EXISTS messages (
    message_uid TEXT PRIMARY KEY,
    branch_uid TEXT NOT NULL REFERENCES branches(branch_uid),
    send_date INTEGER,
    content_hash TEXT,
    current_revision INTEGER NOT NULL DEFAULT 1,
    current_swipe_uid TEXT,
    FOREIGN KEY (branch_uid) REFERENCES branches(branch_uid)
);

CREATE TABLE IF NOT EXISTS entities (
    entity_uid TEXT PRIMARY KEY,
    branch_uid TEXT NOT NULL REFERENCES branches(branch_uid),
    entity_type TEXT NOT NULL,
    normalized_name TEXT NOT NULL,
    UNIQUE (branch_uid, entity_type, normalized_name)
);

CREATE TABLE IF NOT EXISTS events (
    event_uid TEXT PRIMARY KEY,
    branch_uid TEXT NOT NULL REFERENCES branches(branch_uid),
    seq INTEGER NOT NULL,
    when_day INTEGER, when_clock TEXT,
    actors TEXT, action TEXT, outcome TEXT, consequence TEXT,
    priority TEXT, offscreen INTEGER DEFAULT 0, channel TEXT,
    source_message_uid TEXT REFERENCES messages(message_uid),
    source_swipe_uid TEXT,
    source_revision INTEGER,
    source_state_version INTEGER,
    content_hash TEXT NOT NULL,
    lifecycle_state TEXT NOT NULL DEFAULT 'active',
    UNIQUE (branch_uid, seq)
);

CREATE TABLE IF NOT EXISTS ledger (
    record_uid TEXT PRIMARY KEY,
    branch_uid TEXT NOT NULL REFERENCES branches(branch_uid),
    entity_uid TEXT REFERENCES entities(entity_uid),
    idempotency_key TEXT NOT NULL,
    rec_type TEXT NOT NULL,
    field_path TEXT NOT NULL,
    scope TEXT NOT NULL,
    ref_event_uid TEXT REFERENCES events(event_uid),
    was_value TEXT, now_value TEXT,
    cause TEXT NOT NULL,
    when_day INTEGER, when_clock TEXT,
    certainty TEXT NOT NULL,
    assertion_status TEXT NOT NULL DEFAULT 'active',
    lifecycle_state TEXT NOT NULL DEFAULT 'active',
    known_by TEXT, links TEXT, source TEXT, reveal_condition TEXT,
    record_version INTEGER NOT NULL DEFAULT 1,
    source_message_uid TEXT REFERENCES messages(message_uid),
    source_swipe_uid TEXT,
    source_revision INTEGER NOT NULL DEFAULT 1,
    source_state_version INTEGER,
    content_hash TEXT NOT NULL,
    UNIQUE (branch_uid, idempotency_key)
);

CREATE TABLE IF NOT EXISTS record_deps (
    parent_record_uid TEXT NOT NULL REFERENCES ledger(record_uid),
    child_record_uid TEXT NOT NULL REFERENCES ledger(record_uid),
    PRIMARY KEY (parent_record_uid, child_record_uid)
);

CREATE TABLE IF NOT EXISTS wal (
    txid TEXT NOT NULL,
    seq INTEGER NOT NULL,
    state TEXT NOT NULL,  -- prepared|applied|verified|committed|rolled_back|needs_manual
    branch_uid TEXT,
    payload TEXT NOT NULL,  -- JSON: pre_image, staged
    created_at INTEGER NOT NULL,
    PRIMARY KEY (txid, seq)
);

CREATE TABLE IF NOT EXISTS quarantine (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    reason TEXT NOT NULL,
    payload TEXT NOT NULL,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS summaries (
    summary_uid TEXT PRIMARY KEY,
    branch_uid TEXT NOT NULL REFERENCES branches(branch_uid),
    kind TEXT NOT NULL,  -- chapter|arc|global
    span_start INTEGER, span_end INTEGER,
    last_event_id INTEGER NOT NULL,
    content TEXT NOT NULL,
    lifecycle_state TEXT NOT NULL DEFAULT 'active',
    source_message_uid TEXT REFERENCES messages(message_uid),
    source_swipe_uid TEXT,
    source_revision INTEGER,
    source_state_version INTEGER,
    content_hash TEXT,
    UNIQUE (branch_uid, kind, span_start, span_end)
);

CREATE TABLE IF NOT EXISTS init_cards (
    card_uid TEXT PRIMARY KEY,
    branch_uid TEXT NOT NULL REFERENCES branches(branch_uid),
    card_type TEXT NOT NULL,  -- character|location
    entity_id TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    payload TEXT NOT NULL,    -- JSON of parsed fields
    lifecycle_state TEXT NOT NULL DEFAULT 'active',
    source_message_uid TEXT REFERENCES messages(message_uid),
    source_swipe_uid TEXT,
    source_revision INTEGER,
    source_state_version INTEGER,
    UNIQUE (branch_uid, card_type, entity_id)
);

CREATE TABLE IF NOT EXISTS scene_state (
    scene_uid TEXT PRIMARY KEY,
    branch_uid TEXT NOT NULL REFERENCES branches(branch_uid),
    message_uid TEXT REFERENCES messages(message_uid),
    region TEXT NOT NULL,
    location TEXT NOT NULL,
    when_day TEXT NOT NULL,
    weather TEXT,
    present TEXT,      -- JSON array of participants
    goal TEXT NOT NULL,
    unfinished TEXT,   -- JSON array
    intents TEXT,      -- JSON array
    hooks TEXT,        -- JSON array
    payload TEXT NOT NULL,  -- full JSON of parsed scene
    updated_at INTEGER NOT NULL,
    lifecycle_state TEXT NOT NULL DEFAULT 'active',
    source_swipe_uid TEXT,
    source_revision INTEGER,
    source_state_version INTEGER,
    content_hash TEXT,
    UNIQUE (branch_uid)
);

CREATE INDEX IF NOT EXISTS idx_ledger_branch ON ledger(branch_uid, lifecycle_state);
CREATE INDEX IF NOT EXISTS idx_ledger_entity ON ledger(entity_uid);
CREATE INDEX IF NOT EXISTS idx_events_branch ON events(branch_uid, seq);
CREATE INDEX IF NOT EXISTS idx_messages_branch ON messages(branch_uid);
 
-- 0.1.5 source identity registry. Use "__default__" when ST has no swipe variants.
CREATE TABLE IF NOT EXISTS message_revisions (
    message_uid TEXT NOT NULL REFERENCES messages(message_uid),
    branch_uid TEXT NOT NULL REFERENCES branches(branch_uid),
    swipe_uid TEXT NOT NULL,
    revision INTEGER NOT NULL CHECK (revision >= 1),
    source_state_version INTEGER NOT NULL,
    content_hash TEXT NOT NULL,
    parsed_payload TEXT NOT NULL,
    lifecycle_state TEXT NOT NULL DEFAULT 'active'
        CHECK (lifecycle_state IN ('active','inactive','invalidated','tombstoned','quarantined')),
    created_at INTEGER NOT NULL,
    PRIMARY KEY (message_uid, swipe_uid, revision)
);


CREATE INDEX IF NOT EXISTS idx_message_revisions_branch ON message_revisions(branch_uid, lifecycle_state);
CREATE INDEX IF NOT EXISTS idx_events_source ON events(source_message_uid, source_swipe_uid, source_revision);
CREATE INDEX IF NOT EXISTS idx_ledger_source ON ledger(source_message_uid, source_swipe_uid, source_revision);
CREATE INDEX IF NOT EXISTS idx_init_source ON init_cards(source_message_uid, source_swipe_uid, source_revision);
CREATE INDEX IF NOT EXISTS idx_summaries_source ON summaries(source_message_uid, source_swipe_uid, source_revision);
CREATE INDEX IF NOT EXISTS idx_scene_source ON scene_state(message_uid, source_swipe_uid, source_revision);

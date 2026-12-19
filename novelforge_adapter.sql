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


-- 0.1.7 shared manuscript structure. Branch-local drafts/notes/beats are added
-- in later steps and must be included in the same release's fork snapshot contract.
CREATE TABLE IF NOT EXISTS writing_projects (
    project_uid TEXT PRIMARY KEY,
    story_uid TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL CHECK(length(trim(title)) > 0),
    description TEXT NOT NULL DEFAULT '',
    metadata TEXT NOT NULL DEFAULT '{}',
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS writing_series (
    series_uid TEXT PRIMARY KEY,
    project_uid TEXT NOT NULL REFERENCES writing_projects(project_uid) ON DELETE RESTRICT,
    title TEXT NOT NULL CHECK(length(trim(title)) > 0),
    order_index INTEGER NOT NULL CHECK(order_index >= 0),
    metadata TEXT NOT NULL DEFAULT '{}',
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    UNIQUE(series_uid, project_uid)
);

CREATE TABLE IF NOT EXISTS writing_books (
    book_uid TEXT PRIMARY KEY,
    project_uid TEXT NOT NULL REFERENCES writing_projects(project_uid) ON DELETE RESTRICT,
    series_uid TEXT,
    title TEXT NOT NULL CHECK(length(trim(title)) > 0),
    order_index INTEGER NOT NULL CHECK(order_index >= 0),
    status TEXT NOT NULL DEFAULT 'planned'
        CHECK(status IN ('planned','drafting','review','accepted','archived')),
    metadata TEXT NOT NULL DEFAULT '{}',
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    UNIQUE(book_uid, project_uid),
    FOREIGN KEY(series_uid, project_uid)
        REFERENCES writing_series(series_uid, project_uid) ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS writing_arcs (
    arc_uid TEXT PRIMARY KEY,
    book_uid TEXT NOT NULL REFERENCES writing_books(book_uid) ON DELETE RESTRICT,
    title TEXT NOT NULL CHECK(length(trim(title)) > 0),
    order_index INTEGER NOT NULL CHECK(order_index >= 0),
    status TEXT NOT NULL DEFAULT 'planned'
        CHECK(status IN ('planned','drafting','review','accepted','archived')),
    metadata TEXT NOT NULL DEFAULT '{}',
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    UNIQUE(arc_uid, book_uid)
);

CREATE TABLE IF NOT EXISTS writing_chapters (
    chapter_uid TEXT PRIMARY KEY,
    book_uid TEXT NOT NULL REFERENCES writing_books(book_uid) ON DELETE RESTRICT,
    arc_uid TEXT,
    chapter_number INTEGER NOT NULL CHECK(chapter_number >= 1),
    order_index INTEGER NOT NULL CHECK(order_index >= 0),
    title TEXT NOT NULL CHECK(length(trim(title)) > 0),
    status TEXT NOT NULL DEFAULT 'planned'
        CHECK(status IN ('planned','drafting','review','accepted','archived')),
    pov_uid TEXT,
    story_time_start TEXT,
    story_time_end TEXT,
    metadata TEXT NOT NULL DEFAULT '{}',
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    UNIQUE(chapter_uid, book_uid),
    FOREIGN KEY(arc_uid, book_uid)
        REFERENCES writing_arcs(arc_uid, book_uid) ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS writing_scenes (
    scene_uid TEXT PRIMARY KEY,
    chapter_uid TEXT NOT NULL REFERENCES writing_chapters(chapter_uid) ON DELETE RESTRICT,
    scene_number INTEGER NOT NULL CHECK(scene_number >= 1),
    order_index INTEGER NOT NULL CHECK(order_index >= 0),
    title TEXT NOT NULL CHECK(length(trim(title)) > 0),
    status TEXT NOT NULL DEFAULT 'planned'
        CHECK(status IN ('planned','drafting','review','accepted','archived')),
    pov_uid TEXT,
    location_uid TEXT,
    story_time_anchor TEXT,
    metadata TEXT NOT NULL DEFAULT '{}',
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_writing_series_project_order ON writing_series(project_uid, order_index);
CREATE UNIQUE INDEX IF NOT EXISTS idx_writing_books_series_order ON writing_books(series_uid, order_index) WHERE series_uid IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS idx_writing_books_standalone_order ON writing_books(project_uid, order_index) WHERE series_uid IS NULL;
CREATE UNIQUE INDEX IF NOT EXISTS idx_writing_arcs_book_order ON writing_arcs(book_uid, order_index);
CREATE UNIQUE INDEX IF NOT EXISTS idx_writing_chapters_book_order ON writing_chapters(book_uid, order_index);
CREATE UNIQUE INDEX IF NOT EXISTS idx_writing_chapters_book_number ON writing_chapters(book_uid, chapter_number);
CREATE UNIQUE INDEX IF NOT EXISTS idx_writing_scenes_chapter_order ON writing_scenes(chapter_uid, order_index);
CREATE UNIQUE INDEX IF NOT EXISTS idx_writing_scenes_chapter_number ON writing_scenes(chapter_uid, scene_number);
CREATE INDEX IF NOT EXISTS idx_writing_books_project ON writing_books(project_uid);
CREATE INDEX IF NOT EXISTS idx_writing_arcs_book ON writing_arcs(book_uid);
CREATE INDEX IF NOT EXISTS idx_writing_chapters_book ON writing_chapters(book_uid, arc_uid);
CREATE INDEX IF NOT EXISTS idx_writing_scenes_chapter ON writing_scenes(chapter_uid);


CREATE TABLE IF NOT EXISTS writing_object_state (
 branch_uid TEXT NOT NULL REFERENCES branches(branch_uid) ON DELETE RESTRICT,
 object_type TEXT NOT NULL CHECK(object_type IN ('chapter','scene')), object_uid TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'planned' CHECK(status IN ('planned','drafting','review','accepted','archived')),
 outline_text TEXT NOT NULL DEFAULT '', accepted_draft_uid TEXT, metadata TEXT NOT NULL DEFAULT '{}',
 content_hash TEXT NOT NULL DEFAULT '', lifecycle_state TEXT NOT NULL DEFAULT 'active'
 CHECK(lifecycle_state IN ('active','inactive','tombstoned')), updated_at INTEGER NOT NULL,
 PRIMARY KEY(branch_uid,object_type,object_uid)
);
--@@--
CREATE TABLE IF NOT EXISTS writing_scene_notes (
 note_uid TEXT PRIMARY KEY, branch_uid TEXT NOT NULL REFERENCES branches(branch_uid) ON DELETE RESTRICT,
 scene_uid TEXT NOT NULL REFERENCES writing_scenes(scene_uid) ON DELETE RESTRICT,
 note_type TEXT NOT NULL DEFAULT 'general' CHECK(length(trim(note_type))>0),
 content TEXT NOT NULL CHECK(length(trim(content))>0), order_index INTEGER NOT NULL CHECK(order_index>=0),
 lifecycle_state TEXT NOT NULL DEFAULT 'active' CHECK(lifecycle_state IN ('active','inactive','tombstoned')),
 created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL
);
--@@--
CREATE TABLE IF NOT EXISTS writing_scene_beats (
 beat_uid TEXT PRIMARY KEY, branch_uid TEXT NOT NULL REFERENCES branches(branch_uid) ON DELETE RESTRICT,
 scene_uid TEXT NOT NULL REFERENCES writing_scenes(scene_uid) ON DELETE RESTRICT,
 beat_order INTEGER NOT NULL CHECK(beat_order>=0), beat_type TEXT NOT NULL DEFAULT 'custom' CHECK(length(trim(beat_type))>0),
 content TEXT NOT NULL CHECK(length(trim(content))>0), is_optional INTEGER NOT NULL DEFAULT 1 CHECK(is_optional IN (0,1)),
 status TEXT NOT NULL DEFAULT 'planned' CHECK(status IN ('planned','in_progress','completed','skipped')),
 lifecycle_state TEXT NOT NULL DEFAULT 'active' CHECK(lifecycle_state IN ('active','inactive','tombstoned')),
 created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL
);
--@@--
CREATE UNIQUE INDEX IF NOT EXISTS idx_writing_notes_scene_order ON writing_scene_notes(branch_uid,scene_uid,order_index) WHERE lifecycle_state='active';
--@@--
CREATE INDEX IF NOT EXISTS idx_writing_notes_branch_scene ON writing_scene_notes(branch_uid,scene_uid,lifecycle_state);
--@@--
CREATE UNIQUE INDEX IF NOT EXISTS idx_writing_beats_scene_order ON writing_scene_beats(branch_uid,scene_uid,beat_order) WHERE lifecycle_state='active';
--@@--
CREATE INDEX IF NOT EXISTS idx_writing_beats_branch_scene ON writing_scene_beats(branch_uid,scene_uid,lifecycle_state);
--@@--
CREATE INDEX IF NOT EXISTS idx_writing_object_state_lookup ON writing_object_state(branch_uid,object_type,lifecycle_state);
--@@--
CREATE TRIGGER IF NOT EXISTS trg_writing_object_state_owner_insert BEFORE INSERT ON writing_object_state BEGIN
 SELECT CASE
 WHEN NEW.object_type='chapter' AND NOT EXISTS (SELECT 1 FROM writing_chapters c JOIN writing_books b ON b.book_uid=c.book_uid JOIN writing_projects p ON p.project_uid=b.project_uid JOIN branches br ON br.branch_uid=NEW.branch_uid WHERE c.chapter_uid=NEW.object_uid AND p.story_uid=br.story_uid)
 THEN RAISE(ABORT,'writing chapter does not belong to branch story')
 WHEN NEW.object_type='scene' AND NOT EXISTS (SELECT 1 FROM writing_scenes s JOIN writing_chapters c ON c.chapter_uid=s.chapter_uid JOIN writing_books b ON b.book_uid=c.book_uid JOIN writing_projects p ON p.project_uid=b.project_uid JOIN branches br ON br.branch_uid=NEW.branch_uid WHERE s.scene_uid=NEW.object_uid AND p.story_uid=br.story_uid)
 THEN RAISE(ABORT,'writing scene does not belong to branch story') END;
END;
--@@--
CREATE TRIGGER IF NOT EXISTS trg_writing_object_state_owner_update BEFORE UPDATE OF branch_uid,object_type,object_uid ON writing_object_state BEGIN
 SELECT CASE
 WHEN NEW.object_type='chapter' AND NOT EXISTS (SELECT 1 FROM writing_chapters c JOIN writing_books b ON b.book_uid=c.book_uid JOIN writing_projects p ON p.project_uid=b.project_uid JOIN branches br ON br.branch_uid=NEW.branch_uid WHERE c.chapter_uid=NEW.object_uid AND p.story_uid=br.story_uid)
 THEN RAISE(ABORT,'writing chapter does not belong to branch story')
 WHEN NEW.object_type='scene' AND NOT EXISTS (SELECT 1 FROM writing_scenes s JOIN writing_chapters c ON c.chapter_uid=s.chapter_uid JOIN writing_books b ON b.book_uid=c.book_uid JOIN writing_projects p ON p.project_uid=b.project_uid JOIN branches br ON br.branch_uid=NEW.branch_uid WHERE s.scene_uid=NEW.object_uid AND p.story_uid=br.story_uid)
 THEN RAISE(ABORT,'writing scene does not belong to branch story') END;
END;
--@@--
CREATE TRIGGER IF NOT EXISTS trg_writing_scene_notes_owner_insert BEFORE INSERT ON writing_scene_notes BEGIN
 SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM writing_scenes s JOIN writing_chapters c ON c.chapter_uid=s.chapter_uid JOIN writing_books b ON b.book_uid=c.book_uid JOIN writing_projects p ON p.project_uid=b.project_uid JOIN branches br ON br.branch_uid=NEW.branch_uid WHERE s.scene_uid=NEW.scene_uid AND p.story_uid=br.story_uid)
 THEN RAISE(ABORT,'writing note scene does not belong to branch story') END;
END;
--@@--
CREATE TRIGGER IF NOT EXISTS trg_writing_scene_notes_owner_update BEFORE UPDATE OF branch_uid,scene_uid ON writing_scene_notes BEGIN
 SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM writing_scenes s JOIN writing_chapters c ON c.chapter_uid=s.chapter_uid JOIN writing_books b ON b.book_uid=c.book_uid JOIN writing_projects p ON p.project_uid=b.project_uid JOIN branches br ON br.branch_uid=NEW.branch_uid WHERE s.scene_uid=NEW.scene_uid AND p.story_uid=br.story_uid)
 THEN RAISE(ABORT,'writing note scene does not belong to branch story') END;
END;
--@@--
CREATE TRIGGER IF NOT EXISTS trg_writing_scene_beats_owner_insert BEFORE INSERT ON writing_scene_beats BEGIN
 SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM writing_scenes s JOIN writing_chapters c ON c.chapter_uid=s.chapter_uid JOIN writing_books b ON b.book_uid=c.book_uid JOIN writing_projects p ON p.project_uid=b.project_uid JOIN branches br ON br.branch_uid=NEW.branch_uid WHERE s.scene_uid=NEW.scene_uid AND p.story_uid=br.story_uid)
 THEN RAISE(ABORT,'writing beat scene does not belong to branch story') END;
END;
--@@--
CREATE TRIGGER IF NOT EXISTS trg_writing_scene_beats_owner_update BEFORE UPDATE OF branch_uid,scene_uid ON writing_scene_beats BEGIN
 SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM writing_scenes s JOIN writing_chapters c ON c.chapter_uid=s.chapter_uid JOIN writing_books b ON b.book_uid=c.book_uid JOIN writing_projects p ON p.project_uid=b.project_uid JOIN branches br ON br.branch_uid=NEW.branch_uid WHERE s.scene_uid=NEW.scene_uid AND p.story_uid=br.story_uid)
 THEN RAISE(ABORT,'writing beat scene does not belong to branch story') END;
END;


-- Branch-local writing mutations advance the owning branch version.
CREATE TRIGGER IF NOT EXISTS trg_wos_state_ai AFTER INSERT ON writing_object_state BEGIN UPDATE branches SET state_version=state_version+1 WHERE branch_uid=NEW.branch_uid; END;
CREATE TRIGGER IF NOT EXISTS trg_wos_state_au AFTER UPDATE ON writing_object_state WHEN OLD.branch_uid IS NOT NEW.branch_uid OR OLD.object_type IS NOT NEW.object_type OR OLD.object_uid IS NOT NEW.object_uid OR OLD.status IS NOT NEW.status OR OLD.outline_text IS NOT NEW.outline_text OR OLD.accepted_draft_uid IS NOT NEW.accepted_draft_uid OR OLD.metadata IS NOT NEW.metadata OR OLD.content_hash IS NOT NEW.content_hash OR OLD.lifecycle_state IS NOT NEW.lifecycle_state OR OLD.updated_at IS NOT NEW.updated_at BEGIN UPDATE branches SET state_version=state_version+1 WHERE branch_uid=OLD.branch_uid; UPDATE branches SET state_version=state_version+1 WHERE branch_uid=NEW.branch_uid AND NEW.branch_uid<>OLD.branch_uid; END;
CREATE TRIGGER IF NOT EXISTS trg_wos_state_ad AFTER DELETE ON writing_object_state BEGIN UPDATE branches SET state_version=state_version+1 WHERE branch_uid=OLD.branch_uid; END;
CREATE TRIGGER IF NOT EXISTS trg_wsn_state_ai AFTER INSERT ON writing_scene_notes BEGIN UPDATE branches SET state_version=state_version+1 WHERE branch_uid=NEW.branch_uid; END;
CREATE TRIGGER IF NOT EXISTS trg_wsn_state_au AFTER UPDATE ON writing_scene_notes WHEN OLD.note_uid IS NOT NEW.note_uid OR OLD.branch_uid IS NOT NEW.branch_uid OR OLD.scene_uid IS NOT NEW.scene_uid OR OLD.note_type IS NOT NEW.note_type OR OLD.content IS NOT NEW.content OR OLD.order_index IS NOT NEW.order_index OR OLD.lifecycle_state IS NOT NEW.lifecycle_state OR OLD.created_at IS NOT NEW.created_at OR OLD.updated_at IS NOT NEW.updated_at BEGIN UPDATE branches SET state_version=state_version+1 WHERE branch_uid=OLD.branch_uid; UPDATE branches SET state_version=state_version+1 WHERE branch_uid=NEW.branch_uid AND NEW.branch_uid<>OLD.branch_uid; END;
CREATE TRIGGER IF NOT EXISTS trg_wsn_state_ad AFTER DELETE ON writing_scene_notes BEGIN UPDATE branches SET state_version=state_version+1 WHERE branch_uid=OLD.branch_uid; END;
CREATE TRIGGER IF NOT EXISTS trg_wsb_state_ai AFTER INSERT ON writing_scene_beats BEGIN UPDATE branches SET state_version=state_version+1 WHERE branch_uid=NEW.branch_uid; END;
CREATE TRIGGER IF NOT EXISTS trg_wsb_state_au AFTER UPDATE ON writing_scene_beats WHEN OLD.beat_uid IS NOT NEW.beat_uid OR OLD.branch_uid IS NOT NEW.branch_uid OR OLD.scene_uid IS NOT NEW.scene_uid OR OLD.beat_order IS NOT NEW.beat_order OR OLD.beat_type IS NOT NEW.beat_type OR OLD.content IS NOT NEW.content OR OLD.is_optional IS NOT NEW.is_optional OR OLD.status IS NOT NEW.status OR OLD.lifecycle_state IS NOT NEW.lifecycle_state OR OLD.created_at IS NOT NEW.created_at OR OLD.updated_at IS NOT NEW.updated_at BEGIN UPDATE branches SET state_version=state_version+1 WHERE branch_uid=OLD.branch_uid; UPDATE branches SET state_version=state_version+1 WHERE branch_uid=NEW.branch_uid AND NEW.branch_uid<>OLD.branch_uid; END;
CREATE TRIGGER IF NOT EXISTS trg_wsb_state_ad AFTER DELETE ON writing_scene_beats BEGIN UPDATE branches SET state_version=state_version+1 WHERE branch_uid=OLD.branch_uid; END;



-- P1.7-C / Adapter 0.1.9: immutable candidate drafts and explicit acceptance.
CREATE TABLE IF NOT EXISTS writing_scene_drafts (
    draft_uid TEXT PRIMARY KEY,
    branch_uid TEXT NOT NULL REFERENCES branches(branch_uid) ON DELETE RESTRICT,
    scene_uid TEXT NOT NULL REFERENCES writing_scenes(scene_uid) ON DELETE RESTRICT,
    version_no INTEGER NOT NULL CHECK(version_no>=1),
    content TEXT NOT NULL CHECK(length(content)>0),
    content_hash TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'candidate' CHECK(status IN ('candidate','review','accepted','rejected','archived')),
    source_type TEXT NOT NULL DEFAULT 'manual' CHECK(source_type IN ('generation','manual','revision','import')),
    source_message_uid TEXT, source_swipe_uid TEXT,
    source_revision INTEGER CHECK(source_revision IS NULL OR source_revision>=1),
    parent_draft_uid TEXT, reason TEXT NOT NULL DEFAULT '', metadata TEXT NOT NULL DEFAULT '{}',
    created_at INTEGER NOT NULL, accepted_at INTEGER,
    UNIQUE(branch_uid,scene_uid,version_no), UNIQUE(branch_uid,scene_uid,draft_uid),
    FOREIGN KEY(branch_uid,scene_uid,parent_draft_uid)
        REFERENCES writing_scene_drafts(branch_uid,scene_uid,draft_uid) ON DELETE RESTRICT
);
--@@--
CREATE TABLE IF NOT EXISTS writing_chapter_drafts (
    draft_uid TEXT PRIMARY KEY,
    branch_uid TEXT NOT NULL REFERENCES branches(branch_uid) ON DELETE RESTRICT,
    chapter_uid TEXT NOT NULL REFERENCES writing_chapters(chapter_uid) ON DELETE RESTRICT,
    version_no INTEGER NOT NULL CHECK(version_no>=1),
    content TEXT NOT NULL CHECK(length(content)>0),
    content_hash TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'candidate' CHECK(status IN ('candidate','review','accepted','rejected','archived')),
    source_type TEXT NOT NULL DEFAULT 'manual' CHECK(source_type IN ('generation','manual','revision','import')),
    source_message_uid TEXT, source_swipe_uid TEXT,
    source_revision INTEGER CHECK(source_revision IS NULL OR source_revision>=1),
    parent_draft_uid TEXT, reason TEXT NOT NULL DEFAULT '', metadata TEXT NOT NULL DEFAULT '{}',
    created_at INTEGER NOT NULL, accepted_at INTEGER,
    UNIQUE(branch_uid,chapter_uid,version_no), UNIQUE(branch_uid,chapter_uid,draft_uid),
    FOREIGN KEY(branch_uid,chapter_uid,parent_draft_uid)
        REFERENCES writing_chapter_drafts(branch_uid,chapter_uid,draft_uid) ON DELETE RESTRICT
);
--@@--
CREATE TABLE IF NOT EXISTS writing_audit (
    audit_uid TEXT PRIMARY KEY,
    branch_uid TEXT NOT NULL REFERENCES branches(branch_uid) ON DELETE RESTRICT,
    object_type TEXT NOT NULL CHECK(object_type IN ('scene','chapter')),
    object_uid TEXT NOT NULL, draft_uid TEXT,
    action TEXT NOT NULL CHECK(action IN ('candidate_created','patch_created','reviewed','rejected','accepted','fork_baseline','scene_split','scene_merge','chapter_moved','scene_moved')),
    before_hash TEXT, after_hash TEXT, reason TEXT NOT NULL DEFAULT '',
    actor TEXT NOT NULL DEFAULT 'user', source_message_uid TEXT, source_swipe_uid TEXT,
    source_revision INTEGER, is_baseline INTEGER NOT NULL DEFAULT 0 CHECK(is_baseline IN (0,1)),
    created_at INTEGER NOT NULL
);
--@@--
CREATE UNIQUE INDEX IF NOT EXISTS idx_scene_drafts_version ON writing_scene_drafts(branch_uid,scene_uid,version_no);
--@@--
CREATE INDEX IF NOT EXISTS idx_scene_drafts_branch_object ON writing_scene_drafts(branch_uid,scene_uid,status,version_no);
--@@--
CREATE UNIQUE INDEX IF NOT EXISTS idx_chapter_drafts_version ON writing_chapter_drafts(branch_uid,chapter_uid,version_no);
--@@--
CREATE INDEX IF NOT EXISTS idx_chapter_drafts_branch_object ON writing_chapter_drafts(branch_uid,chapter_uid,status,version_no);
--@@--
CREATE INDEX IF NOT EXISTS idx_writing_audit_branch_object ON writing_audit(branch_uid,object_type,object_uid,created_at);
--@@--
CREATE TRIGGER IF NOT EXISTS trg_scene_draft_owner_insert BEFORE INSERT ON writing_scene_drafts BEGIN
 SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM writing_scenes s JOIN writing_chapters c ON c.chapter_uid=s.chapter_uid
  JOIN writing_books b ON b.book_uid=c.book_uid JOIN writing_projects p ON p.project_uid=b.project_uid
  JOIN branches br ON br.branch_uid=NEW.branch_uid WHERE s.scene_uid=NEW.scene_uid AND p.story_uid=br.story_uid)
 THEN RAISE(ABORT,'scene draft does not belong to branch story') END;
END;
--@@--
CREATE TRIGGER IF NOT EXISTS trg_chapter_draft_owner_insert BEFORE INSERT ON writing_chapter_drafts BEGIN
 SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM writing_chapters c JOIN writing_books b ON b.book_uid=c.book_uid
  JOIN writing_projects p ON p.project_uid=b.project_uid JOIN branches br ON br.branch_uid=NEW.branch_uid
  WHERE c.chapter_uid=NEW.chapter_uid AND p.story_uid=br.story_uid)
 THEN RAISE(ABORT,'chapter draft does not belong to branch story') END;
END;
--@@--
CREATE TRIGGER IF NOT EXISTS trg_scene_draft_immutable BEFORE UPDATE OF
 draft_uid,branch_uid,scene_uid,version_no,content,content_hash,source_type,source_message_uid,
 source_swipe_uid,source_revision,parent_draft_uid,reason,metadata,created_at ON writing_scene_drafts
 BEGIN SELECT RAISE(ABORT,'scene draft version content is immutable'); END;
--@@--
CREATE TRIGGER IF NOT EXISTS trg_chapter_draft_immutable BEFORE UPDATE OF
 draft_uid,branch_uid,chapter_uid,version_no,content,content_hash,source_type,source_message_uid,
 source_swipe_uid,source_revision,parent_draft_uid,reason,metadata,created_at ON writing_chapter_drafts
 BEGIN SELECT RAISE(ABORT,'chapter draft version content is immutable'); END;
--@@--
CREATE TRIGGER IF NOT EXISTS trg_scene_draft_no_delete BEFORE DELETE ON writing_scene_drafts
 BEGIN SELECT RAISE(ABORT,'scene draft versions cannot be deleted'); END;
--@@--
CREATE TRIGGER IF NOT EXISTS trg_chapter_draft_no_delete BEFORE DELETE ON writing_chapter_drafts
 BEGIN SELECT RAISE(ABORT,'chapter draft versions cannot be deleted'); END;
--@@--
CREATE TRIGGER IF NOT EXISTS trg_writing_accept_scene_insert BEFORE INSERT ON writing_object_state
 WHEN NEW.accepted_draft_uid IS NOT NULL AND NEW.object_type='scene' BEGIN
 SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM writing_scene_drafts d WHERE d.branch_uid=NEW.branch_uid
  AND d.scene_uid=NEW.object_uid AND d.draft_uid=NEW.accepted_draft_uid AND d.status='accepted')
 THEN RAISE(ABORT,'accepted scene draft pointer mismatch') END;
END;
--@@--
CREATE TRIGGER IF NOT EXISTS trg_writing_accept_chapter_insert BEFORE INSERT ON writing_object_state
 WHEN NEW.accepted_draft_uid IS NOT NULL AND NEW.object_type='chapter' BEGIN
 SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM writing_chapter_drafts d WHERE d.branch_uid=NEW.branch_uid
  AND d.chapter_uid=NEW.object_uid AND d.draft_uid=NEW.accepted_draft_uid AND d.status='accepted')
 THEN RAISE(ABORT,'accepted chapter draft pointer mismatch') END;
END;
--@@--
CREATE TRIGGER IF NOT EXISTS trg_writing_accept_scene_update BEFORE UPDATE OF accepted_draft_uid,branch_uid,object_type,object_uid
 ON writing_object_state WHEN NEW.accepted_draft_uid IS NOT NULL AND NEW.object_type='scene' BEGIN
 SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM writing_scene_drafts d WHERE d.branch_uid=NEW.branch_uid
  AND d.scene_uid=NEW.object_uid AND d.draft_uid=NEW.accepted_draft_uid AND d.status='accepted')
 THEN RAISE(ABORT,'accepted scene draft pointer mismatch') END;
END;
--@@--
CREATE TRIGGER IF NOT EXISTS trg_writing_accept_chapter_update BEFORE UPDATE OF accepted_draft_uid,branch_uid,object_type,object_uid
 ON writing_object_state WHEN NEW.accepted_draft_uid IS NOT NULL AND NEW.object_type='chapter' BEGIN
 SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM writing_chapter_drafts d WHERE d.branch_uid=NEW.branch_uid
  AND d.chapter_uid=NEW.object_uid AND d.draft_uid=NEW.accepted_draft_uid AND d.status='accepted')
 THEN RAISE(ABORT,'accepted chapter draft pointer mismatch') END;
END;
--@@--
CREATE TRIGGER IF NOT EXISTS trg_writing_audit_owner_insert BEFORE INSERT ON writing_audit BEGIN
 SELECT CASE
 WHEN NEW.object_type='scene' AND NOT EXISTS (SELECT 1 FROM writing_scenes s JOIN writing_chapters c ON c.chapter_uid=s.chapter_uid
  JOIN writing_books b ON b.book_uid=c.book_uid JOIN writing_projects p ON p.project_uid=b.project_uid
  JOIN branches br ON br.branch_uid=NEW.branch_uid WHERE s.scene_uid=NEW.object_uid AND p.story_uid=br.story_uid)
  THEN RAISE(ABORT,'audit scene does not belong to branch story')
 WHEN NEW.object_type='chapter' AND NOT EXISTS (SELECT 1 FROM writing_chapters c JOIN writing_books b ON b.book_uid=c.book_uid
  JOIN writing_projects p ON p.project_uid=b.project_uid JOIN branches br ON br.branch_uid=NEW.branch_uid
  WHERE c.chapter_uid=NEW.object_uid AND p.story_uid=br.story_uid)
  THEN RAISE(ABORT,'audit chapter does not belong to branch story') END;
END;
--@@--
CREATE TRIGGER IF NOT EXISTS trg_writing_audit_immutable_update BEFORE UPDATE ON writing_audit
 BEGIN SELECT RAISE(ABORT,'writing audit is append-only'); END;
--@@--
CREATE TRIGGER IF NOT EXISTS trg_writing_audit_immutable_delete BEFORE DELETE ON writing_audit
 BEGIN SELECT RAISE(ABORT,'writing audit is append-only'); END;


--@@--
CREATE TRIGGER IF NOT EXISTS trg_scene_draft_status_transition BEFORE UPDATE OF status ON writing_scene_drafts
 WHEN NEW.status<>OLD.status BEGIN
 SELECT CASE WHEN NOT ((OLD.status='candidate' AND NEW.status IN ('review','accepted','rejected'))
  OR (OLD.status='review' AND NEW.status IN ('accepted','rejected'))
  OR (OLD.status='accepted' AND NEW.status='archived'))
  THEN RAISE(ABORT,'invalid scene draft status transition') END;
 SELECT CASE WHEN NEW.status='archived' AND EXISTS
  (SELECT 1 FROM writing_object_state WHERE accepted_draft_uid=OLD.draft_uid)
  THEN RAISE(ABORT,'cannot archive the currently accepted scene draft') END;
 SELECT CASE WHEN NEW.status='accepted' AND NEW.accepted_at IS NULL
  THEN RAISE(ABORT,'accepted scene draft requires accepted_at') END;
END;
--@@--
CREATE TRIGGER IF NOT EXISTS trg_chapter_draft_status_transition BEFORE UPDATE OF status ON writing_chapter_drafts
 WHEN NEW.status<>OLD.status BEGIN
 SELECT CASE WHEN NOT ((OLD.status='candidate' AND NEW.status IN ('review','accepted','rejected'))
  OR (OLD.status='review' AND NEW.status IN ('accepted','rejected'))
  OR (OLD.status='accepted' AND NEW.status='archived'))
  THEN RAISE(ABORT,'invalid chapter draft status transition') END;
 SELECT CASE WHEN NEW.status='archived' AND EXISTS
  (SELECT 1 FROM writing_object_state WHERE accepted_draft_uid=OLD.draft_uid)
  THEN RAISE(ABORT,'cannot archive the currently accepted chapter draft') END;
 SELECT CASE WHEN NEW.status='accepted' AND NEW.accepted_at IS NULL
  THEN RAISE(ABORT,'accepted chapter draft requires accepted_at') END;
END;

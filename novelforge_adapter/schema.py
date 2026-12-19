"""SchemaMixin: extracted Adapter subsystem; behavior-preserving modularization."""
from .common import *

class SchemaMixin:
    def _ensure_schema(self):
        schema_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "novelforge_adapter.sql")
        existing_tables = {r["name"] for r in self.db.query(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
        if not existing_tables:
            # Fresh install only. Existing databases must be changed exclusively by migrations.
            if os.path.exists(schema_path):
                with open(schema_path, encoding="utf-8") as fh:
                    self.db.script(fh.read())
            else:
                self.db.exec("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        # Existing DBs are never pre-mutated by the latest schema script; migrations own DDL.
        self._migrate()
        # Проверка структуры всех таблиц (fail-closed при несоответствии).
        self._verify_structure()
        self.db.exec("INSERT OR REPLACE INTO meta VALUES ('schema_version', ?)", (SCHEMA_VERSION,))
        self.db.exec("INSERT OR REPLACE INTO meta VALUES ('core_compat', ?)", (CORE_COMPAT,))

    @staticmethod
    def _ver_tuple(v):
        if not v:
            return ()
        parts = []
        for x in str(v).split("."):
            try:
                parts.append(int(x))
            except ValueError:
                parts.append(0)
        return tuple(parts)

    def _migrate(self):
        """Настоящий контроль версий: упорядоченная последовательность миграций
        (prev -> ... -> SCHEMA_VERSION), только вперёд; метка версии обновляется
        ТОЛЬКО после успешного завершения всех шагов."""
        rows = self.db.query("SELECT value FROM meta WHERE key='schema_version'")
        prev = rows[0]["value"] if rows else None
        if prev == SCHEMA_VERSION:
            return
        if prev is not None and self._ver_tuple(prev) > self._ver_tuple(SCHEMA_VERSION):
            raise StorageError("downgrade forbidden: db %s > code %s" % (prev, SCHEMA_VERSION))
        # One transaction covers every migration and structural verification.
        # The version marker is written by _ensure_schema only after this commits.
        self.db.begin()
        try:
            steps = [
                ("0.1.2", self._mig_012),
                ("0.1.3", self._mig_013),
                ("0.1.4", self._mig_014),
                ("0.1.5", self._mig_015),
                ("0.1.6", self._mig_016),
                ("0.1.7", self._mig_017),
                ("0.1.8", self._mig_018),
                ("0.1.9", self._mig_019),
                ("0.1.10", self._mig_0110),
                ("0.1.11", self._mig_0111),
                ("0.1.12", self._mig_0112),
                ("0.1.13", self._mig_0113),
                ("0.1.14", self._mig_0114),
                ("0.1.15", self._mig_0115),
                ("0.1.16", self._mig_0116),
                ("0.1.17", self._mig_0117),
            ]
            for ver, fn in steps:
                if prev is None or self._ver_tuple(prev) < self._ver_tuple(ver):
                    fn()
            cols = [r["name"] for r in self.db.query("PRAGMA table_info(ledger)")]
            if "links" not in cols:
                raise StorageError("migration failed: ledger.links missing")
            self._verify_structure()
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        # Точка расширения для 0.1.5+: новый шаг добавляется в steps.

    def _mig_012(self):
        # 0.1.2: таблица init_cards (INIT:CHARACTER/LOCATION).
        self.db.exec(
            "CREATE TABLE IF NOT EXISTS init_cards ("
            "card_uid TEXT PRIMARY KEY, branch_uid TEXT NOT NULL REFERENCES branches(branch_uid), "
            "card_type TEXT NOT NULL, entity_id TEXT NOT NULL, content_hash TEXT NOT NULL, "
            "payload TEXT NOT NULL, lifecycle_state TEXT NOT NULL DEFAULT 'active', "
            "UNIQUE (branch_uid, card_type, entity_id))")

    def _mig_013(self):
        # 0.1.3: колонка actors в events (массив).
        cols = [r["name"] for r in self.db.query("PRAGMA table_info(events)")]
        if "actors" not in cols:
            self.db.exec("ALTER TABLE events ADD COLUMN actors TEXT")

    def _mig_014(self):
        # 0.1.4: колонка links в ledger (массивы links/known_by/actors).
        cols = [r["name"] for r in self.db.query("PRAGMA table_info(ledger)")]
        if "links" not in cols:
            self.db.exec("ALTER TABLE ledger ADD COLUMN links TEXT")


    def _mig_015(self):
        """Additive source identity/provenance migration; historical unknowns remain NULL."""
        self.db.exec("SAVEPOINT nf_mig_015")
        try:
            additions = {
                "messages": [("current_swipe_uid", "TEXT")],
                "events": [("source_swipe_uid", "TEXT"),
                           ("source_revision", "INTEGER"),
                           ("source_state_version", "INTEGER")],
                "ledger": [("source_state_version", "INTEGER")],
                "init_cards": [("source_message_uid", "TEXT"),
                               ("source_swipe_uid", "TEXT"),
                               ("source_revision", "INTEGER"),
                               ("source_state_version", "INTEGER")],
                "summaries": [("source_message_uid", "TEXT"),
                              ("source_swipe_uid", "TEXT"),
                              ("source_revision", "INTEGER"),
                              ("source_state_version", "INTEGER"),
                              ("content_hash", "TEXT")],
                "scene_state": [("source_swipe_uid", "TEXT"),
                                ("source_revision", "INTEGER"),
                                ("source_state_version", "INTEGER"),
                                ("content_hash", "TEXT")],
            }
            for table, columns in additions.items():
                present = {r["name"] for r in self.db.query("PRAGMA table_info(%s)" % table)}
                for name, declaration in columns:
                    if name not in present:
                        self.db.exec("ALTER TABLE %s ADD COLUMN %s %s" % (table, name, declaration))
            self.db.exec(
                "CREATE TABLE IF NOT EXISTS message_revisions ("
                "message_uid TEXT NOT NULL REFERENCES messages(message_uid),"
                "branch_uid TEXT NOT NULL REFERENCES branches(branch_uid),"
                "swipe_uid TEXT NOT NULL,"
                "revision INTEGER NOT NULL CHECK(revision >= 1),"
                "source_state_version INTEGER NOT NULL,"
                "content_hash TEXT NOT NULL,"
                "parsed_payload TEXT NOT NULL,"
                "lifecycle_state TEXT NOT NULL DEFAULT 'active' "
                "CHECK(lifecycle_state IN ('active','inactive','invalidated','tombstoned','quarantined')),"
                "created_at INTEGER NOT NULL,"
                "PRIMARY KEY(message_uid, swipe_uid, revision))")
            self.db.exec("CREATE INDEX IF NOT EXISTS idx_message_revisions_branch ON message_revisions(branch_uid, lifecycle_state)")
            self.db.exec("CREATE INDEX IF NOT EXISTS idx_events_source ON events(source_message_uid, source_swipe_uid, source_revision)")
            self.db.exec("CREATE INDEX IF NOT EXISTS idx_ledger_source ON ledger(source_message_uid, source_swipe_uid, source_revision)")
            self.db.exec("CREATE INDEX IF NOT EXISTS idx_init_source ON init_cards(source_message_uid, source_swipe_uid, source_revision)")
            self.db.exec("CREATE INDEX IF NOT EXISTS idx_summaries_source ON summaries(source_message_uid, source_swipe_uid, source_revision)")
            self.db.exec("CREATE INDEX IF NOT EXISTS idx_scene_source ON scene_state(message_uid, source_swipe_uid, source_revision)")
            self.db.exec("RELEASE SAVEPOINT nf_mig_015")
        except Exception:
            self.db.exec("ROLLBACK TO SAVEPOINT nf_mig_015")
            self.db.exec("RELEASE SAVEPOINT nf_mig_015")
            raise

    def _mig_016(self):
        """Add immutable branch fork snapshot storage."""
        self.db.exec(
            "CREATE TABLE IF NOT EXISTS branch_snapshots ("
            "snapshot_uid TEXT PRIMARY KEY, child_branch_uid TEXT NOT NULL UNIQUE REFERENCES branches(branch_uid), "
            "parent_branch_uid TEXT NOT NULL REFERENCES branches(branch_uid), parent_state_version INTEGER NOT NULL, "
            "payload TEXT NOT NULL, content_hash TEXT NOT NULL, created_at INTEGER NOT NULL)")
        self.db.exec("CREATE INDEX IF NOT EXISTS idx_branch_snapshots_parent "
                     "ON branch_snapshots(parent_branch_uid,parent_state_version)")
        self.db.exec(
            "CREATE TRIGGER IF NOT EXISTS trg_branch_snapshots_immutable_update "
            "BEFORE UPDATE ON branch_snapshots BEGIN "
            "SELECT RAISE(ABORT, 'branch snapshots are immutable'); END")
        self.db.exec(
            "CREATE TRIGGER IF NOT EXISTS trg_branch_snapshots_immutable_delete "
            "BEFORE DELETE ON branch_snapshots BEGIN "
            "SELECT RAISE(ABORT, 'branch snapshots are immutable'); END")


    def _mig_017(self):
        """Add the shared, branch-independent manuscript hierarchy."""
        statements = [
            """CREATE TABLE IF NOT EXISTS writing_projects (
                project_uid TEXT PRIMARY KEY,
                story_uid TEXT NOT NULL UNIQUE,
                title TEXT NOT NULL CHECK(length(trim(title)) > 0),
                description TEXT NOT NULL DEFAULT '',
                metadata TEXT NOT NULL DEFAULT '{}',
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL
            )""",
            """CREATE TABLE IF NOT EXISTS writing_series (
                series_uid TEXT PRIMARY KEY,
                project_uid TEXT NOT NULL REFERENCES writing_projects(project_uid) ON DELETE RESTRICT,
                title TEXT NOT NULL CHECK(length(trim(title)) > 0),
                order_index INTEGER NOT NULL CHECK(order_index >= 0),
                metadata TEXT NOT NULL DEFAULT '{}',
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL,
                UNIQUE(series_uid, project_uid)
            )""",
            """CREATE TABLE IF NOT EXISTS writing_books (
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
            )""",
            """CREATE TABLE IF NOT EXISTS writing_arcs (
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
            )""",
            """CREATE TABLE IF NOT EXISTS writing_chapters (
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
            )""",
            """CREATE TABLE IF NOT EXISTS writing_scenes (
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
            )""",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_writing_series_project_order ON writing_series(project_uid, order_index)",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_writing_books_series_order ON writing_books(series_uid, order_index) WHERE series_uid IS NOT NULL",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_writing_books_standalone_order ON writing_books(project_uid, order_index) WHERE series_uid IS NULL",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_writing_arcs_book_order ON writing_arcs(book_uid, order_index)",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_writing_chapters_book_order ON writing_chapters(book_uid, order_index)",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_writing_chapters_book_number ON writing_chapters(book_uid, chapter_number)",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_writing_scenes_chapter_order ON writing_scenes(chapter_uid, order_index)",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_writing_scenes_chapter_number ON writing_scenes(chapter_uid, scene_number)",
            "CREATE INDEX IF NOT EXISTS idx_writing_books_project ON writing_books(project_uid)",
            "CREATE INDEX IF NOT EXISTS idx_writing_arcs_book ON writing_arcs(book_uid)",
            "CREATE INDEX IF NOT EXISTS idx_writing_chapters_book ON writing_chapters(book_uid, arc_uid)",
            "CREATE INDEX IF NOT EXISTS idx_writing_scenes_chapter ON writing_scenes(chapter_uid)"
        ]
        for statement in statements:
            self.db.exec(statement)


    def _mig_018(self):
        """Add branch-scoped manuscript state, notes and optional beats."""
        for statement in ["CREATE TABLE IF NOT EXISTS writing_object_state (\n branch_uid TEXT NOT NULL REFERENCES branches(branch_uid) ON DELETE RESTRICT,\n object_type TEXT NOT NULL CHECK(object_type IN ('chapter','scene')), object_uid TEXT NOT NULL,\n status TEXT NOT NULL DEFAULT 'planned' CHECK(status IN ('planned','drafting','review','accepted','archived')),\n outline_text TEXT NOT NULL DEFAULT '', accepted_draft_uid TEXT, metadata TEXT NOT NULL DEFAULT '{}',\n content_hash TEXT NOT NULL DEFAULT '', lifecycle_state TEXT NOT NULL DEFAULT 'active'\n CHECK(lifecycle_state IN ('active','inactive','tombstoned')), updated_at INTEGER NOT NULL,\n PRIMARY KEY(branch_uid,object_type,object_uid)\n);","CREATE TABLE IF NOT EXISTS writing_scene_notes (\n note_uid TEXT PRIMARY KEY, branch_uid TEXT NOT NULL REFERENCES branches(branch_uid) ON DELETE RESTRICT,\n scene_uid TEXT NOT NULL REFERENCES writing_scenes(scene_uid) ON DELETE RESTRICT,\n note_type TEXT NOT NULL DEFAULT 'general' CHECK(length(trim(note_type))>0),\n content TEXT NOT NULL CHECK(length(trim(content))>0), order_index INTEGER NOT NULL CHECK(order_index>=0),\n lifecycle_state TEXT NOT NULL DEFAULT 'active' CHECK(lifecycle_state IN ('active','inactive','tombstoned')),\n created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL\n);","CREATE TABLE IF NOT EXISTS writing_scene_beats (\n beat_uid TEXT PRIMARY KEY, branch_uid TEXT NOT NULL REFERENCES branches(branch_uid) ON DELETE RESTRICT,\n scene_uid TEXT NOT NULL REFERENCES writing_scenes(scene_uid) ON DELETE RESTRICT,\n beat_order INTEGER NOT NULL CHECK(beat_order>=0), beat_type TEXT NOT NULL DEFAULT 'custom' CHECK(length(trim(beat_type))>0),\n content TEXT NOT NULL CHECK(length(trim(content))>0), is_optional INTEGER NOT NULL DEFAULT 1 CHECK(is_optional IN (0,1)),\n status TEXT NOT NULL DEFAULT 'planned' CHECK(status IN ('planned','in_progress','completed','skipped')),\n lifecycle_state TEXT NOT NULL DEFAULT 'active' CHECK(lifecycle_state IN ('active','inactive','tombstoned')),\n created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL\n);","CREATE UNIQUE INDEX IF NOT EXISTS idx_writing_notes_scene_order ON writing_scene_notes(branch_uid,scene_uid,order_index) WHERE lifecycle_state='active';","CREATE INDEX IF NOT EXISTS idx_writing_notes_branch_scene ON writing_scene_notes(branch_uid,scene_uid,lifecycle_state);","CREATE UNIQUE INDEX IF NOT EXISTS idx_writing_beats_scene_order ON writing_scene_beats(branch_uid,scene_uid,beat_order) WHERE lifecycle_state='active';","CREATE INDEX IF NOT EXISTS idx_writing_beats_branch_scene ON writing_scene_beats(branch_uid,scene_uid,lifecycle_state);","CREATE INDEX IF NOT EXISTS idx_writing_object_state_lookup ON writing_object_state(branch_uid,object_type,lifecycle_state);","CREATE TRIGGER IF NOT EXISTS trg_writing_object_state_owner_insert BEFORE INSERT ON writing_object_state BEGIN\n SELECT CASE\n WHEN NEW.object_type='chapter' AND NOT EXISTS (SELECT 1 FROM writing_chapters c JOIN writing_books b ON b.book_uid=c.book_uid JOIN writing_projects p ON p.project_uid=b.project_uid JOIN branches br ON br.branch_uid=NEW.branch_uid WHERE c.chapter_uid=NEW.object_uid AND p.story_uid=br.story_uid)\n THEN RAISE(ABORT,'writing chapter does not belong to branch story')\n WHEN NEW.object_type='scene' AND NOT EXISTS (SELECT 1 FROM writing_scenes s JOIN writing_chapters c ON c.chapter_uid=s.chapter_uid JOIN writing_books b ON b.book_uid=c.book_uid JOIN writing_projects p ON p.project_uid=b.project_uid JOIN branches br ON br.branch_uid=NEW.branch_uid WHERE s.scene_uid=NEW.object_uid AND p.story_uid=br.story_uid)\n THEN RAISE(ABORT,'writing scene does not belong to branch story') END;\nEND;","CREATE TRIGGER IF NOT EXISTS trg_writing_object_state_owner_update BEFORE UPDATE OF branch_uid,object_type,object_uid ON writing_object_state BEGIN\n SELECT CASE\n WHEN NEW.object_type='chapter' AND NOT EXISTS (SELECT 1 FROM writing_chapters c JOIN writing_books b ON b.book_uid=c.book_uid JOIN writing_projects p ON p.project_uid=b.project_uid JOIN branches br ON br.branch_uid=NEW.branch_uid WHERE c.chapter_uid=NEW.object_uid AND p.story_uid=br.story_uid)\n THEN RAISE(ABORT,'writing chapter does not belong to branch story')\n WHEN NEW.object_type='scene' AND NOT EXISTS (SELECT 1 FROM writing_scenes s JOIN writing_chapters c ON c.chapter_uid=s.chapter_uid JOIN writing_books b ON b.book_uid=c.book_uid JOIN writing_projects p ON p.project_uid=b.project_uid JOIN branches br ON br.branch_uid=NEW.branch_uid WHERE s.scene_uid=NEW.object_uid AND p.story_uid=br.story_uid)\n THEN RAISE(ABORT,'writing scene does not belong to branch story') END;\nEND;","CREATE TRIGGER IF NOT EXISTS trg_writing_scene_notes_owner_insert BEFORE INSERT ON writing_scene_notes BEGIN\n SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM writing_scenes s JOIN writing_chapters c ON c.chapter_uid=s.chapter_uid JOIN writing_books b ON b.book_uid=c.book_uid JOIN writing_projects p ON p.project_uid=b.project_uid JOIN branches br ON br.branch_uid=NEW.branch_uid WHERE s.scene_uid=NEW.scene_uid AND p.story_uid=br.story_uid)\n THEN RAISE(ABORT,'writing note scene does not belong to branch story') END;\nEND;","CREATE TRIGGER IF NOT EXISTS trg_writing_scene_notes_owner_update BEFORE UPDATE OF branch_uid,scene_uid ON writing_scene_notes BEGIN\n SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM writing_scenes s JOIN writing_chapters c ON c.chapter_uid=s.chapter_uid JOIN writing_books b ON b.book_uid=c.book_uid JOIN writing_projects p ON p.project_uid=b.project_uid JOIN branches br ON br.branch_uid=NEW.branch_uid WHERE s.scene_uid=NEW.scene_uid AND p.story_uid=br.story_uid)\n THEN RAISE(ABORT,'writing note scene does not belong to branch story') END;\nEND;","CREATE TRIGGER IF NOT EXISTS trg_writing_scene_beats_owner_insert BEFORE INSERT ON writing_scene_beats BEGIN\n SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM writing_scenes s JOIN writing_chapters c ON c.chapter_uid=s.chapter_uid JOIN writing_books b ON b.book_uid=c.book_uid JOIN writing_projects p ON p.project_uid=b.project_uid JOIN branches br ON br.branch_uid=NEW.branch_uid WHERE s.scene_uid=NEW.scene_uid AND p.story_uid=br.story_uid)\n THEN RAISE(ABORT,'writing beat scene does not belong to branch story') END;\nEND;","CREATE TRIGGER IF NOT EXISTS trg_writing_scene_beats_owner_update BEFORE UPDATE OF branch_uid,scene_uid ON writing_scene_beats BEGIN\n SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM writing_scenes s JOIN writing_chapters c ON c.chapter_uid=s.chapter_uid JOIN writing_books b ON b.book_uid=c.book_uid JOIN writing_projects p ON p.project_uid=b.project_uid JOIN branches br ON br.branch_uid=NEW.branch_uid WHERE s.scene_uid=NEW.scene_uid AND p.story_uid=br.story_uid)\n THEN RAISE(ABORT,'writing beat scene does not belong to branch story') END;\nEND;"]:
            self.db.exec(statement)
        for trigger_sql in ["CREATE TRIGGER IF NOT EXISTS trg_wos_state_ai AFTER INSERT ON writing_object_state BEGIN UPDATE branches SET state_version=state_version+1 WHERE branch_uid=NEW.branch_uid; END;","CREATE TRIGGER IF NOT EXISTS trg_wos_state_au AFTER UPDATE ON writing_object_state WHEN OLD.branch_uid IS NOT NEW.branch_uid OR OLD.object_type IS NOT NEW.object_type OR OLD.object_uid IS NOT NEW.object_uid OR OLD.status IS NOT NEW.status OR OLD.outline_text IS NOT NEW.outline_text OR OLD.accepted_draft_uid IS NOT NEW.accepted_draft_uid OR OLD.metadata IS NOT NEW.metadata OR OLD.content_hash IS NOT NEW.content_hash OR OLD.lifecycle_state IS NOT NEW.lifecycle_state OR OLD.updated_at IS NOT NEW.updated_at BEGIN UPDATE branches SET state_version=state_version+1 WHERE branch_uid=OLD.branch_uid; UPDATE branches SET state_version=state_version+1 WHERE branch_uid=NEW.branch_uid AND NEW.branch_uid<>OLD.branch_uid; END;","CREATE TRIGGER IF NOT EXISTS trg_wos_state_ad AFTER DELETE ON writing_object_state BEGIN UPDATE branches SET state_version=state_version+1 WHERE branch_uid=OLD.branch_uid; END;","CREATE TRIGGER IF NOT EXISTS trg_wsn_state_ai AFTER INSERT ON writing_scene_notes BEGIN UPDATE branches SET state_version=state_version+1 WHERE branch_uid=NEW.branch_uid; END;","CREATE TRIGGER IF NOT EXISTS trg_wsn_state_au AFTER UPDATE ON writing_scene_notes WHEN OLD.note_uid IS NOT NEW.note_uid OR OLD.branch_uid IS NOT NEW.branch_uid OR OLD.scene_uid IS NOT NEW.scene_uid OR OLD.note_type IS NOT NEW.note_type OR OLD.content IS NOT NEW.content OR OLD.order_index IS NOT NEW.order_index OR OLD.lifecycle_state IS NOT NEW.lifecycle_state OR OLD.created_at IS NOT NEW.created_at OR OLD.updated_at IS NOT NEW.updated_at BEGIN UPDATE branches SET state_version=state_version+1 WHERE branch_uid=OLD.branch_uid; UPDATE branches SET state_version=state_version+1 WHERE branch_uid=NEW.branch_uid AND NEW.branch_uid<>OLD.branch_uid; END;","CREATE TRIGGER IF NOT EXISTS trg_wsn_state_ad AFTER DELETE ON writing_scene_notes BEGIN UPDATE branches SET state_version=state_version+1 WHERE branch_uid=OLD.branch_uid; END;","CREATE TRIGGER IF NOT EXISTS trg_wsb_state_ai AFTER INSERT ON writing_scene_beats BEGIN UPDATE branches SET state_version=state_version+1 WHERE branch_uid=NEW.branch_uid; END;","CREATE TRIGGER IF NOT EXISTS trg_wsb_state_au AFTER UPDATE ON writing_scene_beats WHEN OLD.beat_uid IS NOT NEW.beat_uid OR OLD.branch_uid IS NOT NEW.branch_uid OR OLD.scene_uid IS NOT NEW.scene_uid OR OLD.beat_order IS NOT NEW.beat_order OR OLD.beat_type IS NOT NEW.beat_type OR OLD.content IS NOT NEW.content OR OLD.is_optional IS NOT NEW.is_optional OR OLD.status IS NOT NEW.status OR OLD.lifecycle_state IS NOT NEW.lifecycle_state OR OLD.created_at IS NOT NEW.created_at OR OLD.updated_at IS NOT NEW.updated_at BEGIN UPDATE branches SET state_version=state_version+1 WHERE branch_uid=OLD.branch_uid; UPDATE branches SET state_version=state_version+1 WHERE branch_uid=NEW.branch_uid AND NEW.branch_uid<>OLD.branch_uid; END;","CREATE TRIGGER IF NOT EXISTS trg_wsb_state_ad AFTER DELETE ON writing_scene_beats BEGIN UPDATE branches SET state_version=state_version+1 WHERE branch_uid=OLD.branch_uid; END;"]:
            self.db.exec(trigger_sql)


    def _mig_019(self):
        """Scene/Chapter draft versions, explicit acceptance and immutable audit."""
        statements = [
            """CREATE TABLE IF NOT EXISTS writing_scene_drafts (
                draft_uid TEXT PRIMARY KEY, branch_uid TEXT NOT NULL REFERENCES branches(branch_uid) ON DELETE RESTRICT,
                scene_uid TEXT NOT NULL REFERENCES writing_scenes(scene_uid) ON DELETE RESTRICT,
                version_no INTEGER NOT NULL CHECK(version_no>=1), content TEXT NOT NULL CHECK(length(content)>0),
                content_hash TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'candidate'
                    CHECK(status IN ('candidate','review','accepted','rejected','archived')),
                source_type TEXT NOT NULL DEFAULT 'manual' CHECK(source_type IN ('generation','manual','revision','import')),
                source_message_uid TEXT, source_swipe_uid TEXT,
                source_revision INTEGER CHECK(source_revision IS NULL OR source_revision>=1),
                parent_draft_uid TEXT, reason TEXT NOT NULL DEFAULT '', metadata TEXT NOT NULL DEFAULT '{}',
                created_at INTEGER NOT NULL, accepted_at INTEGER,
                UNIQUE(branch_uid,scene_uid,version_no), UNIQUE(branch_uid,scene_uid,draft_uid),
                FOREIGN KEY(branch_uid,scene_uid,parent_draft_uid)
                    REFERENCES writing_scene_drafts(branch_uid,scene_uid,draft_uid) ON DELETE RESTRICT
            )""",
            """CREATE TABLE IF NOT EXISTS writing_chapter_drafts (
                draft_uid TEXT PRIMARY KEY, branch_uid TEXT NOT NULL REFERENCES branches(branch_uid) ON DELETE RESTRICT,
                chapter_uid TEXT NOT NULL REFERENCES writing_chapters(chapter_uid) ON DELETE RESTRICT,
                version_no INTEGER NOT NULL CHECK(version_no>=1), content TEXT NOT NULL CHECK(length(content)>0),
                content_hash TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'candidate'
                    CHECK(status IN ('candidate','review','accepted','rejected','archived')),
                source_type TEXT NOT NULL DEFAULT 'manual' CHECK(source_type IN ('generation','manual','revision','import')),
                source_message_uid TEXT, source_swipe_uid TEXT,
                source_revision INTEGER CHECK(source_revision IS NULL OR source_revision>=1),
                parent_draft_uid TEXT, reason TEXT NOT NULL DEFAULT '', metadata TEXT NOT NULL DEFAULT '{}',
                created_at INTEGER NOT NULL, accepted_at INTEGER,
                UNIQUE(branch_uid,chapter_uid,version_no), UNIQUE(branch_uid,chapter_uid,draft_uid),
                FOREIGN KEY(branch_uid,chapter_uid,parent_draft_uid)
                    REFERENCES writing_chapter_drafts(branch_uid,chapter_uid,draft_uid) ON DELETE RESTRICT
            )""",
            """CREATE TABLE IF NOT EXISTS writing_audit (
                audit_uid TEXT PRIMARY KEY, branch_uid TEXT NOT NULL REFERENCES branches(branch_uid) ON DELETE RESTRICT,
                object_type TEXT NOT NULL CHECK(object_type IN ('scene','chapter')), object_uid TEXT NOT NULL,
                draft_uid TEXT, action TEXT NOT NULL CHECK(action IN
                    ('candidate_created','patch_created','reviewed','rejected','accepted','fork_baseline')),
                before_hash TEXT, after_hash TEXT, reason TEXT NOT NULL DEFAULT '',
                actor TEXT NOT NULL DEFAULT 'user', source_message_uid TEXT, source_swipe_uid TEXT,
                source_revision INTEGER, is_baseline INTEGER NOT NULL DEFAULT 0 CHECK(is_baseline IN (0,1)),
                created_at INTEGER NOT NULL
            )""",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_scene_drafts_version ON writing_scene_drafts(branch_uid,scene_uid,version_no)",
            "CREATE INDEX IF NOT EXISTS idx_scene_drafts_branch_object ON writing_scene_drafts(branch_uid,scene_uid,status,version_no)",
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_chapter_drafts_version ON writing_chapter_drafts(branch_uid,chapter_uid,version_no)",
            "CREATE INDEX IF NOT EXISTS idx_chapter_drafts_branch_object ON writing_chapter_drafts(branch_uid,chapter_uid,status,version_no)",
            "CREATE INDEX IF NOT EXISTS idx_writing_audit_branch_object ON writing_audit(branch_uid,object_type,object_uid,created_at)",
            """CREATE TRIGGER IF NOT EXISTS trg_scene_draft_owner_insert BEFORE INSERT ON writing_scene_drafts BEGIN
                SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM writing_scenes s JOIN writing_chapters c ON c.chapter_uid=s.chapter_uid
                    JOIN writing_books b ON b.book_uid=c.book_uid JOIN writing_projects p ON p.project_uid=b.project_uid
                    JOIN branches br ON br.branch_uid=NEW.branch_uid WHERE s.scene_uid=NEW.scene_uid AND p.story_uid=br.story_uid)
                THEN RAISE(ABORT,'scene draft does not belong to branch story') END; END""",
            """CREATE TRIGGER IF NOT EXISTS trg_chapter_draft_owner_insert BEFORE INSERT ON writing_chapter_drafts BEGIN
                SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM writing_chapters c JOIN writing_books b ON b.book_uid=c.book_uid
                    JOIN writing_projects p ON p.project_uid=b.project_uid JOIN branches br ON br.branch_uid=NEW.branch_uid
                    WHERE c.chapter_uid=NEW.chapter_uid AND p.story_uid=br.story_uid)
                THEN RAISE(ABORT,'chapter draft does not belong to branch story') END; END""",
            """CREATE TRIGGER IF NOT EXISTS trg_scene_draft_immutable BEFORE UPDATE OF
                draft_uid,branch_uid,scene_uid,version_no,content,content_hash,source_type,source_message_uid,
                source_swipe_uid,source_revision,parent_draft_uid,reason,metadata,created_at ON writing_scene_drafts
                BEGIN SELECT RAISE(ABORT,'scene draft version content is immutable'); END""",
            """CREATE TRIGGER IF NOT EXISTS trg_chapter_draft_immutable BEFORE UPDATE OF
                draft_uid,branch_uid,chapter_uid,version_no,content,content_hash,source_type,source_message_uid,
                source_swipe_uid,source_revision,parent_draft_uid,reason,metadata,created_at ON writing_chapter_drafts
                BEGIN SELECT RAISE(ABORT,'chapter draft version content is immutable'); END""",
            "CREATE TRIGGER IF NOT EXISTS trg_scene_draft_no_delete BEFORE DELETE ON writing_scene_drafts BEGIN SELECT RAISE(ABORT,'scene draft versions cannot be deleted'); END",
            "CREATE TRIGGER IF NOT EXISTS trg_chapter_draft_no_delete BEFORE DELETE ON writing_chapter_drafts BEGIN SELECT RAISE(ABORT,'chapter draft versions cannot be deleted'); END",
            """CREATE TRIGGER IF NOT EXISTS trg_writing_accept_scene_insert BEFORE INSERT ON writing_object_state
                WHEN NEW.accepted_draft_uid IS NOT NULL AND NEW.object_type='scene' BEGIN
                SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM writing_scene_drafts d WHERE d.branch_uid=NEW.branch_uid
                    AND d.scene_uid=NEW.object_uid AND d.draft_uid=NEW.accepted_draft_uid AND d.status='accepted')
                THEN RAISE(ABORT,'accepted scene draft pointer mismatch') END; END""",
            """CREATE TRIGGER IF NOT EXISTS trg_writing_accept_chapter_insert BEFORE INSERT ON writing_object_state
                WHEN NEW.accepted_draft_uid IS NOT NULL AND NEW.object_type='chapter' BEGIN
                SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM writing_chapter_drafts d WHERE d.branch_uid=NEW.branch_uid
                    AND d.chapter_uid=NEW.object_uid AND d.draft_uid=NEW.accepted_draft_uid AND d.status='accepted')
                THEN RAISE(ABORT,'accepted chapter draft pointer mismatch') END; END""",
            """CREATE TRIGGER IF NOT EXISTS trg_writing_accept_scene_update BEFORE UPDATE OF accepted_draft_uid,branch_uid,object_type,object_uid
                ON writing_object_state WHEN NEW.accepted_draft_uid IS NOT NULL AND NEW.object_type='scene' BEGIN
                SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM writing_scene_drafts d WHERE d.branch_uid=NEW.branch_uid
                    AND d.scene_uid=NEW.object_uid AND d.draft_uid=NEW.accepted_draft_uid AND d.status='accepted')
                THEN RAISE(ABORT,'accepted scene draft pointer mismatch') END; END""",
            """CREATE TRIGGER IF NOT EXISTS trg_writing_accept_chapter_update BEFORE UPDATE OF accepted_draft_uid,branch_uid,object_type,object_uid
                ON writing_object_state WHEN NEW.accepted_draft_uid IS NOT NULL AND NEW.object_type='chapter' BEGIN
                SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM writing_chapter_drafts d WHERE d.branch_uid=NEW.branch_uid
                    AND d.chapter_uid=NEW.object_uid AND d.draft_uid=NEW.accepted_draft_uid AND d.status='accepted')
                THEN RAISE(ABORT,'accepted chapter draft pointer mismatch') END; END""",
            """CREATE TRIGGER IF NOT EXISTS trg_writing_audit_owner_insert BEFORE INSERT ON writing_audit BEGIN
                SELECT CASE
                WHEN NEW.object_type='scene' AND NOT EXISTS (SELECT 1 FROM writing_scenes s JOIN writing_chapters c ON c.chapter_uid=s.chapter_uid
                    JOIN writing_books b ON b.book_uid=c.book_uid JOIN writing_projects p ON p.project_uid=b.project_uid
                    JOIN branches br ON br.branch_uid=NEW.branch_uid WHERE s.scene_uid=NEW.object_uid AND p.story_uid=br.story_uid)
                    THEN RAISE(ABORT,'audit scene does not belong to branch story')
                WHEN NEW.object_type='chapter' AND NOT EXISTS (SELECT 1 FROM writing_chapters c JOIN writing_books b ON b.book_uid=c.book_uid
                    JOIN writing_projects p ON p.project_uid=b.project_uid JOIN branches br ON br.branch_uid=NEW.branch_uid
                    WHERE c.chapter_uid=NEW.object_uid AND p.story_uid=br.story_uid)
                    THEN RAISE(ABORT,'audit chapter does not belong to branch story') END; END""",
            """CREATE TRIGGER IF NOT EXISTS trg_scene_draft_status_transition BEFORE UPDATE OF status ON writing_scene_drafts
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
            END""",
            """CREATE TRIGGER IF NOT EXISTS trg_chapter_draft_status_transition BEFORE UPDATE OF status ON writing_chapter_drafts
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
            END""",
            "CREATE TRIGGER IF NOT EXISTS trg_writing_audit_immutable_update BEFORE UPDATE ON writing_audit BEGIN SELECT RAISE(ABORT,'writing audit is append-only'); END",
            "CREATE TRIGGER IF NOT EXISTS trg_writing_audit_immutable_delete BEFORE DELETE ON writing_audit BEGIN SELECT RAISE(ABORT,'writing audit is append-only'); END"
        ]
        for statement in statements:
            self.db.exec(statement)

    def _verify_structure(self):
        """Проверяет наличие всех таблиц и ключевых колонок. Бросает StorageError."""
        required_tables = {"meta","branches","messages","entities","events","ledger",
                           "record_deps","wal","quarantine","summaries","init_cards",
                           "scene_state","message_revisions","branch_snapshots",
                            "writing_projects","writing_series","writing_books","writing_arcs",
                            "writing_chapters","writing_scenes","writing_object_state","writing_scene_notes","writing_scene_beats",
                            "writing_scene_drafts","writing_chapter_drafts","writing_audit","writing_canon_proposals","writing_canon_proposal_audit","agent_reports",
                            "writing_freeform_documents","writing_freeform_drafts","writing_freeform_state","writing_freeform_audit",
                            "fts_narrative"}
        present = {r["name"] for r in self.db.query("SELECT name FROM sqlite_master WHERE type='table'")}
        missing = required_tables - present
        if missing:
            raise StorageError("missing tables: " + ",".join(sorted(missing)))
        required_cols = {
            "meta": {"key","value"},
            "branches": {"branch_uid","story_uid","chat_uid","parent_branch_uid","state_version"},
            "branch_snapshots": {"snapshot_uid","child_branch_uid","parent_branch_uid","parent_state_version",
                                 "payload","content_hash","created_at"},
            "messages": {"message_uid","branch_uid","current_revision","current_swipe_uid"},
            "message_revisions": {"message_uid","branch_uid","swipe_uid","revision","source_state_version",
                                  "content_hash","parsed_payload","lifecycle_state","created_at"},
            "entities": {"entity_uid","branch_uid","entity_type","normalized_name"},
            "events": {"event_uid","branch_uid","seq","actors","priority","content_hash",
                       "source_message_uid","source_swipe_uid","source_revision","source_state_version"},
            "ledger": {"record_uid","branch_uid","idempotency_key","rec_type","field_path",
                       "scope","known_by","links","content_hash","record_version","source_message_uid",
                       "source_swipe_uid","source_revision","source_state_version"},
            "record_deps": {"parent_record_uid","child_record_uid"},
            "wal": {"txid","seq","state","payload"},
            "quarantine": {"reason","payload","created_at"},
            "summaries": {"branch_uid","kind","last_event_id","content","source_message_uid",
                          "source_swipe_uid","source_revision","source_state_version","content_hash"},
            "init_cards": {"card_uid","branch_uid","card_type","entity_id","payload","source_message_uid",
                           "source_swipe_uid","source_revision","source_state_version"},
            "scene_state": {"scene_uid","branch_uid","message_uid","source_swipe_uid","source_revision",
                            "source_state_version","content_hash","payload","lifecycle_state"},
            "writing_object_state": {"branch_uid","object_type","object_uid","status","outline_text","accepted_draft_uid","metadata","content_hash","lifecycle_state","updated_at"},
            "writing_scene_notes": {"note_uid","branch_uid","scene_uid","note_type","content","order_index","lifecycle_state","created_at","updated_at"},
            "writing_scene_beats": {"beat_uid","branch_uid","scene_uid","beat_order","beat_type","content","is_optional","status","lifecycle_state","created_at","updated_at"},
            "writing_scene_drafts": {"draft_uid","branch_uid","scene_uid","version_no","content","content_hash","status","source_type","parent_draft_uid","created_at","accepted_at"},
            "writing_chapter_drafts": {"draft_uid","branch_uid","chapter_uid","version_no","content","content_hash","status","source_type","parent_draft_uid","created_at","accepted_at"},
            "writing_audit": {"audit_uid","branch_uid","object_type","object_uid","draft_uid","action","before_hash","after_hash","reason","actor","is_baseline","created_at"},
            "writing_canon_proposals": {"proposal_uid","branch_uid","target_type","target_uid","source_draft_uid","source_hash","proposed_record","rationale","status","created_by","created_at","reviewed_by","review_reason","reviewed_at","applied_record_uid","applied_at"},
            "writing_canon_proposal_audit": {"audit_uid","proposal_uid","branch_uid","action","actor","reason","created_at"},
            "agent_reports": {"report_uid","branch_uid","role_id","provider","model","request_uid","branch_state_version","target_type","target_uid","source_draft_uid","source_version_no","source_content_hash","prompt_text","prompt_hash","context_source_refs","context_stats","report_text","report_hash","created_at"},
            "writing_freeform_documents": {"document_uid","story_uid","title","metadata","created_at","updated_at"},
            "writing_freeform_drafts": {"draft_uid","branch_uid","document_uid","version_no","content","content_hash","status","source_type","source_message_uid","source_swipe_uid","source_revision","parent_draft_uid","reason","metadata","created_at","accepted_at"},
            "writing_freeform_state": {"branch_uid","document_uid","status","accepted_draft_uid","metadata","updated_at"},
            "writing_freeform_audit": {"audit_uid","branch_uid","document_uid","draft_uid","action","before_hash","after_hash","reason","actor","source_message_uid","source_swipe_uid","source_revision","is_baseline","created_at"},
        }
        for table, need in required_cols.items():
            have = {r["name"] for r in self.db.query("PRAGMA table_info(%s)" % table)}
            miss = need - have
            if miss:
                raise StorageError("table %s missing cols: %s" % (table, ",".join(sorted(miss))))
        required_indexes = {"idx_message_revisions_branch","idx_events_source","idx_ledger_source",
                            "idx_init_source","idx_summaries_source","idx_scene_source","idx_branch_snapshots_parent",
                             "idx_writing_series_project_order","idx_writing_books_series_order",
                             "idx_writing_books_standalone_order","idx_writing_arcs_book_order",
                             "idx_writing_chapters_book_order","idx_writing_chapters_book_number",
                             "idx_writing_scenes_chapter_order","idx_writing_scenes_chapter_number",
                             "idx_writing_books_project","idx_writing_arcs_book",
                             "idx_writing_chapters_book","idx_writing_scenes_chapter",
                             "idx_writing_notes_scene_order","idx_writing_notes_branch_scene",
                             "idx_writing_beats_scene_order","idx_writing_beats_branch_scene","idx_writing_object_state_lookup",
                            "idx_scene_drafts_version","idx_scene_drafts_branch_object","idx_chapter_drafts_version",
                            "idx_chapter_drafts_branch_object","idx_writing_audit_branch_object","idx_canon_proposals_branch_status","idx_canon_proposals_source",
                             "idx_agent_reports_branch_created","idx_agent_reports_branch_role_created"}
        indexes = {r["name"] for r in self.db.query("SELECT name FROM sqlite_master WHERE type='index'")}
        missing_indexes = required_indexes - indexes
        if missing_indexes:
            raise StorageError("missing indexes: " + ",".join(sorted(missing_indexes)))
        required_triggers = {"trg_writing_object_state_owner_insert","trg_writing_object_state_owner_update",
                             "trg_writing_scene_notes_owner_insert","trg_writing_scene_notes_owner_update",
                             "trg_writing_scene_beats_owner_insert","trg_writing_scene_beats_owner_update",
                             "trg_wos_state_ai","trg_wos_state_au","trg_wos_state_ad","trg_wsn_state_ai","trg_wsn_state_au","trg_wsn_state_ad","trg_wsb_state_ai","trg_wsb_state_au","trg_wsb_state_ad",
                             "trg_scene_draft_owner_insert","trg_chapter_draft_owner_insert",
                             "trg_scene_draft_immutable","trg_chapter_draft_immutable",
                             "trg_scene_draft_no_delete","trg_chapter_draft_no_delete",
                             "trg_writing_accept_scene_insert","trg_writing_accept_chapter_insert",
                             "trg_writing_accept_scene_update","trg_writing_accept_chapter_update",
                             "trg_writing_audit_owner_insert","trg_scene_draft_status_transition","trg_chapter_draft_status_transition",
                             "trg_writing_audit_immutable_update",
                             "trg_writing_audit_immutable_delete","trg_agent_reports_immutable_update","trg_agent_reports_immutable_delete","trg_canon_proposal_immutable","trg_canon_proposal_status","trg_canon_proposal_no_delete","trg_canon_proposal_audit_immutable_update","trg_canon_proposal_audit_immutable_delete",
                             "trg_freeform_draft_owner_insert","trg_freeform_state_owner_insert","trg_freeform_draft_immutable",
                             "trg_freeform_audit_immutable_update","trg_freeform_audit_immutable_delete",
                             "trg_freeform_draft_no_delete","trg_freeform_draft_status_transition",
                             "trg_writing_accept_freeform_insert","trg_writing_accept_freeform_update",
                             "trg_fts_scene_draft_insert","trg_fts_scene_draft_update",
                             "trg_fts_chapter_draft_insert","trg_fts_chapter_draft_update",
                             "trg_fts_freeform_draft_insert","trg_fts_freeform_draft_update",
                             "trg_fts_scene_note_insert","trg_fts_scene_note_update",
                             "trg_fts_ledger_insert","trg_fts_ledger_update",
                             "trg_fts_scene_draft_delete","trg_fts_chapter_draft_delete",
                             "trg_fts_freeform_draft_delete","trg_fts_scene_note_delete","trg_fts_ledger_delete"}
        triggers = {r["name"] for r in self.db.query("SELECT name FROM sqlite_master WHERE type='trigger'")}
        if required_triggers - triggers:
            raise StorageError("missing writing ownership triggers: " + ",".join(sorted(required_triggers - triggers)))
        fk_errors = self.db.query("PRAGMA foreign_key_check")
        if fk_errors:
            raise StorageError("foreign_key_check failed: %d violation(s)" % len(fk_errors))

    def _mig_0110(self):
        """Branch-local freeform manuscript documents, immutable candidates and acceptance."""
        statements = [
            """CREATE TABLE IF NOT EXISTS writing_freeform_documents (
                document_uid TEXT PRIMARY KEY,
                story_uid TEXT NOT NULL,
                title TEXT NOT NULL DEFAULT '',
                metadata TEXT NOT NULL DEFAULT '{}',
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL
            )""",
            """CREATE TABLE IF NOT EXISTS writing_freeform_drafts (
                draft_uid TEXT PRIMARY KEY,
                branch_uid TEXT NOT NULL REFERENCES branches(branch_uid) ON DELETE RESTRICT,
                document_uid TEXT NOT NULL REFERENCES writing_freeform_documents(document_uid) ON DELETE RESTRICT,
                version_no INTEGER NOT NULL CHECK(version_no>=1),
                content TEXT NOT NULL CHECK(length(content)>0),
                content_hash TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'candidate'
                    CHECK(status IN ('candidate','review','accepted','rejected','archived')),
                source_type TEXT NOT NULL DEFAULT 'manual'
                    CHECK(source_type IN ('generation','manual','revision','import')),
                source_message_uid TEXT, source_swipe_uid TEXT,
                source_revision INTEGER CHECK(source_revision IS NULL OR source_revision>=1),
                parent_draft_uid TEXT, reason TEXT NOT NULL DEFAULT '',
                metadata TEXT NOT NULL DEFAULT '{}',
                created_at INTEGER NOT NULL, accepted_at INTEGER,
                UNIQUE(branch_uid,document_uid,version_no),
                UNIQUE(branch_uid,document_uid,draft_uid),
                FOREIGN KEY(branch_uid,document_uid,parent_draft_uid)
                    REFERENCES writing_freeform_drafts(branch_uid,document_uid,draft_uid) ON DELETE RESTRICT
            )""",
            """CREATE TABLE IF NOT EXISTS writing_freeform_state (
                branch_uid TEXT NOT NULL REFERENCES branches(branch_uid) ON DELETE RESTRICT,
                document_uid TEXT NOT NULL REFERENCES writing_freeform_documents(document_uid) ON DELETE RESTRICT,
                status TEXT NOT NULL DEFAULT 'drafting'
                    CHECK(status IN ('drafting','review','accepted','archived')),
                accepted_draft_uid TEXT,
                metadata TEXT NOT NULL DEFAULT '{}',
                updated_at INTEGER NOT NULL,
                PRIMARY KEY(branch_uid,document_uid),
                FOREIGN KEY(branch_uid,document_uid,accepted_draft_uid)
                    REFERENCES writing_freeform_drafts(branch_uid,document_uid,draft_uid) ON DELETE RESTRICT
            )""",
            """CREATE TABLE IF NOT EXISTS writing_freeform_audit (
                audit_uid TEXT PRIMARY KEY,
                branch_uid TEXT NOT NULL REFERENCES branches(branch_uid) ON DELETE RESTRICT,
                document_uid TEXT NOT NULL REFERENCES writing_freeform_documents(document_uid) ON DELETE RESTRICT,
                draft_uid TEXT,
                action TEXT NOT NULL CHECK(action IN
                    ('document_created','candidate_created','patch_created','reviewed','rejected','accepted','fork_baseline')),
                before_hash TEXT, after_hash TEXT, reason TEXT NOT NULL DEFAULT '',
                actor TEXT NOT NULL DEFAULT 'user',
                source_message_uid TEXT, source_swipe_uid TEXT, source_revision INTEGER,
                is_baseline INTEGER NOT NULL DEFAULT 0 CHECK(is_baseline IN (0,1)),
                created_at INTEGER NOT NULL,
                FOREIGN KEY(branch_uid,document_uid,draft_uid)
                    REFERENCES writing_freeform_drafts(branch_uid,document_uid,draft_uid) ON DELETE RESTRICT
            )""",
            "CREATE INDEX IF NOT EXISTS idx_freeform_drafts_branch_document ON writing_freeform_drafts(branch_uid,document_uid,version_no)",
            "CREATE INDEX IF NOT EXISTS idx_freeform_audit_branch_document ON writing_freeform_audit(branch_uid,document_uid,created_at)",
            """CREATE TRIGGER IF NOT EXISTS trg_freeform_draft_owner_insert BEFORE INSERT ON writing_freeform_drafts BEGIN
                SELECT CASE WHEN NOT EXISTS (
                    SELECT 1 FROM writing_freeform_documents d JOIN branches b ON b.branch_uid=NEW.branch_uid
                    WHERE d.document_uid=NEW.document_uid AND d.story_uid=b.story_uid)
                THEN RAISE(ABORT,'freeform document does not belong to branch story') END;
            END""",
            """CREATE TRIGGER IF NOT EXISTS trg_freeform_state_owner_insert BEFORE INSERT ON writing_freeform_state BEGIN
                SELECT CASE WHEN NOT EXISTS (
                    SELECT 1 FROM writing_freeform_documents d JOIN branches b ON b.branch_uid=NEW.branch_uid
                    WHERE d.document_uid=NEW.document_uid AND d.story_uid=b.story_uid)
                THEN RAISE(ABORT,'freeform document does not belong to branch story') END;
            END""",
            """CREATE TRIGGER IF NOT EXISTS trg_freeform_draft_immutable BEFORE UPDATE OF
                draft_uid,branch_uid,document_uid,version_no,content,content_hash,source_type,
                source_message_uid,source_swipe_uid,source_revision,parent_draft_uid,reason,metadata,created_at
                ON writing_freeform_drafts BEGIN
                SELECT RAISE(ABORT,'freeform draft version content is immutable');
            END""",
            """CREATE TRIGGER IF NOT EXISTS trg_freeform_audit_immutable_update BEFORE UPDATE ON writing_freeform_audit BEGIN
                SELECT RAISE(ABORT,'freeform audit is append-only');
            END""",
            """CREATE TRIGGER IF NOT EXISTS trg_freeform_audit_immutable_delete BEFORE DELETE ON writing_freeform_audit BEGIN
                SELECT RAISE(ABORT,'freeform audit is append-only');
            END"""
        ]
        for statement in statements:
            self.db.exec(statement)


    # ---------- ветки ----------


    def _mig_0111(self):
        """Explicit Canon Proposal review/application with append-only proposal audit."""
        statements = [
            """CREATE TABLE IF NOT EXISTS writing_canon_proposals (
                proposal_uid TEXT PRIMARY KEY,
                branch_uid TEXT NOT NULL REFERENCES branches(branch_uid) ON DELETE RESTRICT,
                target_type TEXT NOT NULL CHECK(target_type IN ('freeform','scene','chapter')),
                target_uid TEXT NOT NULL,
                source_draft_uid TEXT NOT NULL,
                source_hash TEXT NOT NULL,
                proposed_record TEXT NOT NULL,
                rationale TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'pending'
                    CHECK(status IN ('pending','approved','rejected','applied')),
                created_by TEXT NOT NULL DEFAULT 'user',
                created_at INTEGER NOT NULL,
                reviewed_by TEXT,
                review_reason TEXT NOT NULL DEFAULT '',
                reviewed_at INTEGER,
                applied_record_uid TEXT,
                applied_at INTEGER,
                UNIQUE(branch_uid,source_draft_uid,source_hash)
            )""",
            """CREATE TABLE IF NOT EXISTS writing_canon_proposal_audit (
                audit_uid TEXT PRIMARY KEY,
                proposal_uid TEXT NOT NULL REFERENCES writing_canon_proposals(proposal_uid) ON DELETE RESTRICT,
                branch_uid TEXT NOT NULL REFERENCES branches(branch_uid) ON DELETE RESTRICT,
                action TEXT NOT NULL CHECK(action IN ('created','approved','rejected','applied')),
                actor TEXT NOT NULL, reason TEXT NOT NULL DEFAULT '', created_at INTEGER NOT NULL
            )""",
            "CREATE INDEX IF NOT EXISTS idx_canon_proposals_branch_status ON writing_canon_proposals(branch_uid,status,created_at)",
            "CREATE INDEX IF NOT EXISTS idx_canon_proposals_source ON writing_canon_proposals(branch_uid,source_draft_uid)",
            """CREATE TRIGGER IF NOT EXISTS trg_canon_proposal_immutable BEFORE UPDATE OF
                proposal_uid,branch_uid,target_type,target_uid,source_draft_uid,source_hash,
                proposed_record,rationale,created_by,created_at ON writing_canon_proposals BEGIN
                SELECT RAISE(ABORT,'Canon Proposal source and payload are immutable');
            END""",
            """CREATE TRIGGER IF NOT EXISTS trg_canon_proposal_status BEFORE UPDATE OF status ON writing_canon_proposals
            WHEN NOT ((OLD.status='pending' AND NEW.status IN ('approved','rejected')) OR
                      (OLD.status='approved' AND NEW.status='applied'))
            BEGIN SELECT RAISE(ABORT,'invalid Canon Proposal status transition'); END""",
            """CREATE TRIGGER IF NOT EXISTS trg_canon_proposal_no_delete BEFORE DELETE ON writing_canon_proposals BEGIN
                SELECT RAISE(ABORT,'Canon Proposals are retained for audit');
            END""",
            """CREATE TRIGGER IF NOT EXISTS trg_canon_proposal_audit_immutable_update
                BEFORE UPDATE ON writing_canon_proposal_audit BEGIN
                SELECT RAISE(ABORT,'Canon Proposal audit is append-only');
            END""",
            """CREATE TRIGGER IF NOT EXISTS trg_canon_proposal_audit_immutable_delete
                BEFORE DELETE ON writing_canon_proposal_audit BEGIN
                SELECT RAISE(ABORT,'Canon Proposal audit is append-only');
            END"""
        ]
        for statement in statements:
            self.db.exec(statement)

    def _mig_0112(self):
        """Add immutable branch-scoped Agent Reports; reports are not manuscript or Canon state."""
        statements = [
            """CREATE TABLE IF NOT EXISTS agent_reports (
                report_uid TEXT PRIMARY KEY,
                branch_uid TEXT NOT NULL REFERENCES branches(branch_uid) ON DELETE RESTRICT,
                role_id TEXT NOT NULL CHECK(role_id IN ('planner','continuity_editor','line_editor','reader')),
                provider TEXT NOT NULL,
                model TEXT NOT NULL,
                request_uid TEXT NOT NULL UNIQUE,
                branch_state_version INTEGER NOT NULL CHECK(branch_state_version >= 0),
                target_type TEXT CHECK(target_type IS NULL OR target_type IN ('freeform','scene','chapter')),
                target_uid TEXT,
                source_draft_uid TEXT,
                source_version_no INTEGER,
                source_content_hash TEXT,
                prompt_text TEXT NOT NULL CHECK(length(prompt_text) BETWEEN 1 AND 20000),
                prompt_hash TEXT NOT NULL CHECK(length(prompt_hash)=64),
                context_source_refs TEXT NOT NULL DEFAULT '[]',
                context_stats TEXT NOT NULL DEFAULT '{}',
                report_text TEXT NOT NULL CHECK(length(report_text) BETWEEN 1 AND 300000),
                report_hash TEXT NOT NULL CHECK(length(report_hash)=64),
                created_at INTEGER NOT NULL,
                CHECK((source_draft_uid IS NULL AND source_version_no IS NULL AND source_content_hash IS NULL)
                   OR (source_draft_uid IS NOT NULL AND source_version_no IS NOT NULL
                       AND source_content_hash IS NOT NULL AND target_type IS NOT NULL AND target_uid IS NOT NULL))
            )""",
            "CREATE INDEX IF NOT EXISTS idx_agent_reports_branch_created ON agent_reports(branch_uid,created_at DESC)",
            "CREATE INDEX IF NOT EXISTS idx_agent_reports_branch_role_created ON agent_reports(branch_uid,role_id,created_at DESC)",
            """CREATE TRIGGER IF NOT EXISTS trg_agent_reports_immutable_update BEFORE UPDATE ON agent_reports
               BEGIN SELECT RAISE(ABORT,'Agent Reports are immutable'); END""",
            """CREATE TRIGGER IF NOT EXISTS trg_agent_reports_immutable_delete BEFORE DELETE ON agent_reports
               BEGIN SELECT RAISE(ABORT,'Agent Reports are retained for audit'); END"""
        ]
        for statement in statements:
            self.db.exec(statement)

    def _mig_0113(self):
        """Bring Freeform drafts to parity with scene/chapter drafts (defense-in-depth).

        Adds no-delete, a strict status machine and accepted-pointer validation so
        freeform candidates cannot be deleted or accepted from a rejected state and
        the accepted pointer always resolves to an accepted draft.
        """
        statements = [
            """CREATE TRIGGER IF NOT EXISTS trg_freeform_draft_no_delete BEFORE DELETE ON writing_freeform_drafts
               BEGIN SELECT RAISE(ABORT,'freeform draft versions cannot be deleted'); END""",
            """CREATE TRIGGER IF NOT EXISTS trg_freeform_draft_status_transition BEFORE UPDATE OF status ON writing_freeform_drafts
               WHEN NEW.status<>OLD.status BEGIN
               SELECT CASE WHEN NOT ((OLD.status='candidate' AND NEW.status IN ('review','accepted','rejected'))
                   OR (OLD.status='review' AND NEW.status IN ('accepted','rejected'))
                   OR (OLD.status='accepted' AND NEW.status='archived'))
                   THEN RAISE(ABORT,'invalid freeform draft status transition') END;
               SELECT CASE WHEN NEW.status='archived' AND EXISTS
                   (SELECT 1 FROM writing_freeform_state WHERE accepted_draft_uid=OLD.draft_uid)
                   THEN RAISE(ABORT,'cannot archive the currently accepted freeform draft') END;
               SELECT CASE WHEN NEW.status='accepted' AND NEW.accepted_at IS NULL
                   THEN RAISE(ABORT,'accepted freeform draft requires accepted_at') END;
               END""",
            """CREATE TRIGGER IF NOT EXISTS trg_writing_accept_freeform_insert BEFORE INSERT ON writing_freeform_state
               WHEN NEW.accepted_draft_uid IS NOT NULL BEGIN
               SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM writing_freeform_drafts d WHERE d.branch_uid=NEW.branch_uid
                   AND d.document_uid=NEW.document_uid AND d.draft_uid=NEW.accepted_draft_uid AND d.status='accepted')
               THEN RAISE(ABORT,'accepted freeform draft pointer mismatch') END; END""",
            """CREATE TRIGGER IF NOT EXISTS trg_writing_accept_freeform_update BEFORE UPDATE OF accepted_draft_uid,branch_uid,document_uid
               ON writing_freeform_state WHEN NEW.accepted_draft_uid IS NOT NULL BEGIN
               SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM writing_freeform_drafts d WHERE d.branch_uid=NEW.branch_uid
                   AND d.document_uid=NEW.document_uid AND d.draft_uid=NEW.accepted_draft_uid AND d.status='accepted')
               THEN RAISE(ABORT,'accepted freeform draft pointer mismatch') END; END""",
        ]
        for statement in statements:
            self.db.exec(statement)

    def _mig_0114(self):
        """Full-text narrative index (FTS5) with branch/lifecycle-scoped sync triggers.

        The index is derived state: it never participates in integrity hashing and
        its triggers only touch fts_narrative, never branches.state_version. POV ACL
        is enforced at query time in SearchMixin, not in SQL.
        """
        statements = [
            """CREATE VIRTUAL TABLE IF NOT EXISTS fts_narrative USING fts5(
                branch_uid UNINDEXED,
                source_kind UNINDEXED,
                source_uid UNINDEXED,
                parent_uid UNINDEXED,
                title,
                body,
                tokenize = 'unicode61 remove_diacritics 2'
            )""",
            # scene drafts
            """CREATE TRIGGER IF NOT EXISTS trg_fts_scene_draft_insert AFTER INSERT ON writing_scene_drafts
               WHEN NEW.status='accepted' BEGIN
               INSERT INTO fts_narrative(branch_uid,source_kind,source_uid,parent_uid,title,body)
               VALUES(NEW.branch_uid,'scene_draft',NEW.draft_uid,NEW.scene_uid,'',NEW.content);
               END""",
            """CREATE TRIGGER IF NOT EXISTS trg_fts_scene_draft_update AFTER UPDATE OF status ON writing_scene_drafts
               WHEN NEW.status='accepted' OR OLD.status='accepted' BEGIN
               DELETE FROM fts_narrative WHERE source_kind='scene_draft' AND source_uid=NEW.draft_uid;
               INSERT INTO fts_narrative(branch_uid,source_kind,source_uid,parent_uid,title,body)
               SELECT NEW.branch_uid,'scene_draft',NEW.draft_uid,NEW.scene_uid,'',NEW.content
               WHERE NEW.status='accepted';
               END""",
            # chapter drafts
            """CREATE TRIGGER IF NOT EXISTS trg_fts_chapter_draft_insert AFTER INSERT ON writing_chapter_drafts
               WHEN NEW.status='accepted' BEGIN
               INSERT INTO fts_narrative(branch_uid,source_kind,source_uid,parent_uid,title,body)
               VALUES(NEW.branch_uid,'chapter_draft',NEW.draft_uid,NEW.chapter_uid,'',NEW.content);
               END""",
            """CREATE TRIGGER IF NOT EXISTS trg_fts_chapter_draft_update AFTER UPDATE OF status ON writing_chapter_drafts
               WHEN NEW.status='accepted' OR OLD.status='accepted' BEGIN
               DELETE FROM fts_narrative WHERE source_kind='chapter_draft' AND source_uid=NEW.draft_uid;
               INSERT INTO fts_narrative(branch_uid,source_kind,source_uid,parent_uid,title,body)
               SELECT NEW.branch_uid,'chapter_draft',NEW.draft_uid,NEW.chapter_uid,'',NEW.content
               WHERE NEW.status='accepted';
               END""",
            # freeform drafts
            """CREATE TRIGGER IF NOT EXISTS trg_fts_freeform_draft_insert AFTER INSERT ON writing_freeform_drafts
               WHEN NEW.status='accepted' BEGIN
               INSERT INTO fts_narrative(branch_uid,source_kind,source_uid,parent_uid,title,body)
               VALUES(NEW.branch_uid,'freeform_draft',NEW.draft_uid,NEW.document_uid,'',NEW.content);
               END""",
            """CREATE TRIGGER IF NOT EXISTS trg_fts_freeform_draft_update AFTER UPDATE OF status ON writing_freeform_drafts
               WHEN NEW.status='accepted' OR OLD.status='accepted' BEGIN
               DELETE FROM fts_narrative WHERE source_kind='freeform_draft' AND source_uid=NEW.draft_uid;
               INSERT INTO fts_narrative(branch_uid,source_kind,source_uid,parent_uid,title,body)
               SELECT NEW.branch_uid,'freeform_draft',NEW.draft_uid,NEW.document_uid,'',NEW.content
               WHERE NEW.status='accepted';
               END""",
            # scene notes
            """CREATE TRIGGER IF NOT EXISTS trg_fts_scene_note_insert AFTER INSERT ON writing_scene_notes
               WHEN NEW.lifecycle_state='active' BEGIN
               INSERT INTO fts_narrative(branch_uid,source_kind,source_uid,parent_uid,title,body)
               VALUES(NEW.branch_uid,'scene_note',NEW.note_uid,NEW.scene_uid,NEW.note_type,NEW.content);
               END""",
            """CREATE TRIGGER IF NOT EXISTS trg_fts_scene_note_update AFTER UPDATE OF lifecycle_state,content ON writing_scene_notes
               BEGIN
               DELETE FROM fts_narrative WHERE source_kind='scene_note' AND source_uid=NEW.note_uid;
               INSERT INTO fts_narrative(branch_uid,source_kind,source_uid,parent_uid,title,body)
               SELECT NEW.branch_uid,'scene_note',NEW.note_uid,NEW.scene_uid,NEW.note_type,NEW.content
               WHERE NEW.lifecycle_state='active';
               END""",
            # ledger
            """CREATE TRIGGER IF NOT EXISTS trg_fts_ledger_insert AFTER INSERT ON ledger
               WHEN NEW.lifecycle_state='active' AND NEW.assertion_status='active' BEGIN
               INSERT INTO fts_narrative(branch_uid,source_kind,source_uid,parent_uid,title,body)
               VALUES(NEW.branch_uid,'ledger',NEW.record_uid,NEW.rec_type,NEW.field_path,NEW.now_value);
               END""",
            """CREATE TRIGGER IF NOT EXISTS trg_fts_ledger_update AFTER UPDATE OF lifecycle_state,assertion_status,now_value ON ledger
               BEGIN
               DELETE FROM fts_narrative WHERE source_kind='ledger' AND source_uid=NEW.record_uid;
               INSERT INTO fts_narrative(branch_uid,source_kind,source_uid,parent_uid,title,body)
               SELECT NEW.branch_uid,'ledger',NEW.record_uid,NEW.rec_type,NEW.field_path,NEW.now_value
               WHERE NEW.lifecycle_state='active' AND NEW.assertion_status='active';
               END""",
        ]
        for statement in statements:
            self.db.exec(statement)
        # One-time backfill so existing databases get a populated index.
        self.db.exec(
            "INSERT INTO fts_narrative(branch_uid,source_kind,source_uid,parent_uid,title,body) "
            "SELECT branch_uid,'scene_draft',draft_uid,scene_uid,'',content FROM writing_scene_drafts WHERE status='accepted'")
        self.db.exec(
            "INSERT INTO fts_narrative(branch_uid,source_kind,source_uid,parent_uid,title,body) "
            "SELECT branch_uid,'chapter_draft',draft_uid,chapter_uid,'',content FROM writing_chapter_drafts WHERE status='accepted'")
        self.db.exec(
            "INSERT INTO fts_narrative(branch_uid,source_kind,source_uid,parent_uid,title,body) "
            "SELECT branch_uid,'freeform_draft',draft_uid,document_uid,'',content FROM writing_freeform_drafts WHERE status='accepted'")
        self.db.exec(
            "INSERT INTO fts_narrative(branch_uid,source_kind,source_uid,parent_uid,title,body) "
            "SELECT branch_uid,'scene_note',note_uid,scene_uid,note_type,content FROM writing_scene_notes WHERE lifecycle_state='active'")
        self.db.exec(
            "INSERT INTO fts_narrative(branch_uid,source_kind,source_uid,parent_uid,title,body) "
            "SELECT branch_uid,'ledger',record_uid,rec_type,field_path,now_value FROM ledger "
            "WHERE lifecycle_state='active' AND assertion_status='active'")

    def _mig_0115(self):
        """Harden the FTS index: prefix index for speed and AFTER DELETE sync for purge.

        Rebuilds fts_narrative with ``prefix='2 3 4'`` so short-prefix queries do
        not scan the whole term B-tree, and adds AFTER DELETE triggers so a future
        physical purge of inactive rows also cleans the index (soft-delete is
        already covered by the AFTER UPDATE triggers from _mig_0114).
        """
        self.db.exec("DROP TABLE IF EXISTS fts_narrative")
        self.db.exec(
            "CREATE VIRTUAL TABLE fts_narrative USING fts5("
            "branch_uid UNINDEXED, source_kind UNINDEXED, source_uid UNINDEXED, parent_uid UNINDEXED, "
            "title, body, tokenize = 'unicode61 remove_diacritics 2', prefix='2 3 4')")
        statements = [
            """CREATE TRIGGER IF NOT EXISTS trg_fts_scene_draft_delete AFTER DELETE ON writing_scene_drafts
               BEGIN DELETE FROM fts_narrative WHERE source_kind='scene_draft' AND source_uid=OLD.draft_uid; END""",
            """CREATE TRIGGER IF NOT EXISTS trg_fts_chapter_draft_delete AFTER DELETE ON writing_chapter_drafts
               BEGIN DELETE FROM fts_narrative WHERE source_kind='chapter_draft' AND source_uid=OLD.draft_uid; END""",
            """CREATE TRIGGER IF NOT EXISTS trg_fts_freeform_draft_delete AFTER DELETE ON writing_freeform_drafts
               BEGIN DELETE FROM fts_narrative WHERE source_kind='freeform_draft' AND source_uid=OLD.draft_uid; END""",
            """CREATE TRIGGER IF NOT EXISTS trg_fts_scene_note_delete AFTER DELETE ON writing_scene_notes
               BEGIN DELETE FROM fts_narrative WHERE source_kind='scene_note' AND source_uid=OLD.note_uid; END""",
            """CREATE TRIGGER IF NOT EXISTS trg_fts_ledger_delete AFTER DELETE ON ledger
               BEGIN DELETE FROM fts_narrative WHERE source_kind='ledger' AND source_uid=OLD.record_uid; END""",
        ]
        for statement in statements:
            self.db.exec(statement)
        # Repopulate the rebuilt index from current active/accepted rows.
        self.db.exec(
            "INSERT INTO fts_narrative(branch_uid,source_kind,source_uid,parent_uid,title,body) "
            "SELECT branch_uid,'scene_draft',draft_uid,scene_uid,'',content FROM writing_scene_drafts WHERE status='accepted'")
        self.db.exec(
            "INSERT INTO fts_narrative(branch_uid,source_kind,source_uid,parent_uid,title,body) "
            "SELECT branch_uid,'chapter_draft',draft_uid,chapter_uid,'',content FROM writing_chapter_drafts WHERE status='accepted'")
        self.db.exec(
            "INSERT INTO fts_narrative(branch_uid,source_kind,source_uid,parent_uid,title,body) "
            "SELECT branch_uid,'freeform_draft',draft_uid,document_uid,'',content FROM writing_freeform_drafts WHERE status='accepted'")
        self.db.exec(
            "INSERT INTO fts_narrative(branch_uid,source_kind,source_uid,parent_uid,title,body) "
            "SELECT branch_uid,'scene_note',note_uid,scene_uid,note_type,content FROM writing_scene_notes WHERE lifecycle_state='active'")
        self.db.exec(
            "INSERT INTO fts_narrative(branch_uid,source_kind,source_uid,parent_uid,title,body) "
            "SELECT branch_uid,'ledger',record_uid,rec_type,field_path,now_value FROM ledger "
            "WHERE lifecycle_state='active' AND assertion_status='active'")

    def _mig_0116(self):
        """Widen the writing_audit action CHECK with scene_split/scene_merge.

        Phase 7 slice 5 (Split/Merge Scene) audits structural scene surgery
        through writing_audit, whose 0.1.9-era CHECK is closed to the draft
        lifecycle actions. SQLite cannot ALTER a CHECK constraint, so rebuild
        the table under a temp name (FK enforcement off during the copy, then
        a foreign_key_check gate) and recreate index/triggers verbatim.
        """
        self.db.exec("PRAGMA foreign_keys=OFF")
        try:
            self.db.exec("DROP INDEX IF EXISTS idx_writing_audit_branch_object")
            self.db.exec("DROP TRIGGER IF EXISTS trg_writing_audit_owner_insert")
            self.db.exec("DROP TRIGGER IF EXISTS trg_writing_audit_immutable_update")
            self.db.exec("DROP TRIGGER IF EXISTS trg_writing_audit_immutable_delete")
            self.db.exec(
                "CREATE TABLE writing_audit_new ("
                "audit_uid TEXT PRIMARY KEY, branch_uid TEXT NOT NULL REFERENCES branches(branch_uid) ON DELETE RESTRICT,"
                " object_type TEXT NOT NULL CHECK(object_type IN ('scene','chapter')), object_uid TEXT NOT NULL,"
                " draft_uid TEXT, action TEXT NOT NULL CHECK(action IN"
                " ('candidate_created','patch_created','reviewed','rejected','accepted','fork_baseline','scene_split','scene_merge')),"
                " before_hash TEXT, after_hash TEXT, reason TEXT NOT NULL DEFAULT '',"
                " actor TEXT NOT NULL DEFAULT 'user', source_message_uid TEXT, source_swipe_uid TEXT,"
                " source_revision INTEGER, is_baseline INTEGER NOT NULL DEFAULT 0 CHECK(is_baseline IN (0,1)),"
                " created_at INTEGER NOT NULL)")
            self.db.exec(
                "INSERT INTO writing_audit_new "
                "SELECT * FROM writing_audit")
            self.db.exec("DROP TABLE writing_audit")
            self.db.exec("ALTER TABLE writing_audit_new RENAME TO writing_audit")
            self.db.exec(
                "CREATE INDEX IF NOT EXISTS idx_writing_audit_branch_object "
                "ON writing_audit(branch_uid,object_type,object_uid,created_at)")
            self.db.exec(
                "CREATE TRIGGER IF NOT EXISTS trg_writing_audit_owner_insert BEFORE INSERT ON writing_audit BEGIN "
                "SELECT CASE "
                "WHEN NEW.object_type='scene' AND NOT EXISTS (SELECT 1 FROM writing_scenes s JOIN writing_chapters c ON c.chapter_uid=s.chapter_uid "
                "JOIN writing_books b ON b.book_uid=c.book_uid JOIN writing_projects p ON p.project_uid=b.project_uid "
                "JOIN branches br ON br.branch_uid=NEW.branch_uid WHERE s.scene_uid=NEW.object_uid AND p.story_uid=br.story_uid) "
                "THEN RAISE(ABORT,'audit scene does not belong to branch story') "
                "WHEN NEW.object_type='chapter' AND NOT EXISTS (SELECT 1 FROM writing_chapters c JOIN writing_books b ON b.book_uid=c.book_uid "
                "JOIN writing_projects p ON p.project_uid=b.project_uid JOIN branches br ON br.branch_uid=NEW.branch_uid "
                "WHERE c.chapter_uid=NEW.object_uid AND p.story_uid=br.story_uid) "
                "THEN RAISE(ABORT,'audit chapter does not belong to branch story') END; END")
            self.db.exec(
                "CREATE TRIGGER IF NOT EXISTS trg_writing_audit_immutable_update "
                "BEFORE UPDATE ON writing_audit BEGIN SELECT RAISE(ABORT,'writing audit is append-only'); END")
            self.db.exec(
                "CREATE TRIGGER IF NOT EXISTS trg_writing_audit_immutable_delete "
                "BEFORE DELETE ON writing_audit BEGIN SELECT RAISE(ABORT,'writing audit is append-only'); END")
            fk_errors = self.db.query("PRAGMA foreign_key_check")
            if fk_errors:
                raise StorageError("foreign_key_check failed after writing_audit rebuild: %d violation(s)" % len(fk_errors))
        finally:
            self.db.exec("PRAGMA foreign_keys=ON")

    def _mig_0117(self):
        """Widen the writing_audit action CHECK with chapter_moved/scene_moved.

        Phase 8 slice 8.1 (Nested Tree DnD) audits structural moves of chapters
        and scenes through writing_audit; the 0.1.16 CHECK only admits the
        draft lifecycle actions plus scene_split/scene_merge. SQLite cannot
        ALTER a CHECK constraint, so rebuild the table under a temp name (FK
        enforcement off during the copy, then a foreign_key_check gate) and
        recreate index/triggers verbatim — same pattern as _mig_0116.
        """
        self.db.exec("PRAGMA foreign_keys=OFF")
        try:
            self.db.exec("DROP INDEX IF EXISTS idx_writing_audit_branch_object")
            self.db.exec("DROP TRIGGER IF EXISTS trg_writing_audit_owner_insert")
            self.db.exec("DROP TRIGGER IF EXISTS trg_writing_audit_immutable_update")
            self.db.exec("DROP TRIGGER IF EXISTS trg_writing_audit_immutable_delete")
            self.db.exec(
                "CREATE TABLE writing_audit_new ("
                "audit_uid TEXT PRIMARY KEY, branch_uid TEXT NOT NULL REFERENCES branches(branch_uid) ON DELETE RESTRICT,"
                " object_type TEXT NOT NULL CHECK(object_type IN ('scene','chapter')), object_uid TEXT NOT NULL,"
                " draft_uid TEXT, action TEXT NOT NULL CHECK(action IN"
                " ('candidate_created','patch_created','reviewed','rejected','accepted','fork_baseline','scene_split','scene_merge','chapter_moved','scene_moved')),"
                " before_hash TEXT, after_hash TEXT, reason TEXT NOT NULL DEFAULT '',"
                " actor TEXT NOT NULL DEFAULT 'user', source_message_uid TEXT, source_swipe_uid TEXT,"
                " source_revision INTEGER, is_baseline INTEGER NOT NULL DEFAULT 0 CHECK(is_baseline IN (0,1)),"
                " created_at INTEGER NOT NULL)")
            self.db.exec(
                "INSERT INTO writing_audit_new "
                "SELECT * FROM writing_audit")
            self.db.exec("DROP TABLE writing_audit")
            self.db.exec("ALTER TABLE writing_audit_new RENAME TO writing_audit")
            self.db.exec(
                "CREATE INDEX IF NOT EXISTS idx_writing_audit_branch_object "
                "ON writing_audit(branch_uid,object_type,object_uid,created_at)")
            self.db.exec(
                "CREATE TRIGGER IF NOT EXISTS trg_writing_audit_owner_insert BEFORE INSERT ON writing_audit BEGIN "
                "SELECT CASE "
                "WHEN NEW.object_type='scene' AND NOT EXISTS (SELECT 1 FROM writing_scenes s JOIN writing_chapters c ON c.chapter_uid=s.chapter_uid "
                "JOIN writing_books b ON b.book_uid=c.book_uid JOIN writing_projects p ON p.project_uid=b.project_uid "
                "JOIN branches br ON br.branch_uid=NEW.branch_uid WHERE s.scene_uid=NEW.object_uid AND p.story_uid=br.story_uid) "
                "THEN RAISE(ABORT,'audit scene does not belong to branch story') "
                "WHEN NEW.object_type='chapter' AND NOT EXISTS (SELECT 1 FROM writing_chapters c JOIN writing_books b ON b.book_uid=c.book_uid "
                "JOIN writing_projects p ON p.project_uid=b.project_uid JOIN branches br ON br.branch_uid=NEW.branch_uid "
                "WHERE c.chapter_uid=NEW.object_uid AND p.story_uid=br.story_uid) "
                "THEN RAISE(ABORT,'audit chapter does not belong to branch story') END; END")
            self.db.exec(
                "CREATE TRIGGER IF NOT EXISTS trg_writing_audit_immutable_update "
                "BEFORE UPDATE ON writing_audit BEGIN SELECT RAISE(ABORT,'writing audit is append-only'); END")
            self.db.exec(
                "CREATE TRIGGER IF NOT EXISTS trg_writing_audit_immutable_delete "
                "BEFORE DELETE ON writing_audit BEGIN SELECT RAISE(ABORT,'writing audit is append-only'); END")
            fk_errors = self.db.query("PRAGMA foreign_key_check")
            if fk_errors:
                raise StorageError("foreign_key_check failed after writing_audit rebuild: %d violation(s)" % len(fk_errors))
        finally:
            self.db.exec("PRAGMA foreign_keys=ON")

"""Modular NovelForge Adapter implementation."""
from .common import *
from .schema import SchemaMixin
from .branches import BranchMixin
from .drafts import DraftMixin
from .ledger import LedgerMixin
from .lifecycle import LifecycleMixin
from .orchestration import OrchestrationMixin
from .freeform import FreeformMixin
from .candidates import CandidateMixin
from .context import ContextMixin
from .writing import WritingMixin
from .canon_proposals import CanonProposalMixin
from .continuity_review import DeclaredContinuityMixin
from .editorial_review import EditorialReviewMixin
from .agent_reports import AgentReportMixin
from .search import SearchMixin
from .analytics import AnalyticsMixin


class Adapter(SchemaMixin, BranchMixin, DraftMixin, LedgerMixin, LifecycleMixin,
              OrchestrationMixin, FreeformMixin, CandidateMixin, ContextMixin,
              WritingMixin, CanonProposalMixin, DeclaredContinuityMixin, EditorialReviewMixin, AgentReportMixin,
              SearchMixin, AnalyticsMixin):
    def __init__(self, db_path, registry_dict, pov_mode="limited"):
        self.db = SQLiteStore(db_path)
        self.registry = FieldRegistry(registry_dict)
        self.validator = Validator(self.registry)
        self.acl = KnowledgeAccessController(pov_mode)
        self._ensure_schema()
        self._recover_on_startup()

    def close(self):
        self.db.close()


from .tests_compat import run_infra_tests, run_integration_tests
__all__ = [name for name in globals() if not name.startswith('__')]

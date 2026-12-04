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

class Adapter(SchemaMixin, BranchMixin, DraftMixin, LedgerMixin, LifecycleMixin,
              OrchestrationMixin, FreeformMixin, CandidateMixin, ContextMixin, WritingMixin, CanonProposalMixin, DeclaredContinuityMixin, EditorialReviewMixin)::
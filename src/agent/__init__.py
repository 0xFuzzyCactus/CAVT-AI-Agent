"""A owns retrieval, ranking and model orchestration over authorized evidence."""

from src.agent.agent import AgentRunResult, DocumentationAgent
from src.agent.citations import build_verified_citations, evidence_to_citation
from src.agent.classification import (
    FilingLLMOutput,
    FilingRecommendationResult,
    GuideEntry,
    ReviewerOverrideResult,
    apply_reviewer_override,
    parse_guide_entries,
    recommend_filing,
)
from src.agent.config import (
    DEFAULT_EMBEDDING_DIMENSIONS,
    DEFAULT_EMBEDDING_MODEL,
    DEFAULT_LLM_MODEL,
    AgentConfig,
)
from src.agent.embeddings import EmbeddingProvider, GeminiEmbeddingClient, normalize_vector
from src.agent.followups import (
    FollowUpCandidate,
    FollowUpCertainty,
    FollowUpExtractionResult,
    extract_followup_candidates,
    identify_pending_followups,
)
from src.agent.llm import (
    DEFAULT_THINKING_LEVEL,
    GeminiLLMClient,
    GroundedLLMOutput,
    LLMProvider,
)
from src.agent.reranker import rerank_candidates
from src.agent.retrieval import BilingualRetriever, IndexedDocument, RetrievalOutput
from src.agent.summarization import (
    AgreementSummaryResult,
    ConflictFinding,
    TimelineEntry,
    build_chronological_timeline,
    detect_evidence_conflicts,
    summarize_partner_agreement,
)
from src.agent.versioning import FamilyVersionResolution, VersioningReport, resolve_versions

__all__ = [
    "AgentConfig",
    "AgentRunResult",
    "AgreementSummaryResult",
    "BilingualRetriever",
    "ConflictFinding",
    "DEFAULT_EMBEDDING_DIMENSIONS",
    "DEFAULT_EMBEDDING_MODEL",
    "DEFAULT_LLM_MODEL",
    "DEFAULT_THINKING_LEVEL",
    "DocumentationAgent",
    "EmbeddingProvider",
    "FamilyVersionResolution",
    "FilingLLMOutput",
    "FilingRecommendationResult",
    "FollowUpCandidate",
    "FollowUpCertainty",
    "FollowUpExtractionResult",
    "GeminiEmbeddingClient",
    "GeminiLLMClient",
    "GroundedLLMOutput",
    "GuideEntry",
    "IndexedDocument",
    "LLMProvider",
    "RetrievalOutput",
    "ReviewerOverrideResult",
    "TimelineEntry",
    "VersioningReport",
    "apply_reviewer_override",
    "build_chronological_timeline",
    "build_verified_citations",
    "detect_evidence_conflicts",
    "evidence_to_citation",
    "extract_followup_candidates",
    "identify_pending_followups",
    "normalize_vector",
    "parse_guide_entries",
    "recommend_filing",
    "rerank_candidates",
    "resolve_versions",
    "summarize_partner_agreement",
]

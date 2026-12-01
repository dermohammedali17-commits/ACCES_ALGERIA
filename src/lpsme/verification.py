from __future__ import annotations

import math
import re
from typing import ClassVar

from pydantic import BaseModel, ConfigDict, Field

from src.lpsme.models import (
    EvidenceCitation,
    OrganizationRecord,
    RelationshipClaim,
    VerificationStatus,
)
from src.lpsme.sources import (
    ALGERIAN_OFFICIAL_SOURCES,
    SourceAuthorityTier,
)


class VerificationOutcome(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    entity_id: str = Field(min_length=1)
    previous_status: VerificationStatus
    approved_status: VerificationStatus
    has_legal_identity_source: bool
    max_confidence: float = Field(ge=0.0, le=1.0)
    reason: str = Field(min_length=1)


class EvidenceVerificationGate:
    """Enforce evidence-backed verification before promoting entities."""

    IDENTIFIER_SOURCE_MAP: ClassVar[dict[str, tuple[str, ...]]] = {
        "CNRC_SIDJILCOM": ("rc_number", "nif_number"),
        "GLEIF_LEI": ("lei_code",),
    }

    APPROVED_REGISTRY_METHODS: ClassVar[frozenset[str]] = frozenset({
        "OFFICIAL_REGISTRY_LOOKUP",
    })

    APPROVED_RELATIONSHIP_METHODS: ClassVar[frozenset[str]] = frozenset({
        "OFFICIAL_REGISTRY_LOOKUP",
        "OFFICIAL_DOCUMENT",
        "CORPORATE_OFFICIAL_PUBLICATION",
        "REGULATORY_PUBLICATION",
    })

    TRUSTED_RELATIONSHIP_TIERS: ClassVar[frozenset[SourceAuthorityTier]] = (
        frozenset({
            SourceAuthorityTier.OFFICIAL_ALGERIAN_PRIMARY,
            SourceAuthorityTier.INTERNATIONAL_REGISTRY,
            SourceAuthorityTier.CORPORATE_PRIMARY,
        })
    )

    def __init__(self, min_confidence: float = 0.85) -> None:
        if (
            isinstance(min_confidence, bool)
            or not isinstance(min_confidence, (int, float))
            or not math.isfinite(min_confidence)
            or not 0.0 <= min_confidence <= 1.0
        ):
            raise ValueError("min_confidence must be between 0.0 and 1.0.")

        self.min_confidence = float(min_confidence)

    @staticmethod
    def _normalize_identifier(value: str) -> str:
        return re.sub(r"[^A-Z0-9]", "", value.upper())

    @classmethod
    def _extract_identifier_reference(
        cls,
        source_code: str,
        source_reference: str,
    ) -> str:
        normalized = cls._normalize_identifier(source_reference)

        # CNRC references may contain an explicit RC- prefix.
        if source_code == "CNRC_SIDJILCOM" and normalized.startswith("RC"):
            normalized = normalized[2:]

        return normalized

    def _matches_registered_identifier(
        self,
        org: OrganizationRecord,
        source_code: str,
        source_reference: str,
    ) -> bool:
        fields = self.IDENTIFIER_SOURCE_MAP.get(source_code, ())

        reference = self._extract_identifier_reference(
            source_code,
            source_reference,
        )

        if not reference:
            return False

        for field_name in fields:
            identifier = getattr(org, field_name)

            if not identifier:
                continue

            if reference == self._normalize_identifier(identifier):
                return True

        return False

    @staticmethod
    def _is_valid_citation(citation: EvidenceCitation) -> bool:
        return bool(
            citation.citation_id.strip()
            and citation.source_reference.strip()
            and citation.extracted_excerpt.strip()
            and citation.extraction_method.strip()
            and math.isfinite(citation.confidence)
        )

    def _qualifying_legal_citations(
        self,
        org: OrganizationRecord,
    ) -> list[EvidenceCitation]:
        qualifying: list[EvidenceCitation] = []

        for citation in org.citations:
            source = ALGERIAN_OFFICIAL_SOURCES.get(citation.source_code)

            if source is None:
                continue

            if not source.establishes_legal_identity:
                continue

            if source.tier not in {
                SourceAuthorityTier.OFFICIAL_ALGERIAN_PRIMARY,
                SourceAuthorityTier.INTERNATIONAL_REGISTRY,
            }:
                continue

            if citation.extraction_method not in self.APPROVED_REGISTRY_METHODS:
                continue

            if not self._is_valid_citation(citation):
                continue

            if not self._matches_registered_identifier(
                org,
                citation.source_code,
                citation.source_reference,
            ):
                continue

            qualifying.append(citation)

        return qualifying

    def get_qualifying_legal_citations(
        self,
        org: OrganizationRecord,
    ) -> tuple[EvidenceCitation, ...]:
        """Return immutable legal citations that pass registry checks."""
        return tuple(self._qualifying_legal_citations(org))

    def evaluate_organization(
        self,
        org: OrganizationRecord,
        *,
        has_unresolved_conflicts: bool = False,
    ) -> VerificationOutcome:
        qualifying = self._qualifying_legal_citations(org)

        max_confidence = max(
            (citation.confidence for citation in qualifying),
            default=0.0,
        )

        has_legal_source = bool(qualifying)

        if org.verification_status == VerificationStatus.REJECTED:
            status = VerificationStatus.REJECTED
            reason = "Rejected organizations cannot be automatically promoted."

        elif has_unresolved_conflicts:
            status = VerificationStatus.EVIDENCE_REVIEW
            reason = "Unresolved source conflict requires human evidence review."

        elif has_legal_source and max_confidence >= self.min_confidence:
            status = VerificationStatus.VERIFIED
            reason = (
                "Legal identity evidence passed source authority, "
                "extraction method, exact identifier matching, "
                "and confidence checks."
            )

        else:
            status = VerificationStatus.EVIDENCE_REVIEW
            reason = (
                "Insufficient qualifying legal identity evidence; "
                "human evidence review is required."
            )

        return VerificationOutcome(
            entity_id=org.org_id,
            previous_status=org.verification_status,
            approved_status=status,
            has_legal_identity_source=has_legal_source,
            max_confidence=max_confidence,
            reason=reason,
        )

    def evaluate_relationship(
        self,
        rel: RelationshipClaim,
    ) -> VerificationOutcome:
        qualifying: list[EvidenceCitation] = []

        for citation in rel.citations:
            source = ALGERIAN_OFFICIAL_SOURCES.get(citation.source_code)

            if source is None:
                continue

            if source.tier not in self.TRUSTED_RELATIONSHIP_TIERS:
                continue

            if citation.extraction_method not in (
                self.APPROVED_RELATIONSHIP_METHODS
            ):
                continue

            if not self._is_valid_citation(citation):
                continue

            qualifying.append(citation)

        max_confidence = max(
            (citation.confidence for citation in qualifying),
            default=0.0,
        )

        verified = (
            bool(qualifying)
            and max_confidence >= self.min_confidence
        )

        return VerificationOutcome(
            entity_id=rel.relationship_id,
            previous_status=rel.verification_status,
            approved_status=(
                VerificationStatus.VERIFIED
                if verified
                else VerificationStatus.EVIDENCE_REVIEW
            ),
            has_legal_identity_source=False,
            max_confidence=max_confidence,
            reason=(
                "Relationship has qualifying documentary evidence."
                if verified
                else "Relationship evidence is insufficient or unqualified."
            ),
        )

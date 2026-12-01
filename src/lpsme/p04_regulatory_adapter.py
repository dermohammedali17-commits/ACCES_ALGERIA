from __future__ import annotations

from datetime import UTC, datetime

from src.lpsme.models import OrganizationRecord
from src.lpsme.regulatory import (
    GateDecision as RegulatoryDecision,
)
from src.lpsme.regulatory import (
    RegulatoryGateAssessment,
)
from src.lpsme.verification import EvidenceVerificationGate
from src.scoring.p04_engine import (
    GateAssessment,
    GateDecision,
    GateId,
)


class RegulatoryP04Adapter:
    """Conservative bridge from verified LPSME regulatory evidence to P04."""

    def __init__(
        self,
        verification_gate: EvidenceVerificationGate | None = None,
    ) -> None:
        self.verification_gate = (
            verification_gate or EvidenceVerificationGate()
        )

    def create_legal_admissibility_gate(
        self,
        org: OrganizationRecord,
        assessment: RegulatoryGateAssessment,
        *,
        assessed_by: str,
    ) -> GateAssessment:
        if assessment.org_id != org.org_id:
            raise ValueError(
                "Regulatory assessment organization ID does not match."
            )

        verification = self.verification_gate.evaluate_organization(org)

        citations = (
            self.verification_gate.get_qualifying_legal_citations(org)
        )
        evidence_refs = [citation.citation_id for citation in citations]

        decision = GateDecision.UNKNOWN
        rationale = (
            "Insufficient verified legal identity evidence. "
            "Human review is required."
        )

        if (
            verification.approved_status.value == "VERIFIED"
            and evidence_refs
            and assessment.decision == RegulatoryDecision.ELIGIBLE
            and not assessment.blocking_reasons
        ):
            decision = GateDecision.PASS
            rationale = (
                "Legal identity passed the approved registry verification "
                "checks, and the regulatory assessment reports eligibility."
            )

        # CONDITIONAL and INELIGIBLE remain UNKNOWN until their
        # individual conditions/reasons have independently linked evidence.

        return GateAssessment(
            gate_id=GateId.LEGAL_ADMISSIBILITY,
            decision=decision,
            assessed_by=assessed_by,
            assessed_at=datetime.now(UTC),
            rationale=rationale,
            evidence_refs=(
                evidence_refs if decision == GateDecision.PASS else []
            ),
        )

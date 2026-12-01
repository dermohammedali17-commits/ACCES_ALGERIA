from __future__ import annotations

import pytest

from src.lpsme.models import (
    EvidenceCitation,
    OrganizationRecord,
    PartnerType,
    StakeholderCategory,
    VerificationStatus,
)
from src.lpsme.p04_regulatory_adapter import RegulatoryP04Adapter
from src.lpsme.regulatory import (
    GateDecision as RegulatoryDecision,
)
from src.lpsme.regulatory import (
    RegulatoryGateAssessment,
)
from src.scoring.p04_engine import GateDecision, GateId


def make_org(
    status: VerificationStatus = VerificationStatus.VERIFIED,
) -> OrganizationRecord:
    citation = EvidenceCitation(
        citation_id="CNRC-EVIDENCE-001",
        source_code="CNRC_SIDJILCOM",
        source_reference="RC-16/00-9988776B22",
        extraction_method="OFFICIAL_REGISTRY_LOOKUP",
        extracted_excerpt="Official registry identity record.",
        confidence=0.98,
    )

    return OrganizationRecord(
        org_id="ORG-ADAPTER-001",
        legal_name="Atlas Motors",
        rc_number="16/00-9988776B22",
        partner_types=[PartnerType.DISTRIBUTOR],
        stakeholder_category=StakeholderCategory.COMMERCIAL_STAKEHOLDER,
        verification_status=status,
        citations=[citation],
    )


def make_assessment(
    decision: RegulatoryDecision,
) -> RegulatoryGateAssessment:
    return RegulatoryGateAssessment(
        org_id="ORG-ADAPTER-001",
        sector="Luxury Automotive",
        decision=decision,
        passed_checks=["ENTITY_VERIFICATION_CONFIRMED"],
        regulatory_references=["CNRC Commercial Registry Rules"],
    )


def test_verified_eligible_organization_maps_to_p04_pass() -> None:
    org = make_org()
    assessment = make_assessment(RegulatoryDecision.ELIGIBLE)

    result = RegulatoryP04Adapter().create_legal_admissibility_gate(
        org,
        assessment,
        assessed_by="qualified_reviewer",
    )

    assert result.gate_id == GateId.LEGAL_ADMISSIBILITY
    assert result.decision == GateDecision.PASS
    assert "CNRC-EVIDENCE-001" in result.evidence_refs


def test_unverified_organization_with_identifier_maps_to_unknown() -> None:
    org = make_org(VerificationStatus.DISCOVERED)
    assessment = make_assessment(RegulatoryDecision.UNKNOWN)

    result = RegulatoryP04Adapter().create_legal_admissibility_gate(
        org,
        assessment,
        assessed_by="qualified_reviewer",
    )

    assert result.decision == GateDecision.UNKNOWN
    assert result.evidence_refs == []


@pytest.mark.parametrize(
    "regulatory_decision",
    [
        RegulatoryDecision.CONDITIONAL,
        RegulatoryDecision.INELIGIBLE,
    ],
)
def test_conditional_and_ineligible_require_linked_evidence(
    regulatory_decision: RegulatoryDecision,
) -> None:
    org = make_org()
    assessment = make_assessment(regulatory_decision)

    result = RegulatoryP04Adapter().create_legal_admissibility_gate(
        org,
        assessment,
        assessed_by="qualified_reviewer",
    )

    assert result.decision == GateDecision.UNKNOWN
    assert result.evidence_refs == []


def test_organization_id_mismatch_is_rejected() -> None:
    org = make_org()
    assessment = RegulatoryGateAssessment(
        org_id="DIFFERENT-ORG",
        sector="Luxury Automotive",
        decision=RegulatoryDecision.ELIGIBLE,
    )

    with pytest.raises(ValueError, match="organization ID"):
        RegulatoryP04Adapter().create_legal_admissibility_gate(
            org,
            assessment,
            assessed_by="qualified_reviewer",
        )


def test_unapproved_source_cannot_produce_p04_pass() -> None:
    org = make_org()
    unapproved_citation = EvidenceCitation(
        citation_id="UNAPPROVED-001",
        source_code="UNAPPROVED_SOURCE",
        source_reference="16/00-9988776B22",
        extraction_method="OFFICIAL_REGISTRY_LOOKUP",
        extracted_excerpt="Unapproved source record.",
        confidence=0.99,
    )

    org = org.model_copy(update={"citations": [unapproved_citation]})
    assessment = make_assessment(RegulatoryDecision.ELIGIBLE)

    result = RegulatoryP04Adapter().create_legal_admissibility_gate(
        org,
        assessment,
        assessed_by="qualified_reviewer",
    )

    assert result.decision == GateDecision.UNKNOWN
    assert result.evidence_refs == []

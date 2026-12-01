from src.lpsme.models import (
    EvidenceCitation,
    OrganizationRecord,
    StakeholderCategory,
    VerificationStatus,
)
from src.lpsme.verification import EvidenceVerificationGate


def make_citation(reference: str, confidence: float = 0.98):
    return EvidenceCitation(
        citation_id="C-TEST",
        source_code="CNRC_SIDJILCOM",
        source_reference=reference,
        extraction_method="OFFICIAL_REGISTRY_LOOKUP",
        extracted_excerpt="Official registry record",
        confidence=confidence,
    )


def make_org(reference: str):
    return OrganizationRecord(
        org_id="ORG-TEST",
        legal_name="Test Organization",
        rc_number=reference,
        stakeholder_category=StakeholderCategory.COMMERCIAL_STAKEHOLDER,
        citations=[make_citation("RC-" + reference)],
    )


def test_exact_identifier_match_is_verified():
    org = make_org("16001122334B20")

    result = EvidenceVerificationGate().evaluate_organization(org)

    assert result.approved_status == VerificationStatus.VERIFIED


def test_partial_identifier_match_is_rejected():
    org = OrganizationRecord(
        org_id="ORG-PARTIAL",
        legal_name="Test Organization",
        rc_number="16001122334B20",
        stakeholder_category=StakeholderCategory.COMMERCIAL_STAKEHOLDER,
        citations=[make_citation("RC-16001122334B2")],
    )

    result = EvidenceVerificationGate().evaluate_organization(org)

    assert result.approved_status == VerificationStatus.EVIDENCE_REVIEW
    assert result.has_legal_identity_source is False


def test_low_confidence_evidence_requires_review():
    org = OrganizationRecord(
        org_id="ORG-LOW",
        legal_name="Test Organization",
        rc_number="16001122334B20",
        stakeholder_category=StakeholderCategory.COMMERCIAL_STAKEHOLDER,
        citations=[make_citation("RC-16001122334B20", 0.50)],
    )

    result = EvidenceVerificationGate().evaluate_organization(org)

    assert result.approved_status == VerificationStatus.EVIDENCE_REVIEW
    assert result.max_confidence == 0.50


def test_unresolved_conflict_prevents_verification():
    org = make_org("16001122334B20")

    result = EvidenceVerificationGate().evaluate_organization(
        org,
        has_unresolved_conflicts=True,
    )

    assert result.approved_status == VerificationStatus.EVIDENCE_REVIEW


def test_rejected_organization_cannot_be_promoted():
    org = make_org("16001122334B20")

    org = org.model_copy(
        update={"verification_status": VerificationStatus.REJECTED}
    )

    result = EvidenceVerificationGate().evaluate_organization(org)

    assert result.approved_status == VerificationStatus.REJECTED

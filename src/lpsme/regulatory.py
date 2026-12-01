from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, ConfigDict, Field

from src.lpsme.models import (
    OrganizationRecord,
    PartnerType,
    VerificationStatus,
)


class GateDecision(str, Enum):
    UNKNOWN = "UNKNOWN"
    ELIGIBLE = "ELIGIBLE"
    CONDITIONAL = "CONDITIONAL"
    INELIGIBLE = "INELIGIBLE"


class RegulatoryGateAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    org_id: str = Field(min_length=1)
    sector: str = Field(min_length=1)
    decision: GateDecision
    passed_checks: list[str] = Field(default_factory=list)
    blocking_reasons: list[str] = Field(default_factory=list)
    regulatory_references: list[str] = Field(default_factory=list)


class RegulatoryEligibilityEngine:
    """Deterministic Algerian sectoral and legal eligibility gates for LPSME."""

    def evaluate_partner(
        self,
        org: OrganizationRecord,
        sector: str,
        required_nae_prefixes: list[str] | None = None,
    ) -> RegulatoryGateAssessment:
        passed: list[str] = []
        blocks: list[str] = []
        refs: list[str] = [
            "Law 22-18 Investment Law",
            "CNRC Commercial Registry Rules",
        ]

        verified = org.verification_status in {
            VerificationStatus.VERIFIED,
            VerificationStatus.QUALIFIED,
        }

        if verified:
            passed.append("ENTITY_VERIFICATION_CONFIRMED")
        else:
            blocks.append(
                f"Entity status {org.verification_status.value} "
                "is not VERIFIED or QUALIFIED."
            )

        has_legal_identifier = bool(
            org.rc_number or org.nif_number or org.lei_code
        )

        if org.country.strip().lower() == "algeria":
            if not (org.rc_number or org.nif_number):
                blocks.append(
                    "Missing Algerian RC or NIF registration identifier."
                )
            else:
                passed.append("LEGAL_IDENTIFIER_PRESENT")
        elif has_legal_identifier:
            passed.append("LEGAL_IDENTIFIER_PRESENT")
        else:
            blocks.append("Missing legal registration identifier.")

        sec_lower = sector.strip().lower()

        if "automotive" in sec_lower:
            refs.append("Executive Decree 22-383 (Vehicle Dealerships)")

            allowed_types = {
                PartnerType.DISTRIBUTOR,
                PartnerType.COMMERCIAL_PARTNER,
                PartnerType.STRATEGIC_PARTNER,
                PartnerType.OPERATIONAL_PARTNER,
            }

            if any(partner_type in allowed_types for partner_type in org.partner_types):
                passed.append("AUTOMOTIVE_PARTNER_ROLE_VALID")
            else:
                blocks.append(
                    "Automotive sector requires Distributor, Commercial, "
                    "Operational, or Strategic partner role."
                )

        elif "tourism" in sec_lower or "hospitality" in sec_lower:
            refs.append("Law 03-02 Coastal & Tourism Zone Regulation")
            passed.append("TOURISM_SECTOR_BASELINE_CHECKED")

        if required_nae_prefixes:
            nae_match = any(
                code.startswith(prefix)
                for code in org.nae_codes
                for prefix in required_nae_prefixes
            )

            if nae_match:
                passed.append("NAE_ACTIVITY_CODE_MATCHED")
            else:
                blocks.append(
                    "Missing required CNRC NAE activity prefix: "
                    f"{required_nae_prefixes}"
                )

        # A rejected entity is ineligible.
        if org.verification_status == VerificationStatus.REJECTED:
            decision = GateDecision.INELIGIBLE

        # An unverified entity remains unknown, regardless of its identifiers.
        elif not verified:
            decision = GateDecision.UNKNOWN

        # Verified entities with unresolved regulatory requirements are conditional.
        elif blocks:
            decision = GateDecision.CONDITIONAL

        else:
            decision = GateDecision.ELIGIBLE

        return RegulatoryGateAssessment(
            org_id=org.org_id,
            sector=sector,
            decision=decision,
            passed_checks=passed,
            blocking_reasons=blocks,
            regulatory_references=refs,
        )

from __future__ import annotations

from dataclasses import dataclass

from src.data.mie.engine import MarketIntelligenceEngine
from src.data.mie.models import EvidenceBundle
from src.lpsme.dossier import (
    LPSMEDossierBuilder,
    PartnerIntelligenceDossier,
)
from src.lpsme.graph import LocalPartnerGraphEngine
from src.lpsme.mie_integration import (
    MarketIntelligenceContext,
    MIELPSMEAdapter,
)
from src.lpsme.models import OrganizationRecord
from src.lpsme.network import LPSMENetworkIntelligence
from src.lpsme.regulatory import RegulatoryEligibilityEngine
from src.lpsme.scoring import LPSMEIndependentScorer
from src.lpsme.verification import EvidenceVerificationGate


@dataclass(frozen=True)
class PartnerDossierWithMarketIntelligence:
    """Separate LPSME partner dossier and read-only MIE market context."""

    dossier: PartnerIntelligenceDossier
    market_intelligence: MarketIntelligenceContext


class IntelligenceOrchestrator:
    """Orchestrate LPSME with optional, isolated MIE market intelligence."""

    def __init__(
        self,
        graph_engine: LocalPartnerGraphEngine | None = None,
        mie_engine: MarketIntelligenceEngine | None = None,
    ) -> None:
        self.scorer = LPSMEIndependentScorer()
        self.regulatory_engine = RegulatoryEligibilityEngine()
        self.verification_gate = EvidenceVerificationGate()

        self.graph_engine = (
            graph_engine
            if graph_engine is not None
            else LocalPartnerGraphEngine()
        )

        self.dossier_builder = LPSMEDossierBuilder()
        self.mie_engine = mie_engine

    def process_partner_dossier(
        self,
        org: OrganizationRecord,
        sector: str,
        strategic_fit: float,
        operational_cap: float,
        regulatory_score: float,
        required_nae: list[str] | None = None,
    ) -> PartnerIntelligenceDossier:
        """Run the original LPSME workflow without changing its behavior."""

        verification = self.verification_gate.evaluate_organization(org)

        verified_org = OrganizationRecord.model_validate(
            {
                **org.model_dump(),
                "verification_status": verification.approved_status,
            }
        )

        reg_assessment = self.regulatory_engine.evaluate_partner(
            verified_org,
            sector,
            required_nae,
        )

        scorecard = self.scorer.compute_score(
            verified_org,
            strategic_fit,
            operational_cap,
            regulatory_score,
        )

        net_intel = LPSMENetworkIntelligence(self.graph_engine)
        metrics = net_intel.analyze_entity(verified_org.org_id)

        return self.dossier_builder.build_dossier(
            verified_org,
            scorecard,
            reg_assessment,
            metrics,
        )

    def process_partner_dossier_with_market_intelligence(
        self,
        org: OrganizationRecord,
        sector: str,
        strategic_fit: float,
        operational_cap: float,
        regulatory_score: float,
        evidence_bundle: EvidenceBundle,
        required_nae: list[str] | None = None,
    ) -> PartnerDossierWithMarketIntelligence:
        """
        Produce an LPSME dossier with a separate, read-only MIE context.

        MIE observations are not legal identity evidence, relationship
        verification evidence, regulatory approval, or scoring inputs.
        """

        if self.mie_engine is None:
            raise RuntimeError(
                "MIE integration requires an injected MarketIntelligenceEngine."
            )

        adapter = MIELPSMEAdapter(
            provenance_tracker=self.mie_engine.provenance_tracker,
        )

        # Validate the complete MIE evidence bundle before dossier processing.
        market_context = adapter.integrate(evidence_bundle)

        # Keep the original LPSME workflow and its scoring authority unchanged.
        dossier = self.process_partner_dossier(
            org=org,
            sector=sector,
            strategic_fit=strategic_fit,
            operational_cap=operational_cap,
            regulatory_score=regulatory_score,
            required_nae=required_nae,
        )

        return PartnerDossierWithMarketIntelligence(
            dossier=dossier,
            market_intelligence=market_context,
        )

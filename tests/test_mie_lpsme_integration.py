import pytest

from src.data.mie.evidence_integration import (
    create_mie_provenance_tracker,
)
from src.data.mie.models import EvidenceBundle, Observation
from src.lpsme.mie_integration import (
    MIEIntegrationError,
    MIELPSMEAdapter,
)


@pytest.fixture
def tracker(tmp_path):
    return create_mie_provenance_tracker(
        storage_path=tmp_path / "provenance.jsonl"
    )


def make_observation(tracker):
    observation_id = "obs-test-world-bank-001"
    source_id = "WORLD_BANK_WDI"
    source_url = "https://api.worldbank.org/test"

    provenance = tracker.register_provenance(
        source_id=source_id,
        record_key=observation_id,
        source_url=source_url,
        validation_status="UNVERIFIED",
    )

    return Observation(
        source_id=source_id,
        indicator_id="TEST_INDICATOR",
        value=12.5,
        unit="PERCENT",
        geography="DZA",
        period="2025",
        source_mode="API",
        source_url=source_url,
        retrieved_at="2026-11-24T00:00:00+00:00",
        classification="FACT",
        validation_status="UNVERIFIED",
        confidence_level=None,
        attributes={},
        observation_id=observation_id,
        provenance_id=provenance.provenance_id,
    )


def make_bundle(observation):
    return EvidenceBundle.create(
        parameters={"country": "DZA"},
        observations=[observation],
        retrievals=[],
    )


def test_valid_mie_bundle_integrates_without_promoting_verification(
    tracker,
):
    observation = make_observation(tracker)
    bundle = make_bundle(observation)

    context = MIELPSMEAdapter(tracker).integrate(bundle)

    assert len(context.observations) == 1

    result = context.observations[0]

    assert result.observation_id == observation.observation_id
    assert result.provenance_id == observation.provenance_id
    assert result.validation_status == "UNVERIFIED"
    assert result.source_id == "WORLD_BANK_WDI"


def test_missing_provenance_is_rejected(tracker):
    observation = make_observation(tracker)

    tracker._provenance_store.clear()

    with pytest.raises(MIEIntegrationError, match="not found"):
        MIELPSMEAdapter(tracker).integrate(make_bundle(observation))


def test_missing_observation_provenance_id_is_rejected(tracker):
    observation = make_observation(tracker)

    invalid = Observation(
        source_id=observation.source_id,
        indicator_id=observation.indicator_id,
        value=observation.value,
        unit=observation.unit,
        geography=observation.geography,
        period=observation.period,
        source_mode=observation.source_mode,
        source_url=observation.source_url,
        retrieved_at=observation.retrieved_at,
        classification=observation.classification,
        validation_status=observation.validation_status,
        observation_id=observation.observation_id,
        provenance_id=None,
    )

    with pytest.raises(MIEIntegrationError, match="missing provenance_id"):
        MIELPSMEAdapter(tracker).integrate(make_bundle(invalid))


def test_provenance_source_mismatch_is_rejected(tracker):
    observation = make_observation(tracker)

    record = tracker.get_provenance(observation.provenance_id)

    tracker._provenance_store[observation.provenance_id] = (
        type(record)(
            provenance_id=record.provenance_id,
            source_id="COMTRADE_API",
            record_key=record.record_key,
            retrieved_at=record.retrieved_at,
            source_url=record.source_url,
            validation_status=record.validation_status,
            confidence_level=record.confidence_level,
            lineage_metadata=record.lineage_metadata,
        )
    )

    with pytest.raises(MIEIntegrationError, match="source mismatch"):
        MIELPSMEAdapter(tracker).integrate(make_bundle(observation))


def test_provenance_record_key_mismatch_is_rejected(tracker):
    observation = make_observation(tracker)

    record = tracker.get_provenance(observation.provenance_id)

    tracker._provenance_store[observation.provenance_id] = (
        type(record)(
            provenance_id=record.provenance_id,
            source_id=record.source_id,
            record_key="different-observation",
            retrieved_at=record.retrieved_at,
            source_url=record.source_url,
            validation_status=record.validation_status,
            confidence_level=record.confidence_level,
            lineage_metadata=record.lineage_metadata,
        )
    )

    with pytest.raises(MIEIntegrationError, match="record_key mismatch"):
        MIELPSMEAdapter(tracker).integrate(make_bundle(observation))


def test_empty_bundle_is_supported(tracker):
    bundle = EvidenceBundle.create(
        parameters={},
        observations=[],
        retrievals=[],
    )

    context = MIELPSMEAdapter(tracker).integrate(bundle)

    assert context.observations == ()
    assert context.retrievals == ()
    assert context.integration_status == "READ_ONLY_MARKET_CONTEXT"


def test_duplicate_observation_identity_is_rejected(tracker):
    observation = make_observation(tracker)

    duplicate_bundle = EvidenceBundle.create(
        parameters={},
        observations=[observation, observation],
        retrievals=[],
    )

    with pytest.raises(MIEIntegrationError, match="Duplicate observation_id"):
        MIELPSMEAdapter(tracker).integrate(duplicate_bundle)
def test_orchestrator_keeps_mie_context_separate_from_partner_dossier(
    tracker,
):
    from datetime import UTC, datetime
    from types import SimpleNamespace

    from src.lpsme.models import (
    EvidenceCitation,
    OrganizationRecord,
    StakeholderCategory,
)
    from src.services.orchestration import IntelligenceOrchestrator

    observation = make_observation(tracker)
    bundle = make_bundle(observation)

    citation = EvidenceCitation(
        citation_id="C-TEST-001",
        source_code="USER_SUBMISSION",
        source_reference="TEST-SUBMISSION-001",
        retrieved_at=datetime.now(UTC),
        extraction_method="USER_SUBMISSION",
        extracted_excerpt=(
            "Test organization submission. "
            "Independent official verification is pending."
        ),
        confidence=0.0,
    )

    org = OrganizationRecord(
    org_id="ORG-TEST-001",
    legal_name="Test Organization",
    stakeholder_category=StakeholderCategory.COMMERCIAL_STAKEHOLDER,
    citations=[citation],
)

    orchestrator = IntelligenceOrchestrator(
        mie_engine=SimpleNamespace(provenance_tracker=tracker),
    )

    original_dossier = orchestrator.process_partner_dossier(
        org=org,
        sector="AUTOMOTIVE",
        strategic_fit=70.0,
        operational_cap=65.0,
        regulatory_score=60.0,
    )

    integrated_result = (
        orchestrator.process_partner_dossier_with_market_intelligence(
            org=org,
            sector="AUTOMOTIVE",
            strategic_fit=70.0,
            operational_cap=65.0,
            regulatory_score=60.0,
            evidence_bundle=bundle,
        )
    )

    assert (
        integrated_result.dossier.model_dump(mode="json")
        == original_dossier.model_dump(mode="json")
    )

    assert len(integrated_result.market_intelligence.observations) == 1
    assert (
        integrated_result.market_intelligence.integration_status
        == "READ_ONLY_MARKET_CONTEXT"
    )

    mie_observation = integrated_result.market_intelligence.observations[0]

    assert mie_observation.validation_status == "UNVERIFIED"
    assert len(integrated_result.dossier.organization.citations) == 1
    assert (
        integrated_result.dossier.organization.citations[0].source_code
        == "USER_SUBMISSION"
    )


def test_orchestrator_requires_mie_engine_for_market_integration(
    tracker,
):
    from src.services.orchestration import IntelligenceOrchestrator

    observation = make_observation(tracker)
    bundle = make_bundle(observation)

    orchestrator = IntelligenceOrchestrator()

    with pytest.raises(
        RuntimeError,
        match="injected MarketIntelligenceEngine",
    ):
        orchestrator.process_partner_dossier_with_market_intelligence(
            org=None,
            sector="AUTOMOTIVE",
            strategic_fit=70.0,
            operational_cap=65.0,
            regulatory_score=60.0,
            evidence_bundle=bundle,
        )

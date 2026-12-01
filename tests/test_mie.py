import json
from datetime import UTC, datetime, timedelta

import pandas as pd
import pytest

from src.data.mie.engine import MarketIntelligenceEngine
from src.data.mie.evidence_integration import create_observation_identity
from src.data.mie.metadata import SOURCES, WORLD_BANK_SOURCES
from src.data.mie.models import EvidenceBundle, Observation, Retrieval
from src.data.mie.persistence import freshness, load_bundle, retention_due, save_bundle
from src.data.mie.presentation import render_evidence


class FakeWorldBank:
    def fetch(self, indicator, start_year, end_year):
        if indicator == "NV.IND.MANF.ZS":
            raise RuntimeError("provider unreachable")
        if indicator == "TM.TAX.MRCH.WM.AR.ZS":
            pytest.fail("pending tariff must not be queried")
        return [{"date": str(start_year), "value": 12.5},
                {"date": str(end_year), "value": None}]


class FakeComtrade:
    def __init__(self):
        self.calls = []
        self._fetch = lambda **params: None

    def fetch_flows(self, reporter, flow, years, codes, partner_code=None):
        self.calls.append((reporter, flow, tuple(years), tuple(codes), partner_code))
        if flow == "X" and reporter == "156":
            raise RuntimeError("one mirror reporter unavailable")
        if flow == "X":
            return pd.DataFrame(columns=["refYear", "cmdCode", "primaryValue"])
        return pd.DataFrame([{"refYear": 2022, "cmdCode": "8703",
                              "primaryValue": 100, "reporterCode": "12"}])


def test_metadata_contract_has_stable_ids_and_pending_tariff():
    assert set(WORLD_BANK_SOURCES) == {
        "NY.GDP.MKTP.CD", "NV.IND.MANF.ZS", "TM.TAX.MRCH.WM.AR.ZS"
    }
    assert all(item.version and item.provider and item.definition and item.unit
               and item.geography and item.temporal_granularity
               and item.query_defaults and item.limitations and item.retrieval_semantics
               for item in SOURCES.values())
    assert WORLD_BANK_SOURCES["TM.TAX.MRCH.WM.AR.ZS"].status == "PENDING_VALIDATION"
    assert SOURCES["comtrade.algeria_direct_imports"].query_defaults["flow"] == "M"
    assert SOURCES["comtrade.selected_reporter_mirror_exports"].query_defaults["flow"] == "X"


def test_engine_keeps_direct_and_mirror_separate_and_reports_coverage():
    comtrade = FakeComtrade()
    bundle = MarketIntelligenceEngine(comtrade, FakeWorldBank()).collect(2022, 2023)
    direct = [item for item in bundle.retrievals
              if item.source_id == "comtrade.algeria_direct_imports"]
    mirrors = [item for item in bundle.retrievals
               if item.source_id == "comtrade.selected_reporter_mirror_exports"]
    assert len(direct) == 1 and direct[0].status == "PARTIAL"
    assert len(mirrors) == 5
    assert any(item.status == "FAILED" for item in mirrors)
    assert all(call[3] == ("8703", "8704") for call in comtrade.calls)
    assert all(not (call[0] == "12" and call[1] == "X") for call in comtrade.calls)
    assert not any(item.indicator_id == "TM.TAX.MRCH.WM.AR.ZS" for item in bundle.observations)
    assert all(item.validation_status == "UNVERIFIED" and item.confidence_level is None
               for item in bundle.observations)
    assert any(item.status == "PENDING_VALIDATION" for item in bundle.retrievals)
    assert any(item.status == "FAILED" for item in bundle.retrievals)
    assert any(item.status == "UNCONFIRMED_EMPTY" for item in bundle.retrievals)
    assert all(item.status != "NO_DATA" for item in mirrors)
    assert any("without HTTP status and total count" in warning
               for retrieval in mirrors for warning in retrieval.warnings)
    assert any("does not expose pagination, total-count" in warning
               for retrieval in bundle.retrievals for warning in retrieval.warnings)
    direct_observation = next(item for item in bundle.observations
                              if item.source_id == "comtrade.algeria_direct_imports")
    assert "reporterCode=12" in direct_observation.source_url
    assert "cmdCode=8703%2C8704" in direct_observation.source_url
    assert not hasattr(bundle, "score")


def test_invalid_year_range_rejected():
    with pytest.raises(ValueError):
        MarketIntelligenceEngine(FakeComtrade(), FakeWorldBank()).collect(2024, 2022)


def test_comtrade_confirmed_empty_and_provider_failure_remain_distinct():
    class DiagnosticComtrade:
        mode = "PREVIEW"

        def __init__(self, failure=False):
            self.failure = failure
            self.last_diagnostics = {}

        def fetch_flows(self, *args, **kwargs):
            if self.failure:
                self.last_diagnostics = {"response": "ERROR", "http_status": 503,
                                         "provider_message": "temporarily unavailable"}
                raise RuntimeError("provider failure")
            self.last_diagnostics = {"response": "HTTP_RESPONSE", "http_status": 200,
                                     "total_count": 0,
                                     "parameters": {"reporterCode": "12",
                                                    "partnerCode": "0", "flowCode": "M",
                                                    "period": "2023", "cmdCode": "8703,8704"}}
            return pd.DataFrame()

    confirmed = MarketIntelligenceEngine(
        DiagnosticComtrade(), FakeWorldBank()).collect(2023, 2023)
    direct = next(item for item in confirmed.retrievals
                  if item.source_id == "comtrade.algeria_direct_imports")
    assert direct.status == "NO_DATA"
    assert direct.record_count == 0
    assert direct.diagnostics["total_count"] == 0
    assert direct.missing_periods == ("2023",)

    failed_bundle = MarketIntelligenceEngine(
        DiagnosticComtrade(failure=True), FakeWorldBank()).collect(2023, 2023)
    failed = next(item for item in failed_bundle.retrievals
                  if item.source_id == "comtrade.algeria_direct_imports")
    assert failed.status == "FAILED"
    assert failed.diagnostics["http_status"] == 503
    assert failed.missing_periods == ("2023",)


def make_bundle():
    observation = Observation(
        "world_bank.gdp_current_usd", "NY.GDP.MKTP.CD", None, "current US$",
        "Algeria (DZA)", "2023", "WORLD_BANK_API",
        "https://example.test/data?token=secret&date=2023", datetime.now(UTC).isoformat(),
    )
    retrieval = Retrieval("wb-1", observation.source_id, "NO_DATA", ("2023",), (),
                          ("2023",), "WORLD_BANK_API", 0)
    return EvidenceBundle.create(parameters={"api_key": "secret"}, observations=[observation],
                                 retrievals=[retrieval])


def test_bundle_round_trip_redacts_secrets_and_is_fresh(tmp_path):
    path = save_bundle(make_bundle(), tmp_path)
    content = path.read_text(encoding="utf-8")
    assert "secret" not in content
    assert "token" not in content
    loaded = load_bundle(path)
    assert loaded["schema_version"] == "1.0"
    assert loaded["observations"][0]["value"] is None
    assert loaded["parameters"]["api_key"] == "[REDACTED]"
    assert "date=2023" in loaded["observations"][0]["source_url"]
    assert freshness(path, datetime.now(UTC) + timedelta(days=91))["refresh_due"]


def test_retention_rules_are_explicit_and_non_deleting():
    retrieved = datetime(2024, 2, 29, tzinfo=UTC)
    assert not retention_due(retrieved, "normalized_data", datetime(2026, 2, 27, tzinfo=UTC))
    assert retention_due(retrieved, "normalized_data", datetime(2026, 2, 28, tzinfo=UTC))
    assert retention_due(retrieved, "evidence_bundle", datetime(2029, 2, 28, tzinfo=UTC))
    with pytest.raises(ValueError, match="Unknown artifact"):
        retention_due(retrieved, "unknown", retrieved)


def test_bundle_uses_safe_filename_and_rejects_unknown_version(tmp_path):
    bundle = make_bundle()
    path = save_bundle(bundle, tmp_path)
    assert path.parent == tmp_path
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["schema_version"] = "99"
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="schema version"):
        load_bundle(path)


def test_presentation_includes_provenance_and_missing_coverage_only():
    bundle = make_bundle()
    text = render_evidence(bundle)
    assert "NO_DATA" in text
    assert "missing none" not in text
    assert "FACT" in text
    assert "score" not in text.lower()
def test_observation_identity_is_deterministic_and_source_specific():
    first = create_observation_identity(
        source_id="world_bank.gdp_current_usd",
        indicator_id="NY.GDP.MKTP.CD",
        unit="current US$",
        geography="Algeria (DZA)",
        period="2023",
        attributes={"region": "Africa", "sector": "economy"},
    )

    second = create_observation_identity(
        source_id="world_bank.gdp_current_usd",
        indicator_id="NY.GDP.MKTP.CD",
        unit="current US$",
        geography="Algeria (DZA)",
        period="2023",
        attributes={"sector": "economy", "region": "Africa"},
    )

    mirror = create_observation_identity(
        source_id="comtrade.selected_reporter_mirror_exports",
        indicator_id="8703",
        unit="USD",
        geography="Algeria (DZA)",
        period="2023",
    )

    assert first == second
    assert first.startswith("obs-")
    assert first != mirror


def test_engine_attaches_unique_retrieval_provenance_without_upgrading_verification():
    engine = MarketIntelligenceEngine(
        FakeComtrade(),
        FakeWorldBank(),
    )

    first_bundle = engine.collect(2022, 2023)
    second_bundle = engine.collect(2022, 2023)

    assert first_bundle.observations
    assert second_bundle.observations

    first_ids = set()
    second_ids = set()
    first_provenance_ids = set()
    second_provenance_ids = set()

    for observation in first_bundle.observations:
        assert observation.observation_id
        assert observation.provenance_id

        first_ids.add(observation.observation_id)
        first_provenance_ids.add(observation.provenance_id)

        record = engine.provenance_tracker.get_provenance(
            observation.provenance_id
        )

        assert record is not None
        assert record.source_id == observation.source_id
        assert record.record_key == observation.observation_id
        assert record.source_url == observation.source_url
        assert record.validation_status == "UNVERIFIED"

    for observation in second_bundle.observations:
        assert observation.observation_id
        assert observation.provenance_id

        second_ids.add(observation.observation_id)
        second_provenance_ids.add(observation.provenance_id)

        record = engine.provenance_tracker.get_provenance(
            observation.provenance_id
        )

        assert record is not None
        assert record.validation_status == "UNVERIFIED"

    assert first_ids == second_ids
    assert first_provenance_ids.isdisjoint(second_provenance_ids)

    assert all(
        observation.validation_status == "UNVERIFIED"
        for observation in first_bundle.observations
    )


def test_provenance_persistence_survives_tracker_restart(tmp_path):
    from src.data.mie.evidence_integration import build_mie_source_registry
    from src.evidence.provenance import ProvenanceTracker

    ledger = tmp_path / "provenance.jsonl"
    registry = build_mie_source_registry()

    first_tracker = ProvenanceTracker(
        registry=registry,
        storage_path=ledger,
    )

    original = first_tracker.register_provenance(
        source_id="world_bank.gdp_current_usd",
        record_key="obs-test-001",
        source_url="https://api.worldbank.org/test",
        validation_status="UNVERIFIED",
        confidence_level=None,
        lineage_metadata={"indicator_id": "NY.GDP.MKTP.CD"},
    )

    assert ledger.exists()

    second_tracker = ProvenanceTracker(
        registry=registry,
        storage_path=ledger,
    )

    restored = second_tracker.get_provenance(original.provenance_id)

    assert restored is not None
    assert restored == original
    assert restored.validation_status == "UNVERIFIED"


def test_provenance_persistence_preserves_multiple_retrievals(tmp_path):
    from src.data.mie.evidence_integration import build_mie_source_registry
    from src.evidence.provenance import ProvenanceTracker

    ledger = tmp_path / "provenance.jsonl"
    registry = build_mie_source_registry()

    tracker = ProvenanceTracker(registry=registry, storage_path=ledger)

    first = tracker.register_provenance(
        source_id="world_bank.gdp_current_usd",
        record_key="obs-test-002",
        source_url="https://api.worldbank.org/test",
    )

    second = tracker.register_provenance(
        source_id="world_bank.gdp_current_usd",
        record_key="obs-test-002",
        source_url="https://api.worldbank.org/test",
    )

    restored_tracker = ProvenanceTracker(
        registry=registry,
        storage_path=ledger,
    )

    records = restored_tracker.list_provenance()

    assert first.provenance_id != second.provenance_id
    assert len(records) == 2
    assert records[0].record_key == records[1].record_key
    assert records[0].provenance_id != records[1].provenance_id
def test_mie_provenance_survives_engine_restart(tmp_path):
    ledger = tmp_path / "mie_provenance.jsonl"

    first_engine = MarketIntelligenceEngine(
        FakeComtrade(),
        FakeWorldBank(),
        provenance_storage_path=str(ledger),
    )

    first_bundle = first_engine.collect(2022, 2023)

    assert ledger.exists()
    assert first_bundle.observations

    first_observations = {
        observation.provenance_id: observation
        for observation in first_bundle.observations
    }

    second_engine = MarketIntelligenceEngine(
        FakeComtrade(),
        FakeWorldBank(),
        provenance_storage_path=str(ledger),
    )

    for provenance_id, observation in first_observations.items():
        restored = second_engine.provenance_tracker.get_provenance(
            provenance_id
        )

        assert restored is not None
        assert restored.record_key == observation.observation_id
        assert restored.source_id == observation.source_id
        assert restored.validation_status == "UNVERIFIED"

    assert len(second_engine.provenance_tracker.list_provenance()) >= len(
        first_observations
    )


def test_provenance_corrupted_ledger_reports_line_number(tmp_path):
    from src.data.mie.evidence_integration import build_mie_source_registry
    from src.evidence.provenance import ProvenanceTracker

    ledger = tmp_path / "corrupted_provenance.jsonl"

    ledger.write_text(
        '{"invalid": "record"}\n'
        '{"broken_json": \n',
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="line 1"):
        ProvenanceTracker(
            registry=build_mie_source_registry(),
            storage_path=ledger,
        )


def test_provenance_write_failure_does_not_mutate_memory(
    tmp_path,
    monkeypatch,
):
    from src.data.mie.evidence_integration import build_mie_source_registry
    from src.evidence.provenance import ProvenanceTracker

    tracker = ProvenanceTracker(
        registry=build_mie_source_registry(),
        storage_path=tmp_path / "provenance.jsonl",
    )

    def fail_persistence(record):
        raise OSError("Simulated storage failure")

    monkeypatch.setattr(tracker, "_persist_record", fail_persistence)

    with pytest.raises(OSError, match="Simulated storage failure"):
        tracker.register_provenance(
            source_id="world_bank.gdp_current_usd",
            record_key="obs-failure-test",
            source_url="https://api.worldbank.org/test",
        )

    assert tracker.list_provenance() == ()


def test_mie_bundle_preserves_observation_provenance_links(tmp_path):
    ledger = tmp_path / "mie_provenance.jsonl"

    engine = MarketIntelligenceEngine(
        FakeComtrade(),
        FakeWorldBank(),
        provenance_storage_path=str(ledger),
    )

    bundle = engine.collect(2022, 2023)

    bundle_path = save_bundle(bundle, tmp_path / "bundles")
    restored = load_bundle(bundle_path)

    assert restored["schema_version"] == "1.0"
    assert restored["observations"]

    for observation in restored["observations"]:
        assert observation["observation_id"]
        assert observation["provenance_id"]

        provenance = engine.provenance_tracker.get_provenance(
            observation["provenance_id"]
        )

        assert provenance is not None
        assert provenance.record_key == observation["observation_id"]
        assert provenance.source_id == observation["source_id"]

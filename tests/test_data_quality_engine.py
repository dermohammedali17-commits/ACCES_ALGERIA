"""Tests for the P06 Data Quality Engine."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from src.data.mie.models import Observation
from src.data.quality_engine import (
    DataQualityRecord,
    DataQualityReport,
    QualityStatus,
    evaluate_data_quality,
)


def test_quality_engine_perfect_records() -> None:
    now = datetime.now(UTC)
    records = [
        {
            "source_id": "SRC_01",
            "indicator_id": "IND_01",
            "value": 100.5,
            "unit": "USD",
            "geography": "DZ",
            "period": "2023",
            "source_mode": "DIRECT",
            "source_url": "https://api.example.com/data",
            "retrieved_at": now.isoformat(),
        }
    ]
    report = evaluate_data_quality(records, reference_time=now)
    assert report.status == QualityStatus.PASS
    assert report.total_records == 1
    assert report.valid_records_count == 1
    assert report.quarantined_records_count == 0
    assert report.missing_values_count == 0
    assert report.completeness_ratio == 1.0


def test_quality_engine_missing_values_preserved() -> None:
    now = datetime.now(UTC)
    records = [
        {
            "source_id": "SRC_01",
            "indicator_id": "IND_01",
            "value": None,
            "unit": "USD",
            "geography": "DZ",
            "period": "2023",
            "source_mode": "DIRECT",
            "source_url": "https://api.example.com/data",
            "retrieved_at": now.isoformat(),
        }
    ]
    report = evaluate_data_quality(records, reference_time=now, allow_missing_values=True)
    assert report.status == QualityStatus.PASS_WITH_WARNINGS
    assert report.missing_values_count == 1
    assert report.valid_records_count == 1


def test_quality_engine_conflicting_duplicates() -> None:
    now = datetime.now(UTC)
    records = [
        {
            "source_id": "SRC_01",
            "indicator_id": "IND_01",
            "value": 100.0,
            "unit": "USD",
            "geography": "DZ",
            "period": "2023",
            "source_mode": "DIRECT",
            "source_url": "https://api.example.com/data",
            "retrieved_at": now.isoformat(),
        },
        {
            "source_id": "SRC_01",
            "indicator_id": "IND_01",
            "value": 200.0,
            "unit": "USD",
            "geography": "DZ",
            "period": "2023",
            "source_mode": "DIRECT",
            "source_url": "https://api.example.com/data",
            "retrieved_at": now.isoformat(),
        },
    ]
    report = evaluate_data_quality(records, reference_time=now)
    assert report.status == QualityStatus.QUARANTINE
    assert report.conflicting_duplicates_count == 1
    assert report.quarantined_records_count == 1


def test_quality_engine_stale_data() -> None:
    now = datetime.now(UTC)
    old_time = now - timedelta(days=400)
    records = [
        {
            "source_id": "SRC_01",
            "indicator_id": "IND_01",
            "value": 50.0,
            "unit": "USD",
            "geography": "DZ",
            "period": "2020",
            "source_mode": "DIRECT",
            "source_url": "https://api.example.com/data",
            "retrieved_at": old_time.isoformat(),
        }
    ]
    report = evaluate_data_quality(records, max_age_days=365, reference_time=now)
    assert report.status == QualityStatus.PASS_WITH_WARNINGS
    assert report.stale_records_count == 1
    assert any(issue.code == "P06_STALE_DATA" for issue in report.issues)
def test_quality_engine_preserves_mie_observation_identity() -> None:
    now = datetime.now(UTC)

    observation = Observation(
        source_id="world_bank.gdp_current_usd",
        indicator_id="NY.GDP.MKTP.CD",
        value=100.5,
        unit="USD",
        geography="DZA",
        period="2025",
        source_mode="WORLD_BANK_API",
        source_url="https://api.worldbank.org/test",
        retrieved_at=now,
        classification="FACT",
        validation_status="UNVERIFIED",
        confidence_level="MEDIUM",
        attributes={},
        observation_id="obs-test-001",
        provenance_id="prov-test-001",
    )

    report = evaluate_data_quality(
        [observation],
        reference_time=now,
    )

    assert report.status == QualityStatus.PASS
    assert report.valid_records_count == 1

    validated = report.valid_records[0]

    assert validated.observation_id == "obs-test-001"
    assert validated.provenance_id == "prov-test-001"

    # P06 must not mutate the original MIE observation.
    assert observation.observation_id == "obs-test-001"
    assert observation.provenance_id == "prov-test-001"


def test_quality_engine_quarantines_high_confidence_comtrade_mirror() -> None:
    now = datetime.now(UTC)

    record = {
        "source_id": "comtrade.selected_reporter_mirror_exports",
        "indicator_id": "8703",
        "value": 100000,
        "unit": "USD",
        "geography": "DZA",
        "period": "2025",
        "source_mode": "COMTRADE_X_PREVIEW",
        "source_url": "https://comtradeapi.un.org/test",
        "retrieved_at": now.isoformat(),
        "classification": "FACT",
        "validation_status": "UNVERIFIED",
        "confidence_level": "HIGH",
    }

    report = evaluate_data_quality(
        [record],
        reference_time=now,
    )

    assert report.status == QualityStatus.QUARANTINE
    assert report.valid_records_count == 0
    assert report.quarantined_records_count == 1

    assert any(
        issue.code == "P06_MIRROR_HIGH_CONFIDENCE_VIOLATION"
        and issue.severity.value == "ERROR"
        for issue in report.issues
    )

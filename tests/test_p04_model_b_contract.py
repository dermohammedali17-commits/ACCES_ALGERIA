from __future__ import annotations

from datetime import UTC, datetime

import pytest

from src.scoring.opportunity_scorer_b import (
    CONFIDENCE_HIGH_AT,
    DEFAULT_WEIGHTS,
    DIMENSIONS,
    SCORING_MODEL_VERSION,
    Confidence,
    DimensionInput,
    OpportunityInput,
    score_opportunity,
)
from src.scoring.p04_engine import (
    DecisionPackage,
    EvaluationState,
    GateAssessment,
    GateDecision,
    GateId,
    P04Opportunity,
    evaluate_opportunity,
)


def make_gates(
    decision: GateDecision = GateDecision.PASS,
) -> list[GateAssessment]:
    return [
        GateAssessment(
            gate_id=gate_id,
            decision=decision,
            assessed_by="integration_test",
            assessed_at=datetime.now(UTC),
            rationale=f"Verified test decision: {gate_id.value}",
            evidence_refs=[f"EVIDENCE-{gate_id.value}"],
            conditions=(
                ["Resolve documented condition"]
                if decision == GateDecision.CONDITIONAL
                else []
            ),
        )
        for gate_id in GateId
    ]


def make_opportunity(
    dimensions: dict[str, DimensionInput],
    decision: GateDecision = GateDecision.PASS,
) -> P04Opportunity:
    return P04Opportunity(
        opportunity_id="A75-MODEL-B-CONTRACT-001",
        name="Model B Contract Test",
        assessed_by="integration_test",
        assessed_at=datetime.now(UTC),
        gates=make_gates(decision),
        dimensions=dimensions,
    )


def complete_dimensions() -> dict[str, DimensionInput]:
    scores = {
        "market_attractiveness": 9.0,
        "brand_market_fit": 8.0,
        "demand_potential": 7.0,
        "competitive_gap": 6.0,
        "regulatory_feasibility": 5.0,
        "entry_complexity": 4.0,
        "partner_availability": 3.0,
        "economic_potential": 2.0,
        "strategic_timing": 1.0,
    }

    return {
        dimension: DimensionInput(
            score=score,
            reliability=Confidence.HIGH,
            reason=f"Evidence-based assessment for {dimension}",
            sources=[f"SOURCE-{dimension}"],
        )
        for dimension, score in scores.items()
    }


def test_decision_package_preserves_model_b_identity_and_version() -> None:
    result = evaluate_opportunity(
        make_opportunity(complete_dimensions())
    )

    assert isinstance(result, DecisionPackage)
    assert result.scoring_model == "MODEL_B"
    assert result.scoring_version == SCORING_MODEL_VERSION
    assert result.state == EvaluationState.ELIGIBLE


def test_decision_package_preserves_exact_model_b_weights() -> None:
    result = evaluate_opportunity(
        make_opportunity(complete_dimensions())
    )

    assert result.fixed_weights == dict(DEFAULT_WEIGHTS)
    assert set(result.fixed_weights) == set(DIMENSIONS)
    assert sum(result.fixed_weights.values()) == pytest.approx(1.0)


def test_p04_score_result_matches_canonical_model_b_output() -> None:
    dimensions = complete_dimensions()
    opportunity = make_opportunity(dimensions)

    expected = score_opportunity(
        OpportunityInput(
            name=opportunity.name,
            dimensions=dimensions,
        )
    )

    result = evaluate_opportunity(opportunity)

    assert result.score_result is not None
    assert result.score_result == expected


def test_dimension_explanations_preserve_scores_weights_and_evidence() -> None:
    dimensions = complete_dimensions()

    result = evaluate_opportunity(
        make_opportunity(dimensions)
    )

    assert set(result.dimension_explanations) == set(DIMENSIONS)

    for dimension in DIMENSIONS:
        source = dimensions[dimension]
        explanation = result.dimension_explanations[dimension]

        assert explanation["score_0_to_10"] == source.score
        assert explanation["weight"] == DEFAULT_WEIGHTS[dimension]
        assert explanation["weighted_points_0_to_100"] == (
            result.score_result.breakdown[dimension]
        )
        assert explanation["reliability"] == source.reliability.value
        assert explanation["rationale"] == source.reason
        assert explanation["evidence_refs"] == source.sources
        assert explanation["missing_evidence"] is False


def test_missing_dimension_evidence_is_preserved_without_invention() -> None:
    dimensions = {
        "market_attractiveness": DimensionInput(
            score=8.0,
            reliability=Confidence.HIGH,
            reason="Supported by market evidence.",
            sources=["MARKET-SOURCE-001"],
        ),
        "brand_market_fit": DimensionInput(
            score=None,
            reliability=Confidence.LOW,
            reason="Evidence not yet available.",
            sources=[],
        ),
    }

    result = evaluate_opportunity(
        make_opportunity(dimensions)
    )

    assert result.score_result is not None

    assert result.score_result.breakdown["market_attractiveness"] == 16.0
    assert result.score_result.breakdown["brand_market_fit"] == 0.0

    assert "brand_market_fit" in result.score_result.missing
    assert result.score_result.coverage == pytest.approx(0.20)

    missing_explanation = result.dimension_explanations["brand_market_fit"]

    assert missing_explanation["score_0_to_10"] is None
    assert missing_explanation["evidence_refs"] == []
    assert missing_explanation["missing_evidence"] is True


def test_dimension_explanations_cover_all_nine_dimensions() -> None:
    result = evaluate_opportunity(
        make_opportunity({})
    )

    assert result.score_result is not None
    assert len(result.dimension_explanations) == 9
    assert set(result.dimension_explanations) == set(DIMENSIONS)
    assert len(result.score_result.missing) == 9
    assert result.score_result.coverage == 0.0
    assert result.score_result.confidence == Confidence.LOW


def test_conditional_eligibility_preserves_model_b_scoring() -> None:
    result = evaluate_opportunity(
        make_opportunity(
            complete_dimensions(),
            decision=GateDecision.CONDITIONAL,
        )
    )

    assert result.state == EvaluationState.CONDITIONALLY_ELIGIBLE
    assert result.score_result is not None

    assert len(result.conditions_to_resolve) == len(GateId)
    assert all(
        condition == "Resolve documented condition"
        for condition in result.conditions_to_resolve
    )

    assert result.next_action == "RESOLVE_CONDITIONS_THEN_REVIEW_SCORE"

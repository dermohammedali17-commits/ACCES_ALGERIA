from datetime import UTC, datetime

import pytest

from src.scoring.p04_engine import (
    EvaluationState,
    GateAssessment,
    GateDecision,
    GateId,
    P04Opportunity,
    evaluate_opportunity,
)

ASSESSED_AT = datetime(2026, 11, 24, 12, 0, tzinfo=UTC)


def make_gate(
    gate_id: GateId,
    decision: GateDecision,
) -> GateAssessment:
    return GateAssessment(
        gate_id=gate_id,
        decision=decision,
        assessed_by="integration_test",
        assessed_at=ASSESSED_AT,
        rationale=f"Integration test: {gate_id.value} = {decision.value}",
        evidence_refs=(
            [f"EVIDENCE-{gate_id.value.upper()}"]
            if decision in {
                GateDecision.PASS,
                GateDecision.FAIL,
                GateDecision.CONDITIONAL,
            }
            else []
        ),
        conditions=(
            ["Pending requirement"]
            if decision == GateDecision.CONDITIONAL
            else []
        ),
    )


def make_opportunity(
    legal: GateDecision,
    authorization: GateDecision,
    restricted: GateDecision,
) -> P04Opportunity:
    return P04Opportunity(
        opportunity_id="A74-INTEGRATION-001",
        name="Regulatory Integration Test",
        assessed_by="integration_test",
        assessed_at=ASSESSED_AT,
        gates=[
            make_gate(GateId.LEGAL_ADMISSIBILITY, legal),
            make_gate(GateId.MARKET_AUTHORIZATION_PATH, authorization),
            make_gate(GateId.RESTRICTED_PARTY_CLEARANCE, restricted),
        ],
        dimensions={},
    )


def test_legal_pass_does_not_bypass_unknown_gates() -> None:
    opportunity = make_opportunity(
        GateDecision.PASS,
        GateDecision.UNKNOWN,
        GateDecision.UNKNOWN,
    )

    result = evaluate_opportunity(opportunity)

    assert result.state == EvaluationState.REVIEW_REQUIRED
    assert result.score_result is None
    assert len(result.gate_assessments) == 3


def test_legal_pass_does_not_bypass_failed_gate() -> None:
    opportunity = make_opportunity(
        GateDecision.PASS,
        GateDecision.FAIL,
        GateDecision.PASS,
    )

    result = evaluate_opportunity(opportunity)

    assert result.state == EvaluationState.INELIGIBLE
    assert result.score_result is None
    assert result.quarantine_record is not None
    assert "GATE_FAILED:market_authorization_path" in (
        result.quarantine_record.reason_codes
    )


def test_all_three_pass_allows_model_b_scoring() -> None:
    opportunity = make_opportunity(
        GateDecision.PASS,
        GateDecision.PASS,
        GateDecision.PASS,
    )

    result = evaluate_opportunity(opportunity)

    assert result.state == EvaluationState.ELIGIBLE
    assert result.score_result is not None
    assert len(result.gate_assessments) == 3


def test_unknown_legal_gate_blocks_otherwise_passed_gates() -> None:
    opportunity = make_opportunity(
        GateDecision.UNKNOWN,
        GateDecision.PASS,
        GateDecision.PASS,
    )

    result = evaluate_opportunity(opportunity)

    assert result.state == EvaluationState.REVIEW_REQUIRED
    assert result.score_result is None


def test_conditional_gate_does_not_produce_full_eligibility() -> None:
    opportunity = make_opportunity(
        GateDecision.PASS,
        GateDecision.CONDITIONAL,
        GateDecision.PASS,
    )

    result = evaluate_opportunity(opportunity)

    assert result.state == EvaluationState.CONDITIONALLY_ELIGIBLE
    assert result.score_result is not None
    assert "Pending requirement" in result.conditions_to_resolve


@pytest.mark.parametrize(
    ("legal", "authorization", "restricted"),
    [
        (
            GateDecision.PASS,
            GateDecision.PASS,
            GateDecision.UNKNOWN,
        ),
        (
            GateDecision.PASS,
            GateDecision.UNKNOWN,
            GateDecision.PASS,
        ),
        (
            GateDecision.UNKNOWN,
            GateDecision.PASS,
            GateDecision.UNKNOWN,
        ),
    ],
)
def test_unknown_gate_never_produces_eligible_state(
    legal: GateDecision,
    authorization: GateDecision,
    restricted: GateDecision,
) -> None:
    opportunity = make_opportunity(legal, authorization, restricted)

    result = evaluate_opportunity(opportunity)

    assert result.state == EvaluationState.REVIEW_REQUIRED
    assert result.score_result is None

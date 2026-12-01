from __future__ import annotations

from src.lpsme.graph import LocalPartnerGraphEngine
from src.lpsme.models import EvidenceCitation, RelationshipClaim, VerificationStatus


def test_local_partner_graph_engine() -> None:
    cit = EvidenceCitation(citation_id="C1", source_code="CNRC_SIDJILCOM", source_reference="REF-1", extraction_method="DIRECT", extracted_excerpt="Edge", confidence=0.95)
    rel1 = RelationshipClaim(relationship_id="R1", source_entity_id="ORG-1", target_entity_id="ORG-2", relationship_type="DISTRIBUTOR", verification_status=VerificationStatus.VERIFIED, citations=[cit])
    rel2 = RelationshipClaim(relationship_id="R2", source_entity_id="ORG-1", target_entity_id="INST-AAPI", relationship_type="REGISTERED", verification_status=VerificationStatus.VERIFIED, citations=[cit])
    g = LocalPartnerGraphEngine()
    g.add_relationship(rel1)
    g.add_relationship(rel2)
    assert "ORG-2" in g.get_neighbors("ORG-1")
    assert "INST-AAPI" in g.get_neighbors("ORG-1")
    centrality = g.compute_degree_centrality()
    assert centrality["ORG-1"] == 1.0
import pytest


def _make_lifecycle_relationship(
    relationship_id: str,
    source: str,
    target: str,
) -> RelationshipClaim:
    citation = EvidenceCitation(
        citation_id=f"C-{relationship_id}",
        source_code="CNRC_SIDJILCOM",
        source_reference="REF-1",
        extraction_method="DIRECT",
        extracted_excerpt="Relationship evidence",
        confidence=0.95,
    )

    return RelationshipClaim(
        relationship_id=relationship_id,
        source_entity_id=source,
        target_entity_id=target,
        relationship_type="PARTNER",
        verification_status=VerificationStatus.VERIFIED,
        citations=[citation],
    )


def test_duplicate_relationship_is_idempotent():
    graph = LocalPartnerGraphEngine()
    rel = _make_lifecycle_relationship("R1", "A", "B")

    graph.add_relationship(rel)
    graph.add_relationship(rel)

    assert len(graph.relationships) == 1
    assert len(graph.adjacency_list["A"]) == 1
    assert len(graph.adjacency_list["B"]) == 1


def test_conflicting_duplicate_relationship_is_rejected():
    graph = LocalPartnerGraphEngine()

    graph.add_relationship(
        _make_lifecycle_relationship("R1", "A", "B")
    )

    with pytest.raises(ValueError):
        graph.add_relationship(
            _make_lifecycle_relationship("R1", "A", "C")
        )


def test_update_relationship_rebuilds_graph_indexes():
    graph = LocalPartnerGraphEngine()

    graph.add_relationship(
        _make_lifecycle_relationship("R1", "A", "B")
    )

    graph.update_relationship(
        _make_lifecycle_relationship("R1", "A", "C")
    )

    assert graph.get_neighbors("A") == ["C"]
    assert graph.get_neighbors("B") == []
    assert graph.get_neighbors("C") == ["A"]
    assert graph.nodes == {"A", "C"}


def test_update_unknown_relationship_raises_key_error():
    graph = LocalPartnerGraphEngine()

    with pytest.raises(KeyError):
        graph.update_relationship(
            _make_lifecycle_relationship("UNKNOWN", "A", "B")
        )


def test_remove_relationship_cleans_orphan_nodes():
    graph = LocalPartnerGraphEngine()

    graph.add_relationship(
        _make_lifecycle_relationship("R1", "A", "B")
    )

    assert graph.remove_relationship("R1") is True

    assert graph.relationships == {}
    assert graph.adjacency_list == {}
    assert graph.nodes == set()


def test_remove_unknown_relationship_returns_false():
    graph = LocalPartnerGraphEngine()

    assert graph.remove_relationship("UNKNOWN") is False


def test_self_relationship_is_not_duplicated_in_adjacency():
    graph = LocalPartnerGraphEngine()

    graph.add_relationship(
        _make_lifecycle_relationship("R1", "A", "A")
    )

    assert len(graph.adjacency_list["A"]) == 1
    assert graph.get_neighbors("A") == []


def test_workspace_graph_rejects_missing_workspace_context() -> None:
    graph = LocalPartnerGraphEngine(workspace_id="workspace-alpha")

    cit = EvidenceCitation(
        citation_id="C1",
        source_code="CNRC_SIDJILCOM",
        source_reference="REF-1",
        extraction_method="DIRECT",
        extracted_excerpt="Edge",
        confidence=0.95,
    )

    rel = RelationshipClaim(
        relationship_id="R1",
        source_entity_id="ORG-1",
        target_entity_id="ORG-2",
        relationship_type="PARTNER",
        verification_status=VerificationStatus.VERIFIED,
        citations=[cit],
    )

    with pytest.raises(PermissionError):
        graph.add_relationship(rel)


def test_workspace_graph_rejects_wrong_workspace() -> None:
    graph = LocalPartnerGraphEngine(workspace_id="workspace-alpha")

    cit = EvidenceCitation(
        citation_id="C1",
        source_code="CNRC_SIDJILCOM",
        source_reference="REF-1",
        extraction_method="DIRECT",
        extracted_excerpt="Edge",
        confidence=0.95,
    )

    rel = RelationshipClaim(
        relationship_id="R1",
        source_entity_id="ORG-1",
        target_entity_id="ORG-2",
        relationship_type="PARTNER",
        verification_status=VerificationStatus.VERIFIED,
        citations=[cit],
    )

    with pytest.raises(PermissionError):
        graph.add_relationship(rel, workspace_id="workspace-beta")


def test_workspace_graph_accepts_matching_workspace() -> None:
    graph = LocalPartnerGraphEngine(workspace_id="workspace-alpha")

    cit = EvidenceCitation(
        citation_id="C1",
        source_code="CNRC_SIDJILCOM",
        source_reference="REF-1",
        extraction_method="DIRECT",
        extracted_excerpt="Edge",
        confidence=0.95,
    )

    rel = RelationshipClaim(
        relationship_id="R1",
        source_entity_id="ORG-1",
        target_entity_id="ORG-2",
        relationship_type="PARTNER",
        verification_status=VerificationStatus.VERIFIED,
        citations=[cit],
    )

    graph.add_relationship(rel, workspace_id="workspace-alpha")

    assert graph.workspace_id == "workspace-alpha"
    assert graph.get_neighbors("ORG-1") == ["ORG-2"]


def test_workspace_graphs_have_independent_centrality() -> None:
    alpha = LocalPartnerGraphEngine(workspace_id="alpha")
    beta = LocalPartnerGraphEngine(workspace_id="beta")

    assert alpha.nodes.isdisjoint(beta.nodes)
    assert alpha.compute_degree_centrality() == {}
    assert beta.compute_degree_centrality() == {}

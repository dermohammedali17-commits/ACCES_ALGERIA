from __future__ import annotations

from dataclasses import dataclass

from src.lpsme.models import RelationshipClaim


@dataclass(frozen=True)
class GraphEdge:
    relationship_id: str
    source_entity_id: str
    target_entity_id: str
    relationship_type: str
    verification_status: str


class LocalPartnerGraphEngine:
    """Workspace-aware graph engine with controlled relationship lifecycle."""

    def __init__(self, workspace_id: str | None = None) -> None:
        if workspace_id is not None:
            if not isinstance(workspace_id, str) or not workspace_id.strip():
                raise ValueError("A valid workspace_id is required.")

        self.workspace_id = (
            workspace_id.strip() if workspace_id is not None else None
        )
        self.relationships: dict[str, GraphEdge] = {}
        self.adjacency_list: dict[str, list[GraphEdge]] = {}
        self.nodes: set[str] = set()

    @classmethod
    def from_storage(cls, storage: object) -> LocalPartnerGraphEngine:
        workspace_id = getattr(storage, "workspace_id", None)
        get_relationships = getattr(storage, "get_relationships", None)

        if not isinstance(workspace_id, str) or not workspace_id.strip():
            raise ValueError("Storage must expose a valid workspace_id.")

        if not callable(get_relationships):
            raise TypeError("Storage must expose get_relationships().")

        graph = cls(workspace_id=workspace_id)

        for relationship in get_relationships():
            graph.add_relationship(
                relationship,
                workspace_id=workspace_id,
            )

        return graph

    def _validate_workspace(self, workspace_id: str | None) -> None:
        if self.workspace_id is not None:
            if workspace_id != self.workspace_id:
                raise PermissionError(
                    "Relationship workspace does not match graph workspace."
                )
        elif workspace_id is not None:
            raise ValueError(
                "Cannot assign workspace context to an unscoped graph."
            )

    @staticmethod
    def _to_edge(rel: RelationshipClaim) -> GraphEdge:
        return GraphEdge(
            relationship_id=rel.relationship_id,
            source_entity_id=rel.source_entity_id,
            target_entity_id=rel.target_entity_id,
            relationship_type=rel.relationship_type,
            verification_status=rel.verification_status.value,
        )

    def _rebuild_indexes(self) -> None:
        self.adjacency_list = {}
        self.nodes = set()

        for edge in self.relationships.values():
            source = edge.source_entity_id
            target = edge.target_entity_id

            self.nodes.update({source, target})
            self.adjacency_list.setdefault(source, []).append(edge)

            if target != source:
                self.adjacency_list.setdefault(target, []).append(edge)

    def add_relationship(
        self,
        rel: RelationshipClaim,
        *,
        workspace_id: str | None = None,
    ) -> None:
        self._validate_workspace(workspace_id)
        edge = self._to_edge(rel)
        existing = self.relationships.get(edge.relationship_id)

        if existing is not None:
            if existing != edge:
                raise ValueError(
                    "Relationship ID already exists with different data. "
                    "Use update_relationship()."
                )
            return

        self.relationships[edge.relationship_id] = edge
        self._rebuild_indexes()

    def update_relationship(
        self,
        rel: RelationshipClaim,
        *,
        workspace_id: str | None = None,
    ) -> None:
        self._validate_workspace(workspace_id)
        edge = self._to_edge(rel)

        if edge.relationship_id not in self.relationships:
            raise KeyError(
                f"Relationship not found: {edge.relationship_id}"
            )

        self.relationships[edge.relationship_id] = edge
        self._rebuild_indexes()

    def remove_relationship(
        self,
        relationship_id: str,
        *,
        workspace_id: str | None = None,
    ) -> bool:
        self._validate_workspace(workspace_id)

        if relationship_id not in self.relationships:
            return False

        del self.relationships[relationship_id]
        self._rebuild_indexes()
        return True

    def get_neighbors(self, node_id: str) -> list[str]:
        neighbors = set()

        for edge in self.adjacency_list.get(node_id, []):
            if edge.source_entity_id == node_id:
                neighbor = edge.target_entity_id
            else:
                neighbor = edge.source_entity_id

            if neighbor != node_id:
                neighbors.add(neighbor)

        return sorted(neighbors)

    def compute_degree_centrality(self) -> dict[str, float]:
        total_nodes = len(self.nodes)

        if total_nodes <= 1:
            return {node: 1.0 for node in self.nodes}

        return {
            node: round(
                len(self.get_neighbors(node)) / (total_nodes - 1),
                4,
            )
            for node in self.nodes
        }

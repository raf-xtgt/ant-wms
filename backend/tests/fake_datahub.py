"""A stand-in for `DataHubClient` that records calls instead of making them.

The publisher's own code runs for real against this — the URNs it derives, the
schema fields it builds, the column-lineage mapping it assembles — so the tests
check the thing that would actually be emitted, without a live DataHub instance
or a network call in the suite.
"""

from __future__ import annotations

from typing import Any


class FakeEntityClient:
    def __init__(self, recorder: "FakeDataHubClient") -> None:
        self._recorder = recorder

    def upsert(self, entity: Any) -> None:
        self._recorder.upserted.append(entity)

    def update(self, patch: Any) -> None:
        self._recorder.updated.append(patch)


class FakeLineageClient:
    def __init__(self, recorder: "FakeDataHubClient") -> None:
        self._recorder = recorder

    def add_lineage(
        self,
        *,
        upstream: str,
        downstream: str,
        column_lineage: Any = False,
        transformation_text: str | None = None,
    ) -> None:
        self._recorder.lineage_calls.append(
            {
                "upstream": str(upstream),
                "downstream": str(downstream),
                "column_lineage": column_lineage,
            }
        )


class FakeGraph:
    def __init__(self, recorder: "FakeDataHubClient") -> None:
        self._recorder = recorder
        # Configurable canned responses — tests set these before calling code
        # that reads them, so the real parsing logic (not a re-implementation
        # of it) is what's under test. Shapes match the real DataHubGraph
        # methods exactly (verified against the live server):
        #   execute_graphql() returns the unwrapped `data` payload directly.
        #   get_search_results() returns {"entities": [...]}.
        self.graphql_response: dict[str, Any] = {}
        self.search_results_response: dict[str, Any] = {"entities": []}
        self.graphql_calls: list[dict] = []
        self.search_calls: list[dict] = []

    def emit_mcp(self, mcp: Any) -> None:
        self._recorder.mcps.append(mcp)

    def exists(self, urn: str) -> bool:
        return False

    def execute_graphql(self, query: str, variables: Any = None, **kwargs: Any) -> dict:
        self.graphql_calls.append({"query": query, "variables": variables})
        return self.graphql_response

    def get_search_results(self, start: int = 0, count: int = 1, entity: str = "dataset") -> dict:
        self.search_calls.append({"start": start, "count": count, "entity": entity})
        return self.search_results_response

    def get_tags(self, entity_urn: str) -> Any:
        return None


class FakeDataHubClient:
    """Records every write the publisher attempts."""

    def __init__(self) -> None:
        self.upserted: list[Any] = []
        self.updated: list[Any] = []
        self.lineage_calls: list[dict] = []
        self.mcps: list[Any] = []
        self.entities = FakeEntityClient(self)
        self.lineage = FakeLineageClient(self)
        self._graph = FakeGraph(self)

    # -- convenience accessors used by the assertions ----------------------

    def upserted_of_type(self, type_name: str) -> list[Any]:
        return [
            entity
            for entity in self.upserted
            if type(entity).__name__ == type_name
        ]


class ExplodingDataHubClient(FakeDataHubClient):
    """Fails on the first write, to prove a catalog outage cannot roll back or
    corrupt an import that Postgres has already committed."""

    def __init__(self, message: str = "GMS unreachable") -> None:
        super().__init__()
        self.message = message
        self.entities = self  # type: ignore[assignment]

    def upsert(self, entity: Any) -> None:
        raise ConnectionError(self.message)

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
        # The trust gate issues two *different* queries: a searchAcrossEntities
        # scan over a dataset's assertions, and a direct assertion(urn:) lookup
        # for the tenant's own freshness assertion. graphql_response serves the
        # former; set this to serve the latter. When left None, the direct lookup
        # is answered from reported_assertion_results, so tests that only care
        # about "what did we report" don't have to hand-build a response.
        self.assertion_response: dict[str, Any] | None = None
        self.reported_assertion_results: list[dict] = []
        # Configurable per-URN aspect responses for get_aspect().
        # Key: (entity_urn, aspect_type) or just entity_urn for tags.
        self.aspect_responses: dict[tuple[str, str], Any] = {}
        # Configurable per-URN tags responses for get_tags().
        self.tags_responses: dict[str, Any] = {}

    def emit_mcp(self, mcp: Any) -> None:
        self._recorder.mcps.append(mcp)

    def exists(self, urn: str) -> bool:
        return False

    def execute_graphql(self, query: str, variables: Any = None, **kwargs: Any) -> dict:
        self.graphql_calls.append({"query": query, "variables": variables})
        if "assertion(urn:" in query:
            if self.assertion_response is not None:
                return self.assertion_response
            return self._assertion_response_from_reports(
                (variables or {}).get("urn", "")
            )
        return self.graphql_response

    def _assertion_response_from_reports(self, urn: str) -> dict:
        """Echo back the newest result reported for `urn`, as GMS would.

        Mirrors the real read-after-write: reporting SUCCESS and then reading the
        assertion should show SUCCESS, so the poll loop terminates on the first
        attempt instead of exhausting its retries in every test.
        """
        matching = [r for r in self.reported_assertion_results if r["urn"] == urn]
        if not matching:
            return {"assertion": None}
        newest = matching[-1]
        return {
            "assertion": {
                "urn": urn,
                "info": {"type": "FRESHNESS", "description": None},
                "runEvents": {
                    "runEvents": [
                        {
                            "timestampMillis": newest["timestamp_millis"],
                            "result": {"type": newest["type"]},
                        }
                    ]
                },
            }
        }

    def report_assertion_result(
        self,
        urn: str,
        timestamp_millis: int,
        type: str,
        properties: Any = None,
        **kwargs: Any,
    ) -> bool:
        self.reported_assertion_results.append({
            "urn": urn,
            "timestamp_millis": timestamp_millis,
            "type": type,
            "properties": properties,
        })
        return True

    def get_search_results(self, start: int = 0, count: int = 1, entity: str = "dataset") -> dict:
        self.search_calls.append({"start": start, "count": count, "entity": entity})
        return self.search_results_response

    def get_tags(self, entity_urn: str) -> Any:
        return self.tags_responses.get(entity_urn)

    def get_aspect(self, entity_urn: str, aspect_type: str) -> Any:
        """Return a configurable aspect response for staleness checks.

        Tests set self.aspect_responses[(urn, type)] to a mock object whose
        attributes (.upstreams, .auditStamp, etc.) the real publisher code reads.
        """
        return self.aspect_responses.get((entity_urn, aspect_type))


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

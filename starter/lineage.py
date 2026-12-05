from collections import defaultdict, deque

from lib.runevent import column_lineage_facet, dataset, to_wire
from lib.types import ColumnEdge, ColumnRef, DatasetRef, ImpactResult, RunContext


def reachable(origin: ColumnRef, edges: set[ColumnEdge]) -> dict[ColumnRef, list[ColumnRef]]:
    """Cấp sẵn: duyệt theo chiều rộng, trả {cột tới được: đường đi từ origin}, kể cả origin."""
    neighbors = defaultdict(list)
    for edge in sorted(edges):
        neighbors[edge.source].append(edge.target)
    visited = {origin: [origin]}
    queue = deque([origin])
    while queue:
        node = queue.popleft()
        for child in neighbors[node]:
            if child not in visited:
                visited[child] = visited[node] + [child]
                queue.append(child)
    return visited


def build_run_event(context: RunContext, event_type: str, inputs: list[DatasetRef],
                    outputs: list[DatasetRef], column_edges: list[ColumnEdge]) -> dict:
    """Nhận ngữ cảnh run, loại sự kiện, danh sách dataset vào, ra và cạnh cấp cột.
    Trả đối tượng RunEvent hợp lệ theo schema OpenLineage kèm facet thích hợp.
    """
    if event_type not in {"START", "COMPLETE", "FAIL"}:
        raise ValueError("Loại sự kiện lineage chưa được hỗ trợ")
    sources = [dataset(ref) for ref in sorted(inputs)]
    if event_type == "COMPLETE":
        targets = [
            dataset(ref, column_lineage_facet(ref, column_edges))
            for ref in sorted(outputs)
        ]
    else:
        targets = []
    return to_wire(context, event_type, sources, targets)


def trace_impact(events: list[dict], origin: ColumnRef, run_ids: set[str],
                 expected_edges: set[ColumnEdge]) -> ImpactResult:
    """Nhận RunEvent, cột gốc, tập runId của lô và tập cạnh kỳ vọng.
    Trả ImpactResult(coverage, observed_edges, impacts, paths).
    """
    grouped: dict[str, list[dict]] = defaultdict(list)
    for event in events:
        rid = event.get("run", {}).get("runId")
        if rid in run_ids:
            grouped[rid].append(event)

    observed: set[ColumnEdge] = set()
    for _, run_events in grouped.items():
        ordered = sorted(run_events, key=lambda e: e.get("eventTime", ""))
        if len(ordered) != 2:
            continue
        if [e.get("eventType") for e in ordered] != ["START", "COMPLETE"]:
            continue
        start_job = ordered[0].get("job", {})
        end_job = ordered[1].get("job", {})
        if (start_job.get("namespace"), start_job.get("name")) != (
            end_job.get("namespace"),
            end_job.get("name"),
        ):
            continue
        complete = ordered[1]
        for out in complete.get("outputs", []):
            cl = out.get("facets", {}).get("columnLineage")
            if not cl:
                continue
            for target_field, field_spec in cl.get("fields", {}).items():
                target_ref = ColumnRef(out["namespace"], out["name"], target_field)
                for inp in field_spec.get("inputFields", []):
                    source_ref = ColumnRef(inp["namespace"], inp["name"], inp["field"])
                    observed.add(ColumnEdge(source_ref, target_ref))

    confirmed = reachable(origin, observed)
    possible = reachable(origin, observed | expected_edges)

    impacts: dict[str, str] = {}
    paths: dict[str, list[ColumnRef]] = {}
    for col_ref in sorted(possible):
        if col_ref == origin:
            continue
        key = f"{col_ref.name}/{col_ref.field}"
        if col_ref in confirmed:
            impacts[key] = "CONFIRMED_IMPACT"
            paths[key] = confirmed[col_ref]
        else:
            impacts[key] = "POSSIBLE_IMPACT"
            paths[key] = possible[col_ref]

    matched = len(observed & expected_edges)
    coverage = f"{matched}/{len(expected_edges)}"
    return ImpactResult(
        coverage=coverage,
        observed_edges=sorted(observed),
        impacts=impacts,
        paths=paths,
    )

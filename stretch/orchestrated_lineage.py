"""S11: lineage cấp orchestrator. Mô phỏng sự kiện mà provider OpenLineage của Airflow 3 phát ra."""
from collections import defaultdict
from datetime import timedelta

from lib.clock import parse_utc, run_id, utc
from lib.runevent import RUN_SCHEMA
from stretch.ol_facets import JOB_TYPE_SCHEMA, NAMESPACE, PARENT_SCHEMA, PRODUCER


def _job_type_facet(job_type: str) -> dict:
    return {
        "_producer": PRODUCER,
        "_schemaURL": JOB_TYPE_SCHEMA,
        "processingType": "BATCH",
        "integration": "AIRFLOW",
        "jobType": job_type,
    }


def _datasets(names: list[str]) -> list[dict]:
    return [{"namespace": NAMESPACE, "name": name, "facets": {}} for name in names]


def _make_event(event_type: str, event_time: str, job_name: str, rid: str,
                job_type: str, inputs: list[dict], outputs: list[dict],
                parent: dict | None = None) -> dict:
    run_facets = {"parent": parent} if parent is not None else {}
    return {
        "eventType": event_type,
        "eventTime": event_time,
        "producer": PRODUCER,
        "schemaURL": RUN_SCHEMA + "#/$defs/RunEvent",
        "run": {"runId": rid, "facets": run_facets},
        "job": {
            "namespace": NAMESPACE,
            "name": job_name,
            "facets": {"jobType": _job_type_facet(job_type)},
        },
        "inputs": inputs,
        "outputs": outputs,
    }


def dag_run_events(dag_id: str, logical_date: str, tasks: list, failed_task: str | None = None) -> list:
    """Phát chuỗi RunEvent 2-0-2 cho DAG run và các task kèm ParentRunFacet & JobTypeJobFacet."""
    batch = f"{dag_id}/{logical_date}"
    dag_rid = run_id(batch, dag_id)
    start_dt = parse_utc(logical_date)

    parent_facet = {
        "_producer": PRODUCER,
        "_schemaURL": PARENT_SCHEMA,
        "run": {"runId": dag_rid},
        "job": {"namespace": NAMESPACE, "name": dag_id},
        "root": {
            "run": {"runId": dag_rid},
            "job": {"namespace": NAMESPACE, "name": dag_id},
        },
    }

    events: list[dict] = []

    def next_time() -> str:
        return utc(start_dt + timedelta(seconds=len(events)))

    events.append(_make_event("START", next_time(), dag_id, dag_rid, "DAG", [], []))

    dag_failed = False
    for task in tasks:
        task_id = task["task_id"]
        task_job = f"{dag_id}.{task_id}"
        task_rid = run_id(batch, task_job)
        task_inputs = _datasets(task.get("inputs", []))
        task_outputs = _datasets(task.get("outputs", []))

        events.append(
            _make_event("START", next_time(), task_job, task_rid, "TASK", task_inputs, [], parent_facet)
        )
        if failed_task is not None and task_id == failed_task:
            events.append(
                _make_event("FAIL", next_time(), task_job, task_rid, "TASK", task_inputs, [], parent_facet)
            )
            dag_failed = True
            break
        events.append(
            _make_event("COMPLETE", next_time(), task_job, task_rid, "TASK", task_inputs, task_outputs, parent_facet)
        )

    events.append(
        _make_event("FAIL" if dag_failed else "COMPLETE", next_time(), dag_id, dag_rid, "DAG", [], [])
    )
    return events


def derive_task_graph(events: list) -> list:
    """Suy ra các cạnh chuyển giao dataset giữa các task COMPLETE cùng một DAG run."""
    by_dag: dict[str, list[dict]] = defaultdict(list)
    for event in events:
        if event.get("eventType") != "COMPLETE":
            continue
        parent = event.get("run", {}).get("facets", {}).get("parent")
        if not parent:
            continue
        dag_rid = parent["run"]["runId"]
        by_dag[dag_rid].append(event)

    edges: set[tuple[str, str, str]] = set()
    for task_events in by_dag.values():
        for upstream in task_events:
            up_name = upstream["job"]["name"]
            up_outputs = {ds["name"] for ds in upstream.get("outputs", [])}
            for downstream in task_events:
                down_name = downstream["job"]["name"]
                if up_name == down_name:
                    continue
                down_inputs = {ds["name"] for ds in downstream.get("inputs", [])}
                for ds_name in up_outputs & down_inputs:
                    edges.add((up_name, down_name, ds_name))

    return [
        {"upstream": u, "downstream": d, "dataset": ds}
        for u, d, ds in sorted(edges)
    ]

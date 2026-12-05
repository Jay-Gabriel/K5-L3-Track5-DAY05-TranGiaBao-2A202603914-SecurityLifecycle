"""S12: nối dataset Gold với lần huấn luyện MLflow (Track 5 / Module 6)."""
from lib.clock import parse_utc, run_id, utc
from lib.runevent import RUN_SCHEMA, dataset_version_facet
from stretch.ol_facets import MLFLOW_SCHEMA, NAMESPACE, PRODUCER

TRAIN_JOB = "train_cancel_model"


def training_run_record(gate: dict, snapshot: dict, params: dict) -> dict:
    """Chặn huấn luyện khi cổng không PUBLISH; ngược lại dựng tags và metadata dataset."""
    decision = gate["decision"]
    if decision != "PUBLISH":
        return {"allowed": False, "reason": "GATE_" + decision, "tags": {}}

    tags = {
        "lineage.dataset_name": str(snapshot["name"]),
        "lineage.dataset_version": str(snapshot["version"]),
        "lineage.dataset_sha256": str(snapshot["sha256"]),
        "lineage.gate_decision": str(decision),
        "lineage.candidate_id": str(gate["candidate_id"]),
    }
    return {
        "allowed": True,
        "reason": None,
        "tags": tags,
        "dataset": {
            "name": snapshot["name"],
            "digest": snapshot["sha256"][:16],
            "context": "training",
            "rows": snapshot["rows"],
        },
        "params": params,
    }


def training_event(record: dict, mlflow_run_id: str, experiment: str, event_time: str) -> dict:
    """Phát RunEvent COMPLETE cho job huấn luyện kèm facet tùy biến mlflow."""
    if not record.get("allowed"):
        raise ValueError("Không được phép phát sự kiện huấn luyện khi cổng chặn")

    tags = record["tags"]
    ds = record["dataset"]
    ds_version = tags["lineage.dataset_version"]
    return {
        "eventType": "COMPLETE",
        "eventTime": utc(parse_utc(event_time)),
        "producer": PRODUCER,
        "schemaURL": RUN_SCHEMA + "#/$defs/RunEvent",
        "run": {
            "runId": run_id(ds_version, TRAIN_JOB),
            "facets": {
                "mlflow": {
                    "_producer": PRODUCER,
                    "_schemaURL": MLFLOW_SCHEMA,
                    "runId": mlflow_run_id,
                    "experiment": experiment,
                    "datasetDigest": ds["digest"],
                }
            },
        },
        "job": {"namespace": NAMESPACE, "name": TRAIN_JOB, "facets": {}},
        "inputs": [
            {
                "namespace": NAMESPACE,
                "name": ds["name"],
                "facets": {"version": dataset_version_facet(ds_version)},
            }
        ],
        "outputs": [],
    }


def log_to_mlflow(record: dict, tracking_uri: str, experiment: str) -> str:
    """Ghi run, tags, params và dataset input lên MLflow tracking store cục bộ."""
    if not record.get("allowed"):
        raise ValueError("Không được phép ghi MLflow khi cổng chặn")

    import mlflow
    from mlflow.entities import Dataset, DatasetInput, InputTag
    from mlflow.tracking import MlflowClient

    mlflow.set_tracking_uri(tracking_uri)
    mlflow.set_experiment(experiment)
    with mlflow.start_run() as run:
        mlflow.log_params(record["params"])
        mlflow.set_tags(record["tags"])
        ds = record["dataset"]
        dataset_entity = Dataset(
            name=ds["name"],
            digest=ds["digest"],
            source_type="local",
            source=record["tags"]["lineage.dataset_version"],
        )
        dataset_input = DatasetInput(
            dataset=dataset_entity,
            tags=[InputTag(key="mlflow.data.context", value=ds["context"])],
        )
        MlflowClient().log_inputs(run.info.run_id, [dataset_input])
        return run.info.run_id

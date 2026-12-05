from datetime import timedelta

from lib.clock import parse_utc, utc


def validate_raci(change_raci: dict) -> dict:
    """Kiểm RACI có đúng một A và ít nhất một R."""
    accountable = [role for role, code in change_raci.items() if code == "A"]
    responsible = [role for role, code in change_raci.items() if code == "R"]
    valid = len(accountable) == 1 and len(responsible) >= 1
    return {"valid": valid, "accountable": accountable[0] if valid else None}


def escalation_decision(incident: dict, charter: dict) -> dict:
    """Áp charter leo thang cho một sự cố theo severity và cột bị ảnh hưởng."""
    severity = incident["severity"]
    rule = next((row for row in charter.get("escalation", []) if row.get("severity") == severity), None)
    if rule is None:
        raise ValueError(f"Severity không có trong charter: {severity}")

    detected = parse_utc(incident["detected_at"])
    respond_by = utc(detected + timedelta(minutes=rule["respond_minutes"]))

    affected_cols = set(incident.get("columns", []))
    notify = sorted(
        consumer["id"]
        for consumer in charter.get("consumers", [])
        if set(consumer.get("columns", [])) & affected_cols
    )
    consulted = sorted(
        role for role, code in charter.get("change_raci", {}).items() if code == "C"
    )
    return {
        "incident_id": incident["id"],
        "decider": rule["decider"],
        "exception_approver": rule["exception_approver"],
        "respond_by": respond_by,
        "notify": notify,
        "consulted": consulted,
        "evidence": [
            "results/gate.json",
            "results/ci/summary.json",
            "results/lineage/full/events.jsonl",
        ],
    }

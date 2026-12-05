"""S13: xuất kết quả chất lượng thành metric Prometheus text exposition 0.0.4."""
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from lib.clock import parse_utc

ACTION_LEVEL = {"PASS": 0, "WARN": 1, "QUARANTINE": 2, "HOLD": 3}


def _escape_label(value: str) -> str:
    return str(value).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _labels(pairs: dict[str, str]) -> str:
    inner = ",".join(f'{k}="{_escape_label(v)}"' for k, v in sorted(pairs.items()))
    return "{" + inner + "}"


def render_metrics(rules: list, batch_action: str, finished_at: str) -> str:
    """Sinh văn bản Prometheus text exposition 0.0.4 cho chất lượng batch."""
    if batch_action not in ACTION_LEVEL:
        raise ValueError(f"batch_action không hợp lệ: {batch_action}")

    sorted_rules = sorted(rules, key=lambda r: r["rule_id"])
    lines: list[str] = []

    lines.append("# HELP n20_quality_rule_pass_ratio Pass ratio per quality rule (0-1).")
    lines.append("# TYPE n20_quality_rule_pass_ratio gauge")
    for rule in sorted_rules:
        if rule.get("pass_rate") is None:
            continue
        ratio = round(float(rule["pass_rate"]) / 100.0, 4)
        lbl = _labels({"dimension": rule["dimension"], "rule_id": rule["rule_id"]})
        lines.append(f"n20_quality_rule_pass_ratio{lbl} {ratio}")

    lines.append("# HELP n20_quality_rule_eligible_rows Eligible row count per quality rule.")
    lines.append("# TYPE n20_quality_rule_eligible_rows gauge")
    for rule in sorted_rules:
        lbl = _labels({"dimension": rule["dimension"], "rule_id": rule["rule_id"]})
        lines.append(f"n20_quality_rule_eligible_rows{lbl} {rule['eligible_count']}")

    lines.append("# HELP n20_quality_batch_action_level Numeric severity level of batch action.")
    lines.append("# TYPE n20_quality_batch_action_level gauge")
    lines.append(f"n20_quality_batch_action_level {ACTION_LEVEL[batch_action]}")

    if batch_action in {"PASS", "WARN"}:
        epoch = int(parse_utc(finished_at).timestamp())
        lines.append("# HELP n20_quality_last_success_timestamp_seconds Unix epoch of last successful batch.")
        lines.append("# TYPE n20_quality_last_success_timestamp_seconds gauge")
        lines.append(f"n20_quality_last_success_timestamp_seconds {epoch}")

    return "\n".join(lines) + "\n"


def push_metrics(text: str, gateway_url: str, job: str = "n20_quality") -> int:
    """Đẩy metric lên Pushgateway cục bộ (chỉ chấp nhận 127.0.0.1)."""
    parsed = urlsplit(gateway_url)
    if parsed.hostname != "127.0.0.1":
        raise ValueError("Chỉ cho phép đẩy metric tới Pushgateway tại 127.0.0.1")
    url = f"{gateway_url.rstrip('/')}/metrics/job/{job}"
    req = Request(
        url,
        data=text.encode("utf-8"),
        method="PUT",
        headers={"Content-Type": "text/plain; version=0.0.4"},
    )
    with urlopen(req, timeout=15) as resp:
        return resp.status

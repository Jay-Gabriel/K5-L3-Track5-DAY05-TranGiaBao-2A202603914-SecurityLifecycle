from datetime import datetime

from duckdb import DuckDBPyConnection

from lib.clock import parse_utc
from lib.db import compare_groups, compare_orders
from lib.silver_rules import group_by_key
from lib.types import DedupResult, Event, GateResult


def validate_envelope(raw: object) -> str | None:
    """Nhận một giá trị JSON bất kỳ ở Bronze.
    Trả None khi envelope hợp lệ, ngược lại trả mã lỗi đầu tiên theo thứ tự:
    BAD_OP, MISSING_AFTER, MISSING_SOURCE, EMPTY_ORDER_ID, BAD_SOURCE_SEQ,
    BAD_TIMESTAMP, BAD_INGEST_ID.
    """
    if not isinstance(raw, dict) or raw.get("op") not in ("c", "u"):
        return "BAD_OP"
    after = raw.get("after")
    if not isinstance(after, dict):
        return "MISSING_AFTER"
    source = raw.get("source")
    if not isinstance(source, dict):
        return "MISSING_SOURCE"
    order_id = after.get("order_id")
    if not isinstance(order_id, str) or not order_id.strip():
        return "EMPTY_ORDER_ID"
    source_seq = source.get("source_seq")
    if type(source_seq) is not int or source_seq < 0 or source_seq >= 2**63:
        return "BAD_SOURCE_SEQ"
    try:
        parse_utc(after.get("event_at"))
        parse_utc(raw.get("ingest_ts"))
    except (ValueError, TypeError):
        return "BAD_TIMESTAMP"
    ingest_id = raw.get("ingest_id")
    if not isinstance(ingest_id, str) or not ingest_id.strip():
        return "BAD_INGEST_ID"
    return None


def deduplicate(events: list[Event]) -> DedupResult:
    """Nhận các lần nhận Event đã qua cổng Bronze.
    Trả DedupResult gồm lần nhận đại diện, ID replay và ID cách ly.
    """
    kept: list[Event] = []
    replayed_ids: list[str] = []
    quarantined_ids: list[str] = []
    for _, group in sorted(group_by_key(events).items()):
        ordered = sorted(group, key=lambda e: (e.ingest_ts, e.ingest_id))
        payloads = {e.payload for e in ordered}
        if len(payloads) > 1:
            quarantined_ids.extend(e.ingest_id for e in ordered)
        else:
            kept.append(ordered[0])
            replayed_ids.extend(e.ingest_id for e in ordered[1:])
    return DedupResult(
        kept=kept,
        replayed_ids=sorted(replayed_ids),
        quarantined_ids=sorted(quarantined_ids),
    )


def reconcile(con: DuckDBPyConnection, candidate_id: str, cutoff: datetime) -> GateResult:
    """Nhận kết nối có dữ liệu Silver và Gold, ID ứng viên và cutoff UTC.
    Trả GateResult với quyết định PUBLISH hoặc HOLD.
    """
    upstream_hold, silver_count, group_diffs = compare_groups(con, candidate_id, cutoff)
    if upstream_hold:
        return GateResult("HOLD", "UPSTREAM_HOLD")
    if silver_count == 0:
        return GateResult("HOLD", "EMPTY_SILVER")
    if group_diffs:
        order_diffs = compare_orders(con, candidate_id, cutoff)
        return GateResult("HOLD", "GROUP_MISMATCH", group_diffs=group_diffs, order_diffs=order_diffs)
    return GateResult("PUBLISH", "RECONCILED")

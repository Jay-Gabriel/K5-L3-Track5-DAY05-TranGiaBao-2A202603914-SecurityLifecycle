"""S14: lưu giữ dữ liệu (retention) và hạn xử lý yêu cầu của chủ thể dữ liệu."""
from datetime import datetime, timedelta

from lib.clock import parse_utc, utc

BREACH_MIN_YEARS = 5
UNIT_DAYS = {"d": 1, "day": 1, "days": 1, "y": 365, "year": 365, "years": 365}
DSAR_RULES = {
    "withdraw": (15, 15), "restrict": (15, 15), "object": (15, 15),
    "access": (10, 10), "rectify": (10, 10),
    "delete": (20, 20),
    "protect": (15, 15),
}


def _add_years(dt: datetime, years: int) -> datetime:
    try:
        return dt.replace(year=dt.year + years)
    except ValueError:
        return dt.replace(year=dt.year + years, day=28)


def contract_retention_days(contract: dict) -> dict:
    """Đọc slaProperties có property == 'retention' và quy đổi sang số ngày."""
    result: dict[str, int] = {}
    for item in contract.get("slaProperties", []):
        if not isinstance(item, dict) or item.get("property") != "retention":
            continue
        unit = str(item.get("unit", "")).lower()
        if unit not in UNIT_DAYS:
            raise ValueError(f"Đơn vị retention không được hỗ trợ: {item.get('unit')}")
        element = item.get("element") or "*"
        result[element] = int(item["value"]) * UNIT_DAYS[unit]
    return result


def retention_plan(assets: list, now: str) -> list:
    """Lập kế hoạch keep / purge / retain_legal_hold / policy_violation cho từng tài sản."""
    now_dt = parse_utc(now)
    plan: list[dict] = []

    for asset in sorted(assets, key=lambda a: a["id"]):
        asset_id = asset["id"]
        kind = asset["kind"]
        retention_days = asset.get("retention_days")
        legal_hold = bool(asset.get("legal_hold", False))

        if kind == "aggregate" and retention_days is None:
            plan.append({"id": asset_id, "action": "keep", "expires_at": None})
            continue

        if kind == "personal":
            if retention_days is None:
                plan.append({"id": asset_id, "action": "policy_violation", "expires_at": None})
                continue
            expires_dt = parse_utc(asset["created_at"]) + timedelta(days=retention_days)
        elif kind == "breach_record":
            remediated = asset.get("remediated_at")
            if retention_days is None or not remediated:
                plan.append({"id": asset_id, "action": "policy_violation", "expires_at": None})
                continue
            rem_dt = parse_utc(remediated)
            min_expires = _add_years(rem_dt, BREACH_MIN_YEARS)
            expires_dt = rem_dt + timedelta(days=retention_days)
            if expires_dt < min_expires:
                plan.append({"id": asset_id, "action": "policy_violation", "expires_at": None})
                continue
        else:
            expires_dt = parse_utc(asset["created_at"]) + timedelta(days=retention_days)

        if expires_dt > now_dt:
            action = "keep"
        elif legal_hold:
            action = "retain_legal_hold"
        else:
            action = "purge"

        plan.append({"id": asset_id, "action": action, "expires_at": utc(expires_dt)})

    return plan


def dsar_deadlines(request_type: str, received_at: str, holidays: list | None = None,
                   extended: bool = False) -> dict:
    """Tính hạn phản hồi 02 ngày làm việc và hạn thực hiện theo Điều 5 NĐ 356/2025/NĐ-CP."""
    if request_type not in DSAR_RULES:
        raise ValueError(f"Loại yêu cầu DSAR không hợp lệ: {request_type}")

    received_dt = parse_utc(received_at)
    holiday_set = set(holidays or [])

    respond_dt = received_dt
    added = 0
    while added < 2:
        respond_dt += timedelta(days=1)
        if respond_dt.weekday() < 5 and respond_dt.strftime("%Y-%m-%d") not in holiday_set:
            added += 1

    base_days, ext_days = DSAR_RULES[request_type]
    total_days = base_days + (ext_days if extended else 0)
    complete_dt = received_dt + timedelta(days=total_days)
    return {
        "respond_by": utc(respond_dt),
        "complete_by": utc(complete_dt),
    }

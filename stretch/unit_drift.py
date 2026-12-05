import statistics


def _extract_unit(prop: dict) -> str | None:
    for item in prop.get("customProperties", []):
        if isinstance(item, dict) and item.get("property") == "unit":
            return item.get("value")
    return None


def classify_unit_change(base_props: list, candidate_props: list) -> list:
    """Phát hiện đổi đơn vị (customProperties.unit) giữa bản base và candidate."""
    base_map = {p["name"]: p for p in base_props}
    cand_map = {p["name"]: p for p in candidate_props}
    changes: list[dict] = []
    for column in sorted(base_map.keys() & cand_map.keys()):
        old_unit = _extract_unit(base_map[column])
        new_unit = _extract_unit(cand_map[column])
        if old_unit is not None and new_unit is not None and old_unit != new_unit:
            changes.append({
                "column": column,
                "from": old_unit,
                "to": new_unit,
                "change": "major",
            })
    return changes


def unit_drift_check(baseline: list, observed: list, low: float = 0.5, high: float = 2.0) -> dict:
    """So trung vị quan sát với trung vị nền; ngoài [low, high] thì BLOCK."""
    if not baseline or not observed:
        return {"median_ratio": None, "action": "NO_DATA"}
    base_median = statistics.median(baseline)
    if base_median == 0:
        return {"median_ratio": None, "action": "NO_DATA"}
    obs_median = statistics.median(observed)
    ratio = obs_median / base_median
    return {
        "median_ratio": round(float(ratio), 3),
        "action": "PASS" if (low <= ratio <= high) else "BLOCK",
    }

from datetime import datetime
from fractions import Fraction
import math
import statistics


def _check_finite_number(value: object, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} phải là số hữu hạn")
    return float(value)


def volume_check(baseline: int, observed: int, minimum: float = 0.75) -> dict:
    """So tỷ lệ số hàng quan sát trên baseline cùng khung giờ."""
    b = _check_finite_number(baseline, "baseline")
    o = _check_finite_number(observed, "observed")
    m = _check_finite_number(minimum, "minimum")
    if b < 0 or o < 0 or not (0 <= m <= 1):
        raise ValueError("Tham số volume_check không hợp lệ")
    if b == 0:
        return {"volume_ratio": None, "action": "WARN"}
    ratio = o / b
    return {"volume_ratio": ratio, "action": "PASS" if ratio >= m else "WARN"}


def freshness_check(checked_at: str, latest_published_at: str, max_minutes: float = 15) -> dict:
    """Kiểm tuổi dữ liệu từ mốc công bố mới nhất tới thời điểm kiểm (ISO-8601 có múi giờ)."""
    limit = _check_finite_number(max_minutes, "max_minutes")
    if limit <= 0:
        raise ValueError("max_minutes phải dương")
    checked = datetime.fromisoformat(checked_at.replace("Z", "+00:00"))
    latest = datetime.fromisoformat(latest_published_at.replace("Z", "+00:00"))
    if checked.tzinfo is None or latest.tzinfo is None:
        raise ValueError("Thiếu múi giờ")
    age_minutes = (checked - latest).total_seconds() / 60.0
    if age_minutes < 0:
        raise ValueError("Mốc công bố nằm sau thời điểm kiểm")
    return {
        "age_minutes": round(age_minutes, 2),
        "action": "WARN" if age_minutes > limit else "PASS",
    }


def baseline_band(history: list, observed, sensitivity: float = 3, direction: str = "drop") -> dict:
    """So giá trị quan sát với dải trung bình ± sensitivity * std(n-1) của lịch sử."""
    if direction not in {"drop", "spike", "both"}:
        raise ValueError("direction phải là drop, spike hoặc both")
    sens = _check_finite_number(sensitivity, "sensitivity")
    if sens <= 0:
        raise ValueError("sensitivity phải dương")
    obs = _check_finite_number(observed, "observed")
    if obs < 0:
        raise ValueError("observed không được âm")
    if not isinstance(history, list) or len(history) < 2:
        raise ValueError("Lịch sử cần ít nhất 2 điểm")
    vals = []
    for item in history:
        v = _check_finite_number(item, "history")
        if v < 0:
            raise ValueError("Giá trị lịch sử không được âm")
        vals.append(v)

    mean = statistics.mean(vals)
    std = statistics.stdev(vals)
    lower = mean - sens * std
    upper = mean + sens * std

    if std == 0:
        z_score = None
        is_drop = obs < mean
        is_spike = obs > mean
    else:
        z_score = round((obs - mean) / std, 2)
        is_drop = obs < lower
        is_spike = obs > upper

    if direction == "drop":
        warn = is_drop
    elif direction == "spike":
        warn = is_spike
    else:
        warn = is_drop or is_spike

    return {
        "expected": round(mean, 2),
        "lower": round(lower, 2),
        "upper": round(upper, 2),
        "z_score": z_score,
        "action": "WARN" if warn else "PASS",
    }


def distribution_check(history: list, observed: dict, value: str = "paid", sensitivity: float = 3) -> dict:
    """Tính tỷ trọng trạng thái value ở mỗi lô và kiểm lệch phân phối bằng baseline_band."""
    def share(counts: dict) -> float:
        if not isinstance(counts, dict) or not counts:
            raise ValueError("Lô trạng thái không hợp lệ")
        total = 0.0
        for count in counts.values():
            c = _check_finite_number(count, "count")
            if c < 0:
                raise ValueError("Số hàng không được âm")
            total += c
        if total <= 0:
            raise ValueError("Tổng số hàng của lô phải dương")
        return float(counts.get(value, 0)) / total

    hist_shares = [share(batch) for batch in history]
    obs_share = share(observed)
    band = baseline_band(hist_shares, obs_share, sensitivity=sensitivity, direction="both")
    return {"share": round(obs_share, 2), **band}


def slo_check(good: int, total: int, target: float = 0.99) -> dict:
    """Tính SLI và ngân sách lỗi còn lại bằng Fraction tại đúng biên."""
    if isinstance(good, bool) or isinstance(total, bool) or not isinstance(good, int) or not isinstance(total, int):
        raise ValueError("good và total phải là số nguyên")
    if good < 0 or total < 0 or good > total:
        raise ValueError("good/total không hợp lệ")
    t = _check_finite_number(target, "target")
    if not (0 < t < 1):
        raise ValueError("target phải nằm trong (0, 1)")
    if total == 0:
        return {"sli": None, "budget_remaining": None, "action": "PASS"}

    sli_frac = Fraction(good, total)
    target_frac = Fraction(str(target))
    bad = total - good
    budget_frac = Fraction(1, 1) - Fraction(bad, 1) / ((Fraction(1, 1) - target_frac) * total)
    return {
        "sli": float(sli_frac),
        "budget_remaining": float(budget_frac),
        "action": "PASS" if sli_frac >= target_frac else "WARN",
    }

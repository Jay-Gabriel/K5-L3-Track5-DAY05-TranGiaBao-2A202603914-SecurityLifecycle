from collections import defaultdict

from lib.clock import parse_utc


def check_training(rows):
    """Kiểm rò rỉ tương lai (available_at > prediction_at) và đơn bị chia nhiều split."""
    future_features: set[str] = set()
    splits_by_order: dict[str, set[str]] = defaultdict(set)

    for row in rows:
        available_at = parse_utc(row["available_at"])
        prediction_at = parse_utc(row["prediction_at"])
        if available_at > prediction_at:
            future_features.add(row["feature_id"])
        splits_by_order[row["order_id"]].add(row["split"])

    overlap_orders = sorted(oid for oid, splits in splits_by_order.items() if len(splits) > 1)
    future_sorted = sorted(future_features)
    decision = "HOLD" if (future_sorted or overlap_orders) else "PASS"
    return {
        "decision": decision,
        "future_features": future_sorted,
        "overlap_orders": overlap_orders,
    }

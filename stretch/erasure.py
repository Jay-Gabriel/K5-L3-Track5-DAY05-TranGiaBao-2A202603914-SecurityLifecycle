from collections import defaultdict, deque
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib.clock import parse_utc


def erasure_plan(assets, source, *, effective_date):
    """Duyệt đồ thị tài sản theo BFS từ source và lập kế hoạch xóa/giữ/leo thang."""
    parse_utc(effective_date)
    by_id = {asset["id"]: asset for asset in assets}
    children: dict[str, list[str]] = defaultdict(list)
    for asset in assets:
        for parent_id in asset.get("parent_ids", []):
            children[parent_id].append(asset["id"])

    actions: list[dict] = []
    audit: list[dict] = []
    visited: set[str] = set()
    queue = deque([source])

    while queue:
        asset_id = queue.popleft()
        if asset_id in visited or asset_id not in by_id:
            continue
        visited.add(asset_id)
        asset = by_id[asset_id]

        if asset.get("contains_customer_id", True):
            owner = asset.get("owner")
            if not owner:
                action, reason = "escalate", "MISSING_OWNER"
            elif asset.get("legal_hold"):
                action, reason = "retain_legal_hold", "LEGAL_HOLD"
            else:
                action, reason = "delete", "ERASURE_ELIGIBLE"
            entry = {
                "asset_id": asset_id,
                "action": action,
                "reason_code": reason,
                "effective_date": effective_date,
                "owner": owner,
            }
            actions.append(entry)
            audit.append({**entry, "event": "ERASURE_DECISION"})

        for child_id in sorted(children.get(asset_id, [])):
            if child_id not in visited:
                queue.append(child_id)

    return {"actions": actions, "audit": audit}


if __name__ == "__main__":
    import argparse
    from lib.io import read_json, write_json
    from lib.paths import FIXTURES, RESULTS

    parser = argparse.ArgumentParser(description="Lập kế hoạch xóa dữ liệu theo lineage")
    parser.add_argument("--graph", type=Path, default=FIXTURES / "s8/asset_graph.json")
    parser.add_argument("--out", type=Path, default=RESULTS / "stretch/erasure_plan.json")
    args = parser.parse_args()
    graph = read_json(args.graph)
    write_json(args.out, erasure_plan(graph["assets"], graph["source"],
                                    effective_date=graph["effective_date"]))

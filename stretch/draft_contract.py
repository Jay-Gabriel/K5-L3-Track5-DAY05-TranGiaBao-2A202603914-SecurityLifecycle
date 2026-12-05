import argparse
import re
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib.contracts import load_contract
from lib.io import canonical, read_jsonl, write_json, write_text
from lib.llm import draft
from lib.paths import CONTRACTS, DATA, RESULTS
from stretch.draft_review import review

_FENCE_RE = re.compile(r"\A\s*```[A-Za-z0-9_-]*\s*\n(.*?)\n```\s*\Z", re.DOTALL)


def _strip_fence(text: str) -> str:
    match = _FENCE_RE.match(text.strip())
    return match.group(1) if match else text


def _valid_draft_shape(doc: object) -> bool:
    if not isinstance(doc, dict):
        return False
    schema = doc.get("schema")
    if not isinstance(schema, list) or not schema or not isinstance(schema[0], dict):
        return False
    props = schema[0].get("properties")
    return isinstance(props, list) and all(isinstance(p, dict) and isinstance(p.get("name"), str) for p in props)


def run(out: Path) -> list[str]:
    """Nháp ODCS từ tối đa 50 lần nhận đã lọc trường, ghi bản nháp và kết quả đối chiếu."""
    out = Path(out)
    raw_rows = read_jsonl(DATA / "integration/order_events.jsonl")[:50]
    filtered = []
    for row in raw_rows:
        if isinstance(row, dict) and isinstance(row.get("after"), dict):
            after = row["after"]
            filtered.append({
                "order_id": after.get("order_id"),
                "customer_id": after.get("customer_id"),
                "status": after.get("status"),
                "amount_vnd": after.get("amount_vnd"),
                "currency": after.get("currency"),
            })

    messages = [
        {
            "role": "system",
            "content": "Draft an ODCS v3.2.0 YAML DataContract for the orders dataset with schema[0].properties.",
        },
        {
            "role": "user",
            "content": f"Infer an ODCS 3.2.0 YAML contract from these filtered sample receipts:\n{canonical(filtered)}",
        },
    ]

    reply = draft(messages, out)
    cleaned = _strip_fence(reply)
    write_text(out / "stretch/draft.odcs.yaml", cleaned)

    try:
        doc = yaml.safe_load(cleaned)
    except yaml.YAMLError:
        doc = None

    if not _valid_draft_shape(doc):
        issues = ["INVALID_DRAFT"]
    else:
        orders = load_contract(CONTRACTS / "orders.odcs.yaml")
        customers = load_contract(CONTRACTS / "customers.odcs.yaml")
        issues = review(doc, orders, customers)

    write_json(out / "stretch/draft_review.json", {"issues": issues})
    return issues


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="So bản nháp ODCS với hợp đồng chuẩn")
    parser.add_argument("--out", type=Path, default=RESULTS)
    print("\n".join(run(parser.parse_args().out)))

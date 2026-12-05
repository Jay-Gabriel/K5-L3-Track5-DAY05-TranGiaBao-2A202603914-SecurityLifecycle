from typing import Literal

from lib.contracts import (contract_columns, contract_primary_key, enum, fixture_valid, logical_type,
                           migration_matches, valid_contract, version)
from lib.types import Approval, Change, CiResult, Contract, Migration, Ownership


def classify_changes(base: Contract, proposed: Contract) -> list[Change]:
    """Nhận hợp đồng ODCS base và candidate đã đọc.
    Trả danh sách Change có trường, dạng thay đổi và mức tương thích.
    """
    old, new = contract_columns(base), contract_columns(proposed)
    changes: list[Change] = []
    for field in sorted(old.keys() - new.keys()):
        changes.append(Change(field, "REMOVE", "BREAKING", old[field]))
    for field in sorted(new.keys() - old.keys()):
        classification = "BREAKING" if new[field].get("required") else "COMPATIBLE"
        changes.append(Change(field, "ADD", classification, after=new[field]))

    for field in sorted(old.keys() & new.keys()):
        old_col, new_col = old[field], new[field]

        old_type, new_type = logical_type(old_col), logical_type(new_col)
        if old_type != new_type:
            cls = "COMPATIBLE" if (old_type == "int" and new_type == "bigint") else "BREAKING"
            changes.append(Change(field, "TYPE", cls, old_type, new_type))

        old_req = bool(old_col.get("required", False))
        new_req = bool(new_col.get("required", False))
        if old_req != new_req:
            cls = "BREAKING" if (not old_req and new_req) else "COMPATIBLE"
            changes.append(Change(field, "REQUIRED", cls, old_req, new_req))

        old_enum, new_enum = enum(old_col), enum(new_col)
        if old_enum != new_enum:
            if old_enum is not None and new_enum is not None:
                old_set, new_set = set(old_enum), set(new_enum)
                if old_set != new_set:
                    cls = "COMPATIBLE" if old_set < new_set else "BREAKING"
                    changes.append(Change(field, "ENUM", cls, old_enum, new_enum))
            elif old_enum is not None and new_enum is None:
                changes.append(Change(field, "ENUM", "COMPATIBLE", old_enum, new_enum))
            else:
                changes.append(Change(field, "ENUM", "BREAKING", old_enum, new_enum))

        old_cls, new_cls = old_col.get("classification"), new_col.get("classification")
        if old_cls != new_cls:
            changes.append(Change(field, "CLASSIFICATION", "COMPATIBLE", old_cls, new_cls))

        old_desc, new_desc = old_col.get("description"), new_col.get("description")
        if old_desc != new_desc:
            changes.append(Change(field, "DESCRIPTION", "COMPATIBLE", old_desc, new_desc))

    old_pk, new_pk = contract_primary_key(base), contract_primary_key(proposed)
    if old_pk != new_pk:
        changes.append(Change("primary_key", "PRIMARY_KEY", "BREAKING", old_pk, new_pk))

    return changes


def required_bump(changes: list[Change]) -> Literal["major", "minor", "patch"]:
    """Nhận danh sách Change từ phép so hợp đồng.
    Trả major, minor hoặc patch tối thiểu theo thay đổi nghiêm trọng nhất.
    """
    if any(change.classification == "BREAKING" for change in changes):
        return "major"
    if any(
        change.kind in {"ADD", "TYPE", "REQUIRED", "ENUM", "CLASSIFICATION"}
        for change in changes
    ):
        return "minor"
    return "patch"


def contract_gate(base: Contract, proposed: Contract, migration: Migration | None,
                  trusted_approvals: list[Approval], ownership: Ownership,
                  rows: list[dict[str, object]]) -> CiResult:
    """Kiểm tra tương thích hợp đồng ODCS theo thứ tự quyết định trong docs/CONTRACT_RULES.md."""
    if (not valid_contract(base) or not valid_contract(proposed)
            or base.document["id"] != proposed.document["id"]):
        return CiResult("BLOCK", "INVALID_CONTRACT")

    changes = classify_changes(base, proposed)
    bump = required_bump(changes)
    base_v = version(base)
    prop_v = version(proposed)
    major_bumped = prop_v[0] > base_v[0]

    if bump == "major" and not major_bumped:
        return CiResult("BLOCK", "BREAKING_REQUIRES_MAJOR", "SKIPPED", changes)

    if prop_v <= base_v:
        return CiResult("BLOCK", "VERSION_BUMP_TOO_SMALL", "SKIPPED", changes)
    if bump == "minor" and not (major_bumped or (prop_v[0] == base_v[0] and prop_v[1] > base_v[1])):
        return CiResult("BLOCK", "VERSION_BUMP_TOO_SMALL", "SKIPPED", changes)

    if major_bumped:
        to_version = proposed.document["version"]
        approved = {
            item.consumer_id
            for item in trusted_approvals
            if item.to_version == to_version and item.candidate_sha256 == proposed.sha256
        }
        if not ownership.required_consumers <= approved:
            return CiResult("BLOCK", "MISSING_CONSUMER_APPROVAL", "SKIPPED", changes)
        if not migration_matches(base, proposed, migration):
            return CiResult("BLOCK", "MIGRATION_MISMATCH", "SKIPPED", changes)

    valid_rows = fixture_valid(proposed, rows, migration if major_bumped else None)
    if not valid_rows:
        return CiResult("BLOCK", "FIXTURE_FAILED", "FAIL", changes)
    return CiResult(
        "PASS",
        "MIGRATION_VERIFIED" if major_bumped else "COMPATIBLE_CHANGE",
        "PASS",
        changes,
    )

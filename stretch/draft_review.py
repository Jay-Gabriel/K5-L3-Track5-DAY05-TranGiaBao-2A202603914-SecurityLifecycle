from lib.contracts import contract_columns, contract_primary_key, enum
from lib.types import Contract


def review(document: dict, orders: Contract, customers: Contract) -> list[str]:
    """Đối chiếu document ODCS dự thảo với hợp đồng orders và customers chuẩn."""
    draft_contract = Contract(document, "")
    draft_cols = contract_columns(draft_contract)
    orders_cols = contract_columns(orders)
    customers_cols = contract_columns(customers)

    issues: list[str] = []

    phone_col = draft_cols.get("phone", {})
    if phone_col.get("classification") != customers_cols["phone"].get("classification"):
        issues.append("PHONE_CLASSIFICATION")

    amount_col = draft_cols.get("amount_vnd", {})
    if bool(amount_col.get("required", False)) != bool(orders_cols["amount_vnd"].get("required", False)):
        issues.append("AMOUNT_REQUIRED")

    status_col = draft_cols.get("status", {})
    draft_enum = enum(status_col)
    orders_enum = enum(orders_cols["status"])
    if draft_enum is None or orders_enum is None or set(draft_enum) != set(orders_enum):
        issues.append("STATUS_ENUM")

    if contract_primary_key(draft_contract) != contract_primary_key(orders):
        issues.append("PRIMARY_KEY")

    return issues

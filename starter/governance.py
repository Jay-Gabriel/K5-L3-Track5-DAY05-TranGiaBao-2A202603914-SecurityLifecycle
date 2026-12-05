import re

from lib.types import (AccessRequest, Classification, Decision, GatewayConnection,
                       PiiSpan, PiiType, Principal)
from lib.vn_codes import PROVINCE_CODES

# Mẫu email cấp sẵn. Mẫu điện thoại và CCCD viết theo bảng trong docs/POLICY.md.
_EMAIL = r"[A-Za-z0-9!#$%&'*+/=?^_\x60{|}~-]+(?:\.[A-Za-z0-9!#$%&'*+/=?^_\x60{|}~-]+)*@[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)*\.[A-Za-z]{2,63}"
_PHONE = r"(?:\+84|0)[ .-]?[35789](?:[ .-]?[0-9]){8}"
_NATIONAL_ID = r"[0-9]{12}"

_EMAIL_RE = re.compile(rf"^{_EMAIL}$")
_PHONE_RE = re.compile(rf"^{_PHONE}$")
_NATIONAL_ID_RE = re.compile(rf"^{_NATIONAL_ID}$")

_SPAN_RE = re.compile(
    rf"(?P<EMAIL>(?<![A-Za-z0-9_.@]){_EMAIL}(?![A-Za-z0-9_@-]))"
    rf"|(?P<NATIONAL_ID>(?<![A-Za-z0-9_.-]){_NATIONAL_ID}(?![A-Za-z0-9_]|[ .-][0-9]))"
    rf"|(?P<PHONE>(?<![A-Za-z0-9_.+-]){_PHONE}(?![A-Za-z0-9_]|[ .-][0-9]))"
)

# Câu lệnh cố định của PEP. Tham số duy nhất là vùng lấy từ Decision.
_QUERY = ("SELECT order_id, region, order_status, amount_vnd, masked_email, delivery_note "
          "FROM serving.orders_agent WHERE region = ? ORDER BY order_id")


def detect_pii(value: str | None) -> PiiType | None:
    """Nhận một giá trị chuỗi hoặc None.
    Trả EMAIL, PHONE, NATIONAL_ID khi toàn giá trị khớp, ngược lại trả None.
    """
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    if _EMAIL_RE.fullmatch(text):
        return "EMAIL"
    if _NATIONAL_ID_RE.fullmatch(text) and text[:3] in PROVINCE_CODES:
        return "NATIONAL_ID"
    if _PHONE_RE.fullmatch(text):
        return "PHONE"
    return None


def find_pii_spans(text: str) -> list[PiiSpan]:
    """Nhận văn bản tự do, ví dụ ghi chú giao hàng.
    Trả danh sách PiiSpan theo thứ tự vị trí, offset đầu bao gồm và cuối loại trừ.
    """
    if not text:
        return []
    spans: list[PiiSpan] = []
    for match in _SPAN_RE.finditer(text):
        kind = match.lastgroup
        if kind == "NATIONAL_ID":
            if match.group(0)[:3] not in PROVINCE_CODES:
                continue
            spans.append(PiiSpan(match.start(), match.end(), "NATIONAL_ID"))
        elif kind == "EMAIL":
            spans.append(PiiSpan(match.start(), match.end(), "EMAIL"))
        elif kind == "PHONE":
            spans.append(PiiSpan(match.start(), match.end(), "PHONE"))
    return spans


def classify_columns(samples: dict[str, list[str | None]],
                     threshold: float = 0.8) -> dict[str, Classification]:
    """Nhận ánh xạ tên cột sang danh sách mẫu và ngưỡng từ 0 đến 1.
    Trả ánh xạ tên cột sang nhãn Classification.
    """
    result: dict[str, Classification] = {}
    for column, values in samples.items():
        usable = [v for v in values if isinstance(v, str) and v.strip()]
        if not usable:
            result[column] = "restricted"
            continue
        hits = sum(detect_pii(v) is not None for v in usable)
        result[column] = "restricted" if (hits / len(usable)) >= threshold else "internal"
    return result


def decide(principal: Principal | None, request: AccessRequest) -> Decision:
    """Nhận principal từ registry hoặc None và một AccessRequest.
    Trả Decision gồm allow, mã nguyên nhân và vùng tin cậy khi cho phép.
    """
    if principal is None or principal.principal_id != request.principal_id:
        return Decision(False, "UNKNOWN_PRINCIPAL", None)
    if principal.role != "agent":
        return Decision(False, "ROLE_DENIED", None)
    if request.action != "read":
        return Decision(False, "ACTION_DENIED", None)
    if request.resource != "orders_agent":
        return Decision(False, "RESOURCE_DENIED", None)
    if not principal.region or not request.region or request.region != principal.region:
        return Decision(False, "REGION_DENIED", None)
    return Decision(True, "ALLOW_REGION", principal.region)


def read_orders(con: GatewayConnection, decision: Decision) -> list[dict]:
    """Nhận kết nối gateway và Decision từ PDP.
    Trả hàng của view agent dưới dạng danh sách dict.
    Deny hoặc không có vùng trả danh sách rỗng và không thực thi SQL.
    """
    if not decision.allow or not decision.region:
        return []
    cursor = con.execute(_QUERY, [decision.region])
    columns = [field[0] for field in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]

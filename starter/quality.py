from lib.types import BatchAction, RuleResult, RuleSpec

_ACTION_SEVERITY: dict[BatchAction, int] = {
    "PASS": 0,
    "WARN": 1,
    "QUARANTINE": 2,
    "HOLD": 3,
}


def summarize_rule(rule: RuleSpec, eligible_count: int, bad_ids: list[str]) -> RuleResult:
    """Nhận đặc tả rule, số đơn vị đủ điều kiện và danh sách ID lỗi có thể lặp.
    Trả RuleResult có ID chuẩn hóa, tỷ lệ đạt, outcome, severity và action.
    Mẫu số 0 cho NO_DATA và tỷ lệ None. Báo lỗi nếu số ID lỗi phân biệt vượt mẫu số.
    """
    unique_bad = sorted(set(bad_ids))
    if eligible_count < 0 or len(unique_bad) > eligible_count:
        raise ValueError(
            f"Số ID lỗi ({len(unique_bad)}) không hợp lệ so với mẫu số ({eligible_count})"
        )
    if eligible_count == 0:
        action: BatchAction = "WARN" if rule.severity == "WARN" else "HOLD"
        return RuleResult(
            rule_id=rule.rule_id,
            eligible_count=0,
            bad_ids=unique_bad,
            pass_rate=None,
            outcome="NO_DATA",
            severity=rule.severity,
            action=action,
        )
    good = eligible_count - len(unique_bad)
    pass_rate = good / eligible_count
    passed = good * 100 >= rule.threshold * eligible_count
    outcome = "PASS" if passed else "FAIL"
    action = "PASS" if passed else rule.action
    return RuleResult(
        rule_id=rule.rule_id,
        eligible_count=eligible_count,
        bad_ids=unique_bad,
        pass_rate=pass_rate,
        outcome=outcome,
        severity=rule.severity,
        action=action,
    )


def decide_action(results: list[RuleResult]) -> BatchAction:
    """Nhận danh sách RuleResult của cùng lô.
    Trả BatchAction nghiêm trọng nhất theo thứ tự PASS < WARN < QUARANTINE < HOLD.
    Danh sách rỗng trả PASS.
    """
    if not results:
        return "PASS"
    return max((r.action for r in results), key=lambda a: _ACTION_SEVERITY[a])

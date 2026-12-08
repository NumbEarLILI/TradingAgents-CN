"""把公开费率表收成申购、赎回和运作费用。缺失保持为空，不补 0，也不补 1.5%。"""

import re
from typing import Any, Dict, List, Optional, Tuple

from app.services.otc_fund.parse import is_missing, parse_fee_value, parse_rate

_HOLDING = re.compile(r"\d\s*(天|日)")


def is_short_hold(condition: str) -> bool:
    text = re.sub(r"\s+", "", condition or "")
    if not text:
        return False
    if any(token in text for token in ("大于等于7", ">=7", "≥7", "不少于7", "满7天", "7天及以上", "7日及以上")):
        return False
    if re.search(r"7(?:\.0+)?天<=", text):
        return False
    if re.search(r"(小于|少于|低于|不满|<|＜)\s*7", text):
        return True
    if re.search(r"0(?:\.0+)?天[<＜].{0,16}7", text):
        return True
    return False


def _yuan(number: str, unit: Optional[str]) -> float:
    value = float(number)
    if unit == "亿":
        return value * 100_000_000
    if unit == "万":
        return value * 10_000
    return value


def amount_ceiling(text: Any) -> Optional[float]:
    """金额分档的上限（元）。没有上限时返回 inf。持有期限或空条件返回 None。"""
    if is_missing(text):
        return None
    compact = re.sub(r"\s+", "", str(text))
    if compact in {"-", "--", "---"}:
        return None
    if _HOLDING.search(compact) or "持有" in compact:
        return None
    uppers = [
        _yuan(match.group(1), match.group(2))
        for match in re.finditer(r"(?:小于|少于|低于|＜|<)(\d+(?:\.\d+)?)(亿|万)?", compact)
    ]
    if uppers:
        return min(uppers)
    if any(token in compact for token in ("大于等于", ">=", "≥", "以上", "及以上")):
        return float("inf")
    return None


def _condition(row: Dict[str, Any]) -> str:
    for key in ("适用期限", "适用金额", "条件或名称", "持有期限", "费用类别", "费用类型"):
        if key in row and not is_missing(row.get(key)):
            return str(row.get(key)).strip()
    return ""


def _rate_cell(row: Dict[str, Any]) -> Tuple[Optional[float], Optional[str], str]:
    for key in ("原费率", "费率", "申购费率", "赎回费率", "费用"):
        if key not in row or is_missing(row.get(key)):
            continue
        rate, flat = parse_fee_value(row.get(key))
        return rate, flat, str(row.get(key)).strip()
    return None, None, ""


def _tier(condition: str, rate: Optional[float], flat: Optional[str], rate_text: str) -> Dict[str, Any]:
    label = condition
    if label in {"", "-", "--", "---"}:
        label = "适用金额不限" if not _HOLDING.search(condition or "") else condition
    return {
        "condition": label or "未注明条件",
        "rate": rate,
        "rate_text": None if rate is None else (rate_text or f"{rate * 100:.2f}%"),
        "flat_text": flat,
        "short_hold": is_short_hold(condition),
    }


def _operating_kind(text: str) -> Optional[str]:
    if "销售服务" in text:
        return "sales_service_fee_rate"
    if "托管" in text:
        return "custody_fee_rate"
    if "管理" in text:
        return "management_fee_rate"
    return None


def min_purchase_from_tables(tables: Dict[str, Any]) -> Optional[float]:
    """从申购金额表读取申购起点。定投起点不算申购起点。"""
    from app.services.otc_fund.parse import extract_float

    rows = []
    if isinstance(tables, dict):
        rows = tables.get("申购与赎回金额") or []
    for row in rows:
        if not isinstance(row, dict):
            continue
        cells = [str(value) for value in row.values() if not is_missing(value)]
        blob = "".join(cells)
        if not any(token in blob for token in ("申购起点", "首次购买", "最低申购", "起购金额")):
            continue
        if "定投" in blob and "申购" not in blob:
            continue
        for cell in cells:
            if any(token in cell for token in ("申购起点", "首次购买", "最低申购", "起购金额", "定投")):
                continue
            amount = extract_float(cell)
            if amount is not None and amount > 0:
                return amount
    return None


def _consume_table(name: str, rows: List[Dict[str, Any]], picture: Dict[str, Any]) -> None:
    if "金额" in name and "费率" not in name:
        return
    purchase = "申购" in name and "赎回" not in name
    redeem = "赎回" in name
    operating = "运作" in name or (not purchase and not redeem)
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        condition = _condition(row)
        blob = condition + "".join(str(value) for value in row.values())
        kind = _operating_kind(blob)
        rate, flat, rate_text = _rate_cell(row)
        if operating or (kind and not purchase and not redeem):
            if kind and rate is not None and picture.get(kind) is None:
                picture[kind] = rate
            continue
        if rate is None and flat is None:
            continue
        tier = _tier(condition, rate, flat, rate_text)
        if redeem or is_short_hold(condition) or _HOLDING.search(condition):
            picture["redeem_fee_tiers"].append(tier)
        elif purchase:
            picture["purchase_fee_tiers"].append(tier)


def _apply_rule_rows(rows: List[Dict[str, Any]], picture: Dict[str, Any]) -> None:
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        kind = str(row.get("费用类型") or "")
        condition = str(row.get("条件或名称") or _condition(row))
        rate, flat = parse_fee_value(row.get("费用"))
        operating = _operating_kind(condition) or _operating_kind(kind)
        if "其他" in kind or operating:
            if operating and rate is not None and picture.get(operating) is None:
                picture[operating] = rate
            continue
        if rate is None and flat is None:
            continue
        text = "" if is_missing(row.get("费用")) else str(row.get("费用")).strip()
        tier = _tier(condition, rate, flat, text if "%" in text else "")
        if "卖出" in kind or "赎回" in kind or is_short_hold(condition):
            picture["redeem_fee_tiers"].append(tier)
        elif "买入" in kind or "申购" in kind:
            picture["purchase_fee_tiers"].append(tier)


def _select_purchase(picture: Dict[str, Any]) -> None:
    tiers = [tier for tier in picture["purchase_fee_tiers"] if tier.get("rate") is not None or tier.get("flat_text")]
    picture["purchase_fee_tiers"] = tiers
    rated = []
    for tier in tiers:
        if tier.get("rate") is None:
            continue
        ceiling = amount_ceiling(tier.get("condition"))
        rated.append((float("inf") if ceiling is None else float(ceiling), float(tier["rate"])))
    if not rated:
        return
    distinct = {round(rate, 6) for _ceiling, rate in rated}
    finite = [item for item in rated if item[0] != float("inf")]
    if len(distinct) == 1 and not finite:
        picture["fee_rate"] = rated[0][1]
        picture["fee_rate_origin"] = "published"
        return
    if finite:
        ordered = sorted(rated, key=lambda item: item[0])
        picture["fee_tiers"] = [{"max_amount": ceiling, "rate": rate} for ceiling, rate in ordered]
        picture["fee_rate"] = ordered[0][1]
        picture["fee_rate_origin"] = "published"


def _select_redeem(picture: Dict[str, Any]) -> None:
    tiers = picture["redeem_fee_tiers"]
    rated = [tier for tier in tiers if tier.get("rate") is not None]
    penalties = [tier for tier in rated if tier.get("short_hold")]
    standard = [tier for tier in rated if not tier.get("short_hold")]
    if len(standard) == 1:
        picture["redeem_fee_rate"] = float(standard[0]["rate"])
        picture["redeem_fee_basis"] = "持有满7天的公布费率" if penalties else None


def _fill_from_profile(profile: Dict[str, Any], picture: Dict[str, Any]) -> None:
    if picture.get("fee_rate") is None:
        for key in ("fee_rate", "max_purchase_fee_rate"):
            rate = parse_rate(profile.get(key))
            if rate is not None:
                picture["fee_rate"] = rate
                picture["fee_rate_origin"] = "published"
                if not picture["purchase_fee_tiers"]:
                    picture["purchase_fee_tiers"] = [_tier("档案记载的最高申购费率" if key.startswith("max") else "申购费率", rate, None, str(profile.get(key)))]
                break
    if picture.get("redeem_fee_rate") is None and not picture["redeem_fee_tiers"]:
        rate = parse_rate(profile.get("redeem_fee_rate"))
        if rate is not None:
            picture["redeem_fee_rate"] = rate
    max_redeem = parse_rate(profile.get("max_redeem_fee_rate"))
    if max_redeem is not None:
        picture["max_redeem_fee_rate"] = max_redeem
    for key in ("management_fee_rate", "custody_fee_rate", "sales_service_fee_rate"):
        if picture.get(key) is None:
            rate = parse_rate(profile.get(key))
            if rate is not None:
                picture[key] = rate


def _gaps(picture: Dict[str, Any]) -> List[str]:
    gaps = []
    if picture.get("fee_rate") is None:
        if picture.get("purchase_fee_tiers"):
            gaps.append("申购分档无法对应到申购金额，估算不会把这些文字当成已经确定的费率")
        else:
            gaps.append("申购费率未公布")
    if picture.get("redeem_fee_rate") is None and not picture.get("redeem_fee_tiers"):
        gaps.append("赎回费率未公布")
    if picture.get("management_fee_rate") is None:
        gaps.append("管理费未公布")
    if picture.get("custody_fee_rate") is None:
        gaps.append("托管费未公布")
    if picture.get("sales_service_fee_rate") is None:
        gaps.append("销售服务费未公布")
    return gaps


def interpret_fees(profile: Dict[str, Any], payload: Dict[str, Any]) -> Dict[str, Any]:
    picture: Dict[str, Any] = {
        "fee_rate": None,
        "fee_rate_origin": None,
        "fee_tiers": None,
        "purchase_fee_tiers": [],
        "redeem_fee_rate": None,
        "redeem_fee_basis": None,
        "redeem_fee_tiers": [],
        "management_fee_rate": None,
        "custody_fee_rate": None,
        "sales_service_fee_rate": None,
        "max_redeem_fee_rate": None,
        "fee_gaps": [],
    }
    tables = payload.get("fee_tables") or {}
    if isinstance(tables, dict):
        for name, rows in tables.items():
            _consume_table(str(name), rows or [], picture)
    if payload.get("fee_rule_rows"):
        _apply_rule_rows(payload.get("fee_rule_rows") or [], picture)
    _select_purchase(picture)
    _select_redeem(picture)
    _fill_from_profile(profile, picture)
    picture["fee_gaps"] = _gaps(picture)
    picture["min_purchase_amount"] = min_purchase_from_tables(payload.get("fee_tables") or {})
    return picture

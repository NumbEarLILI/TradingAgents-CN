"""把 AKShare 或录制下来的行情记录归一成 FundQuote。"""

import math
import re
from typing import Any, Dict, Iterable, Optional

from app.services.otc_fund.errors import OtcFundError
from app.services.otc_fund.models import FundQuote

_ITEM_ALIASES = {
    "基金代码": "code",
    "基金名称": "name",
    "基金简称": "name",
    "基金类型": "fund_type",
    "交易状态": "status",
    "申购状态": "purchase_status",
    "赎回状态": "redeem_status",
    "最新净值": "nav",
    "单位净值": "nav",
    "最新净值日期": "nav_date",
    "净值日期": "nav_date",
    "累计净值": "accumulated_nav",
    "申购费率": "fee_rate",
    "最低申购金额": "min_purchase_amount",
    "起购金额": "min_purchase_amount",
    "赎回费率": "redeem_fee_rate",
}

_MISSING = {"", "-", "--", "none", "nan", "null"}


def _is_missing(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    return str(value).strip().lower() in _MISSING


def _extract_float(value: Any) -> Optional[float]:
    if _is_missing(value):
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    match = re.search(r"-?\d+(?:\.\d+)?", str(value).replace(",", ""))
    if not match:
        return None
    return float(match.group(0))


def parse_rate(value: Any) -> Optional[float]:
    """把 1.50%、1.5 或 0.015 收成小数费率。"""
    if _is_missing(value):
        return None
    text = str(value).strip()
    number = _extract_float(text)
    if number is None:
        return None
    if "%" in text or number > 0.2:
        return round(number / 100.0, 6)
    return number


def parse_purchase_status(raw: Optional[str]) -> str:
    text = str(raw or "")
    if any(token in text for token in ("暂停申购", "停止申购", "封闭", "基金终止", "认购期")):
        return "paused"
    if "暂停" in text and "申购" in text:
        return "paused"
    if any(token in text for token in ("开放申购", "正常申购")):
        return "open"
    if "申购" in text and "暂停" not in text and "停止" not in text:
        return "open"
    return "unknown"


def parse_redeem_status(raw: Optional[str]) -> str:
    text = str(raw or "")
    if any(token in text for token in ("暂停赎回", "停止赎回", "封闭")):
        return "paused"
    if "赎回" in text and "暂停" not in text and "停止" not in text:
        return "open"
    return "unknown"


def _normalize_date(value: Any) -> Optional[str]:
    if _is_missing(value):
        return None
    text = str(value).strip()
    if len(text) >= 10 and text[4] in "-/":
        return text[:10].replace("/", "-")
    digits = "".join(ch for ch in text if ch.isdigit())
    if len(digits) >= 8:
        return f"{digits[:4]}-{digits[4:6]}-{digits[6:8]}"
    return text or None


def _rows_to_map(rows: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    mapped: Dict[str, Any] = {}
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        if "item" in row and "value" in row:
            alias = _ITEM_ALIASES.get(str(row["item"]).strip(), str(row["item"]).strip())
            mapped[alias] = row["value"]
            continue
        for key, value in row.items():
            alias = _ITEM_ALIASES.get(str(key).strip())
            if alias and alias not in mapped:
                mapped[alias] = value
    return mapped


def _latest_nav(rows: Iterable[Dict[str, Any]]) -> tuple[Optional[float], Optional[str]]:
    latest_nav = None
    latest_date = None
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        nav = None
        for key in ("单位净值", "nav", "最新净值"):
            if key in row:
                nav = _extract_float(row.get(key))
                break
        if nav is None or nav <= 0:
            continue
        nav_date = None
        for key in ("净值日期", "date", "日期"):
            if key in row:
                nav_date = _normalize_date(row.get(key))
                break
        latest_nav = nav
        latest_date = nav_date
    return latest_nav, latest_date


def normalize_fund_payload(code: str, payload: Dict[str, Any], *, source: str = "akshare") -> FundQuote:
    """把录制的或在线的行情记录收成 FundQuote。净值序列优先于基础信息里的最新净值。"""
    basic = _rows_to_map(payload.get("basic_rows") or [])
    series_nav, series_date = _latest_nav(payload.get("nav_rows") or [])

    nav = series_nav if series_nav is not None else _extract_float(basic.get("nav"))
    nav_date = series_date or _normalize_date(basic.get("nav_date"))
    status_raw = basic.get("purchase_status")
    if _is_missing(status_raw):
        status_raw = basic.get("status")
    status_text = None if _is_missing(status_raw) else str(status_raw).strip()
    redeem_raw = basic.get("redeem_status")
    if _is_missing(redeem_raw):
        redeem_raw = status_text

    name = basic.get("name")
    if _is_missing(name):
        name = f"场外基金{code}"
    fund_type = basic.get("fund_type")
    if _is_missing(fund_type):
        fund_type = None

    if nav is None and not basic:
        raise OtcFundError(f"没有可用的场外基金行情: {code}")

    return FundQuote(
        code=code,
        name=str(name).strip(),
        fund_type=None if fund_type is None else str(fund_type).strip(),
        nav=nav,
        nav_date=nav_date,
        accumulated_nav=_extract_float(basic.get("accumulated_nav")),
        purchase_status=parse_purchase_status(status_text),
        purchase_status_raw=status_text,
        redeem_status=parse_redeem_status(None if _is_missing(redeem_raw) else str(redeem_raw)),
        min_purchase_amount=_extract_float(basic.get("min_purchase_amount")) or 1.0,
        fee_rate=parse_rate(basic.get("fee_rate")),
        redeem_fee_rate=parse_rate(basic.get("redeem_fee_rate")),
        source=source,
    )


class StaticResearchProvider:
    """测试和干跑使用的固定行情。"""

    def __init__(self, quotes: Dict[str, FundQuote]):
        self.quotes = quotes

    def get_quote(self, code: str) -> FundQuote:
        if code not in self.quotes:
            raise OtcFundError(f"未找到场外基金 {code}")
        return self.quotes[code]


class PayloadResearchProvider:
    """用录制的 JSON 作为行情，不访问网络。"""

    def __init__(self, payloads: Dict[str, Dict[str, Any]], source: str = "fixture"):
        self.payloads = payloads
        self.source = source

    def get_quote(self, code: str) -> FundQuote:
        payload = self.payloads.get(code)
        if payload is None:
            raise OtcFundError(f"未找到场外基金 {code} 的录制行情")
        return normalize_fund_payload(code, payload, source=self.source)

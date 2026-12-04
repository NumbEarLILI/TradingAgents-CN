"""通过项目已依赖的 AKShare 读取场外基金公开资料。

使用的是 AKShare 文档中的基金接口，不登录天天基金，也不保存会话。
某一个接口失败时保留已经取到的部分，并在 payload["errors"] 里留下原因。
"""

import re
from typing import Any, Dict, List, Optional

from app.services.otc_fund.errors import OtcFundError
from app.services.otc_fund.research import normalize_fund_payload

_FEE_HINTS = ("申购费率", "赎回费率", "运作费用")


def _frame_records(frame: Any) -> List[Dict[str, Any]]:
    if frame is None:
        return []
    if hasattr(frame, "to_dict"):
        records = frame.to_dict(orient="records")
        return [dict(row) for row in records]
    if isinstance(frame, list):
        return [dict(row) for row in frame if isinstance(row, dict)]
    return []


def _clip(exc: BaseException) -> str:
    return str(exc).replace("\n", " ")[:180]


def _call(ak: Any, name: str, errors: List[str], label: str, **kwargs: Any) -> List[Dict[str, Any]]:
    fn = getattr(ak, name, None)
    if fn is None:
        errors.append(f"{label}: 当前 akshare 没有 {name}")
        return []
    try:
        return _frame_records(fn(**kwargs))
    except Exception as exc:  # noqa: BLE001 - 单个公开接口失败时继续用其余资料
        errors.append(f"{label}: {_clip(exc)}")
        return []


def _wanted_fee_indicator(name: str) -> bool:
    if "认购" in name and "申购" not in name:
        return False
    return any(token in name for token in _FEE_HINTS)


def _fee_indicators(ak: Any, code: str, errors: List[str]) -> List[str]:
    fn = getattr(ak, "fund_fee_em", None)
    if fn is None:
        errors.append("fund_fee_em: 当前 akshare 没有 fund_fee_em")
        return []
    discovered: Optional[List[str]] = None
    try:
        fn(symbol=code, indicator="__not_a_fee_column__")
    except Exception as exc:  # noqa: BLE001 - 用错误信息里的栏目列表避免猜错表名
        message = str(exc)
        if "可选" in message:
            tail = message.split("：")[-1]
            discovered = [part.strip() for part in re.split(r"[、,，]", tail) if part.strip()]
        else:
            errors.append(f"fund_fee_em: {_clip(exc)}")
    names = discovered if discovered is not None else [
        "运作费用",
        "申购费率",
        "申购费率（前端）",
        "申购费率（后端）",
        "赎回费率",
        "赎回费率（前端）",
        "赎回费率（后端）",
    ]
    return [name for name in names if _wanted_fee_indicator(name)]


def _load_fee_tables(ak: Any, code: str, errors: List[str]) -> Dict[str, List[Dict[str, Any]]]:
    tables: Dict[str, List[Dict[str, Any]]] = {}
    for name in _fee_indicators(ak, code, errors):
        rows = _call(ak, "fund_fee_em", errors, f"fund_fee_em[{name}]", symbol=code, indicator=name)
        if rows:
            tables[name] = rows
    return tables


def _quarter_end(text: str) -> Optional[str]:
    matched = re.search(r"(\d{4})\s*年\s*([1-4])\s*季度", text or "")
    if not matched:
        return None
    month_day = {"1": "0331", "2": "0630", "3": "0930", "4": "1231"}[matched.group(2)]
    return f"{matched.group(1)}{month_day}"


def _latest_quarter(rows: List[Dict[str, Any]]) -> Optional[str]:
    found = []
    for row in rows:
        token = _quarter_end(str(row.get("季度") or row.get("报告期") or ""))
        if token:
            found.append(token)
    if not found:
        return None
    return max(found)


def fetch_akshare_fund_payload(code: str, ak: Any = None) -> Dict[str, Any]:
    if ak is None:
        try:
            import akshare as imported
        except ImportError as exc:
            raise OtcFundError("未安装 akshare，无法查询场外基金行情") from exc
        ak = imported

    payload: Dict[str, Any] = {
        "basic_rows": [],
        "overview_rows": [],
        "nav_rows": [],
        "accumulated_nav_rows": [],
        "fee_tables": {},
        "fee_rule_rows": [],
        "holding_rows": [],
        "allocation_rows": [],
        "industry_rows": [],
        "peer_rows": [],
        "errors": [],
    }
    errors: List[str] = payload["errors"]
    payload["basic_rows"] = _call(
        ak, "fund_individual_basic_info_xq", errors, "fund_individual_basic_info_xq", symbol=code,
    )
    payload["overview_rows"] = _call(ak, "fund_overview_em", errors, "fund_overview_em", symbol=code)
    payload["nav_rows"] = _call(
        ak, "fund_open_fund_info_em", errors, "fund_open_fund_info_em[单位净值走势]",
        symbol=code, indicator="单位净值走势",
    )
    payload["accumulated_nav_rows"] = _call(
        ak, "fund_open_fund_info_em", errors, "fund_open_fund_info_em[累计净值走势]",
        symbol=code, indicator="累计净值走势",
    )
    payload["fee_tables"] = _load_fee_tables(ak, code, errors)
    if not payload["fee_tables"]:
        payload["fee_rule_rows"] = _call(
            ak, "fund_individual_detail_info_xq", errors, "fund_individual_detail_info_xq", symbol=code,
        )
    payload["holding_rows"] = _call(
        ak, "fund_portfolio_hold_em", errors, "fund_portfolio_hold_em", symbol=code, date="",
    )
    quarter = _latest_quarter(payload["holding_rows"])
    if quarter:
        payload["allocation_as_of"] = f"{quarter[0:4]}-{quarter[4:6]}-{quarter[6:8]}"
        payload["allocation_rows"] = _call(
            ak, "fund_individual_detail_hold_xq", errors, "fund_individual_detail_hold_xq",
            symbol=code, date=quarter,
        )
        payload["industry_rows"] = _call(
            ak, "fund_portfolio_industry_allocation_em", errors, "fund_portfolio_industry_allocation_em",
            symbol=code, date=quarter[0:4],
        )
    payload["peer_rows"] = _call(
        ak, "fund_individual_achievement_xq", errors, "fund_individual_achievement_xq", symbol=code,
    )

    if not any(payload[key] for key in ("basic_rows", "overview_rows", "nav_rows", "accumulated_nav_rows")):
        detail = "; ".join(errors) or "空结果"
        raise OtcFundError(f"无法从 AKShare 获取 {code} 的场外基金行情: {detail}")
    return payload


class AkshareResearchProvider:
    source = "akshare"

    def get_quote(self, code: str):
        payload = fetch_akshare_fund_payload(code)
        return normalize_fund_payload(code, payload, source=self.source)

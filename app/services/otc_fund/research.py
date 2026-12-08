"""把 AKShare 或录制下来的行情记录归一成 FundQuote。"""

import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

from app.services.otc_fund.errors import OtcFundError
from app.services.otc_fund.fees import interpret_fees
from app.services.otc_fund.models import FundQuote
from app.services.otc_fund.parse import extract_float, is_missing, normalize_date, percent_points
from app.services.otc_fund.performance import compute_performance, downsample_nav

_ITEM_ALIASES = {
    "基金代码": "code",
    "基金名称": "name",
    "基金简称": "name",
    "基金全称": "full_name",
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
    "最高申购费率": "max_purchase_fee_rate",
    "最低申购金额": "min_purchase_amount",
    "起购金额": "min_purchase_amount",
    "赎回费率": "redeem_fee_rate",
    "最高赎回费率": "max_redeem_fee_rate",
    "基金经理": "manager",
    "基金经理人": "manager",
    "基金公司": "company",
    "基金管理人": "company",
    "托管银行": "custodian",
    "基金托管人": "custodian",
    "成立时间": "inception_date",
    "成立日期": "inception_date",
    "成立日期/规模": "inception_date",
    "最新规模": "aum",
    "资产规模": "aum",
    "净资产规模": "aum",
    "业绩比较基准": "benchmark",
    "跟踪标的": "tracking_target",
    "风险等级": "risk_level",
    "风险收益特征": "risk_profile",
    "投资目标": "investment_objective",
    "投资策略": "investment_strategy",
    "基金评级": "rating",
    "评级机构": "rating_agency",
    "份额规模": "share_scale",
    "成立来分红": "dividend_since_inception",
    "发行日期": "issue_date",
    "管理费率": "management_fee_rate",
    "托管费率": "custody_fee_rate",
    "销售服务费率": "sales_service_fee_rate",
}

_PEER_PERIODS = ("近1周", "近1月", "近3月", "近6月", "近1年", "近3年", "近5年", "今年来", "今年以来", "成立以来")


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


def detect_share_class(*texts: Any) -> Optional[str]:
    """只从名称判断 A/C。档案里的「前端」不能当成 A 类，008888 就是 C 类但仍标着前端。"""
    for value in texts:
        if is_missing(value):
            continue
        compact = re.sub(r"\s+", "", str(value))
        matched = re.search(r"[\u4e00-\u9fff]([AC])$", compact)
        if matched:
            return matched.group(1)
        if "C类" in compact:
            return "C"
        if "A类" in compact or "前收费" in compact:
            return "A"
    return None


def _text(value: Any) -> Optional[str]:
    if is_missing(value):
        return None
    text = re.sub(r"\s+", " ", str(value)).strip()
    return text or None


def _rows(value: Any) -> List[Dict[str, Any]]:
    if isinstance(value, dict):
        return [value]
    if isinstance(value, list):
        return [row for row in value if isinstance(row, dict)]
    return []


def _rows_to_map(rows: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    mapped: Dict[str, Any] = {}
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        if "item" in row and "value" in row:
            alias = _ITEM_ALIASES.get(str(row["item"]).strip(), str(row["item"]).strip())
            if alias not in mapped or is_missing(mapped[alias]):
                mapped[alias] = row["value"]
            continue
        for key, value in row.items():
            alias = _ITEM_ALIASES.get(str(key).strip())
            if alias and (alias not in mapped or is_missing(mapped[alias])):
                mapped[alias] = value
    return mapped


def _merge_missing(primary: Dict[str, Any], secondary: Dict[str, Any]) -> Dict[str, Any]:
    merged = dict(primary)
    for key, value in secondary.items():
        if key not in merged or is_missing(merged[key]):
            merged[key] = value
    return merged


def _series_map(rows: Iterable[Dict[str, Any]], value_keys: Tuple[str, ...]) -> Dict[str, float]:
    points: Dict[str, float] = {}
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        nav_date = None
        for key in ("净值日期", "日期", "date"):
            if key in row:
                nav_date = normalize_date(row.get(key))
                break
        if not nav_date:
            continue
        value = None
        for key in value_keys:
            if key in row:
                value = extract_float(row.get(key))
                break
        if value is None or value <= 0:
            continue
        points[nav_date] = value
    return points


def _latest_nav(points: Dict[str, float]) -> Tuple[Optional[float], Optional[str]]:
    if not points:
        return None, None
    day = max(points)
    return points[day], day


def _period_rank(text: str) -> Tuple[int, int, int]:
    matched = re.search(r"(\d{4})\s*年\s*([1-4])\s*季度", text or "")
    if matched:
        return int(matched.group(1)), int(matched.group(2)), 0
    day = normalize_date(text)
    if day and len(day) >= 10 and day[4] == "-":
        return int(day[0:4]), int(day[5:7]), int(day[8:10])
    return (0, 0, 0)


def _holdings(rows: Iterable[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    parsed = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        name = _text(row.get("股票名称") or row.get("name"))
        code = _text(row.get("股票代码") or row.get("code"))
        if name is None and code is None:
            continue
        period = _text(row.get("季度") or row.get("报告期")) or ""
        parsed.append({
            "code": code,
            "name": name,
            "weight_pct": percent_points(row.get("占净值比例")),
            "shares": extract_float(row.get("持股数")),
            "market_value": extract_float(row.get("持仓市值")),
            "period": period,
        })
    if not parsed:
        return [], None
    best = max(_period_rank(item["period"]) for item in parsed)
    chosen = [item for item in parsed if _period_rank(item["period"]) == best] if best != (0, 0, 0) else parsed
    chosen.sort(key=lambda item: -(item["weight_pct"] or 0))
    as_of = chosen[0]["period"] or None
    return chosen[:10], as_of


def _allocation(rows: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    items = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        asset = _text(row.get("资产类型") or row.get("资产") or row.get("类别"))
        weight = percent_points(row.get("仓位占比") if "仓位占比" in row else row.get("占净值比例"))
        if asset is None or weight is None:
            continue
        items.append({"asset": asset, "weight_pct": weight})
    return items


def _industry(rows: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    parsed = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        name = _text(row.get("行业类别") or row.get("行业名称"))
        weight = percent_points(row.get("占净值比例"))
        as_of = normalize_date(row.get("截止时间")) or _text(row.get("截止时间")) or ""
        if name is None or weight is None:
            continue
        parsed.append({"name": name, "weight_pct": weight, "as_of": as_of})
    if not parsed:
        return []
    latest = max(item["as_of"] for item in parsed)
    chosen = [item for item in parsed if item["as_of"] == latest and item["weight_pct"] > 0]
    chosen.sort(key=lambda item: -item["weight_pct"])
    return chosen[:8]


def _bond_holdings(rows: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    parsed = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        name = _text(row.get("债券名称") or row.get("name"))
        code = _text(row.get("债券代码") or row.get("code"))
        if name is None and code is None:
            continue
        parsed.append({
            "code": code,
            "name": name,
            "weight_pct": percent_points(row.get("占净值比例")),
            "market_value": extract_float(row.get("持仓市值")),
            "period": _text(row.get("季度") or row.get("报告期")) or "",
        })
    if not parsed:
        return []
    best = max(_period_rank(item["period"]) for item in parsed)
    chosen = [item for item in parsed if _period_rank(item["period"]) == best] if best != (0, 0, 0) else parsed
    chosen.sort(key=lambda item: -(item["weight_pct"] or 0))
    return chosen[:10]


def _dividends(rows: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    items = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        item = {
            "year": _text(row.get("年份")),
            "register_date": normalize_date(row.get("权益登记日")),
            "ex_date": normalize_date(row.get("除息日")),
            "per_share": _text(row.get("每份分红")),
            "pay_date": normalize_date(row.get("分红发放日")),
        }
        if any(item.values()):
            items.append(item)
    return items[:8]


def _published_risk(rows: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    items = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        period = _text(row.get("周期"))
        if period is None:
            continue
        items.append({
            "period": period,
            "volatility_pct": extract_float(row.get("年化波动率")),
            "sharpe": extract_float(row.get("年化夏普比率")),
            "max_drawdown_pct": extract_float(row.get("最大回撤")),
            "peer_return_score": _text(row.get("较同类风险收益比")),
            "peer_risk_score": _text(row.get("较同类抗风险波动")),
        })
    return items


def _profit_probability(rows: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    items = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        period = _text(row.get("持有时长"))
        if period is None:
            continue
        items.append({
            "holding_period": period,
            "profit_probability_pct": extract_float(row.get("盈利概率")),
            "average_return_pct": extract_float(row.get("平均收益")),
        })
    return items


def _peer(rows: Iterable[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    picked: Dict[str, Dict[str, Any]] = {}
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        period = _text(row.get("周期"))
        rank = _text(row.get("周期收益同类排名") or row.get("排名"))
        kind = _text(row.get("业绩类型")) or ""
        if period is None or rank is None or not re.search(r"\d+\s*/\s*\d+", rank):
            continue
        if period not in _PEER_PERIODS:
            continue
        if kind and "阶段" not in kind and period not in ("今年来", "今年以来", "成立以来"):
            continue
        extra = {}
        published_return = extract_float(row.get("本产品区间收益"))
        published_drawdown = extract_float(row.get("本产品最大回撒"))
        if published_drawdown is None:
            published_drawdown = extract_float(row.get("本产品最大回撤"))
        if published_return is not None:
            extra["published_return_pct"] = published_return
        if published_drawdown is not None:
            extra["published_drawdown_pct"] = published_drawdown
        picked.setdefault(period, {"rank": re.sub(r"\s+", "", rank), **extra})
    if not picked:
        return None
    ordered = [{"period": period, **picked[period]} for period in _PEER_PERIODS if period in picked]
    return {"source": "fund_individual_achievement_xq", "rows": ordered}


def _performance_inputs(
    unit: Dict[str, float],
    accumulated: Dict[str, float],
) -> Tuple[List[Tuple[str, float]], str, str, List[Dict[str, Any]]]:
    dates = sorted(set(unit) | set(accumulated))
    series = []
    for day in dates:
        point = {"date": day}
        if day in unit:
            point["nav"] = unit[day]
        if day in accumulated:
            point["accumulated_nav"] = accumulated[day]
        series.append(point)
    if len(accumulated) >= 2:
        values = [(day, accumulated[day]) for day in sorted(accumulated)]
        return values, "累计净值", "收益、回撤和波动按累计净值计算。", series
    values = [(day, unit[day]) for day in sorted(unit)]
    note = "没有足够的累计净值序列，收益按单位净值计算，不含分红。"
    if not values:
        note = "没有净值序列，不能计算区间收益。"
    return values, "单位净值", note, series


def _warnings(payload: Dict[str, Any]) -> List[str]:
    warnings: List[str] = []
    note = _text(payload.get("fixture_note"))
    if note:
        warnings.append(note)
    for item in payload.get("errors") or []:
        text = _text(item)
        if text:
            warnings.append(f"部分公开数据没有取到: {text[:180]}")
    if len(warnings) > 12:
        warnings = warnings[:12]
    return warnings


def normalize_fund_payload(code: str, payload: Dict[str, Any], *, source: str = "akshare") -> FundQuote:
    """把录制的或在线的行情记录收成 FundQuote。净值序列优先于基础信息里的最新净值。"""
    profile = _merge_missing(
        _rows_to_map(_rows(payload.get("basic_rows"))),
        _rows_to_map(_rows(payload.get("overview_rows"))),
    )
    unit = _series_map(payload.get("nav_rows") or [], ("单位净值", "nav", "最新净值"))
    accumulated = _series_map(payload.get("accumulated_nav_rows") or [], ("累计净值", "accumulated_nav"))
    series_nav, series_date = _latest_nav(unit)
    series_acc, _series_acc_date = _latest_nav(accumulated)

    nav = series_nav if series_nav is not None else extract_float(profile.get("nav"))
    nav_date = series_date or normalize_date(profile.get("nav_date"))
    status_raw = profile.get("purchase_status")
    if is_missing(status_raw):
        status_raw = profile.get("status")
    status_text = None if is_missing(status_raw) else str(status_raw).strip()
    redeem_raw = profile.get("redeem_status")
    if is_missing(redeem_raw):
        redeem_raw = status_text

    name = profile.get("name")
    if is_missing(name):
        name = f"场外基金{code}"
    fund_type = _text(profile.get("fund_type"))
    full_name = _text(profile.get("full_name"))

    if nav is None and not profile and not unit and not accumulated:
        raise OtcFundError(f"没有可用的场外基金行情: {code}")

    fees = interpret_fees(profile, payload)
    values, basis, basis_note, nav_series = _performance_inputs(unit, accumulated)
    performance = compute_performance(
        values,
        inception_date=normalize_date(profile.get("inception_date")),
        nav_basis=basis,
        nav_basis_note=basis_note,
    )
    holdings, holdings_as_of = _holdings(payload.get("holding_rows") or [])
    allocation_as_of = _text(payload.get("allocation_as_of"))

    return FundQuote(
        code=code,
        name=str(name).strip(),
        fund_type=fund_type,
        nav=nav,
        nav_date=nav_date,
        accumulated_nav=series_acc if series_acc is not None else extract_float(profile.get("accumulated_nav")),
        purchase_status=parse_purchase_status(status_text),
        purchase_status_raw=status_text,
        redeem_status=parse_redeem_status(None if is_missing(redeem_raw) else str(redeem_raw)),
        min_purchase_amount=(
            extract_float(profile.get("min_purchase_amount"))
            or fees.get("min_purchase_amount")
            or 1.0
        ),
        fee_rate=fees["fee_rate"],
        redeem_fee_rate=fees["redeem_fee_rate"],
        fee_tiers=fees["fee_tiers"],
        source=source,
        full_name=full_name,
        manager=_text(profile.get("manager")),
        company=_text(profile.get("company")),
        custodian=_text(profile.get("custodian")),
        inception_date=normalize_date(profile.get("inception_date")),
        aum=_text(profile.get("aum")),
        risk_level=_text(profile.get("risk_level")),
        risk_profile=_text(profile.get("risk_profile")),
        investment_objective=_text(profile.get("investment_objective")),
        investment_strategy=_text(profile.get("investment_strategy")),
        rating=_text(profile.get("rating")),
        rating_agency=_text(profile.get("rating_agency")),
        share_scale=_text(profile.get("share_scale")),
        dividend_since_inception=_text(profile.get("dividend_since_inception")),
        issue_date=normalize_date(profile.get("issue_date")) or _text(profile.get("issue_date")),
        benchmark=_text(profile.get("benchmark")),
        tracking_target=_text(profile.get("tracking_target")),
        share_class=detect_share_class(name, full_name),
        fee_rate_origin=fees["fee_rate_origin"],
        purchase_fee_tiers=fees["purchase_fee_tiers"],
        redeem_fee_basis=fees["redeem_fee_basis"],
        redeem_fee_tiers=fees["redeem_fee_tiers"],
        management_fee_rate=fees["management_fee_rate"],
        custody_fee_rate=fees["custody_fee_rate"],
        sales_service_fee_rate=fees["sales_service_fee_rate"],
        max_redeem_fee_rate=fees["max_redeem_fee_rate"],
        fee_gaps=fees["fee_gaps"],
        performance=performance,
        nav_series=downsample_nav(nav_series),
        holdings=holdings,
        holdings_as_of=holdings_as_of,
        asset_allocation=_allocation(payload.get("allocation_rows") or []),
        allocation_as_of=allocation_as_of,
        industry_allocation=_industry(payload.get("industry_rows") or []),
        bond_holdings=_bond_holdings(payload.get("bond_rows") or []),
        dividends=_dividends(payload.get("dividend_rows") or []),
        published_risk=_published_risk(payload.get("analysis_rows") or []),
        profit_probability=_profit_probability(payload.get("profit_rows") or []),
        peer=_peer(payload.get("peer_rows") or []),
        warnings=_warnings(payload),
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

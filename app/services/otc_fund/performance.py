"""用净值序列计算区间收益、最大回撤和年化波动。不访问网络，也不编造缺失区间。"""

import math
import statistics
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Sequence, Tuple

# (key, 标签, 数量, 单位, 允许的锚点回看天数)
_WINDOWS = (
    ("1w", "近1周", 7, "days", 10),
    ("1m", "近1月", 1, "months", 20),
    ("3m", "近3月", 3, "months", 25),
    ("6m", "近6月", 6, "months", 35),
    ("1y", "近1年", 1, "years", 40),
    ("3y", "近3年", 3, "years", 45),
    ("ytd", "今年来", 0, "ytd", 20),
)

Point = Tuple[date, float]


def _parse_day(value: str) -> date:
    return datetime.strptime(value[:10], "%Y-%m-%d").date()


def _shift_months(day: date, months: int) -> date:
    month_index = day.month - 1 - months
    year = day.year + month_index // 12
    month = month_index % 12 + 1
    last = _month_last_day(year, month)
    return date(year, month, min(day.day, last))


def _month_last_day(year: int, month: int) -> int:
    if month == 2:
        leap = year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)
        return 29 if leap else 28
    return 30 if month in (4, 6, 9, 11) else 31


def _target_day(end: date, amount: int, unit: str) -> date:
    if unit == "days":
        return end - timedelta(days=amount)
    if unit == "months":
        return _shift_months(end, amount)
    if unit == "years":
        return _shift_months(end, amount * 12)
    return date(end.year - 1, 12, 31)


def _prepare(points: Sequence[Tuple[str, float]]) -> List[Point]:
    cleaned: Dict[date, float] = {}
    for raw_day, value in points:
        if value is None or value <= 0:
            continue
        cleaned[_parse_day(str(raw_day))] = float(value)
    return sorted(cleaned.items())


def _anchor(series: Sequence[Point], target: date) -> Optional[Point]:
    chosen: Optional[Point] = None
    for point in series:
        if point[0] <= target:
            chosen = point
        else:
            break
    return chosen


def _period(series: Sequence[Point], end: Point, target: date, max_gap: int, key: str, label: str) -> Dict[str, Any]:
    anchor = _anchor(series, target)
    if anchor is None:
        return {"key": key, "label": label, "available": False, "return": None, "reason": "区间不足"}
    gap = (target - anchor[0]).days
    if gap > max_gap or anchor[0] >= end[0]:
        return {"key": key, "label": label, "available": False, "return": None, "reason": "区间不足"}
    return {
        "key": key,
        "label": label,
        "available": True,
        "return": end[1] / anchor[1] - 1,
        "start_date": anchor[0].isoformat(),
        "end_date": end[0].isoformat(),
        "reason": None,
    }


def _drawdown(series: Sequence[Point]) -> Dict[str, Any]:
    if len(series) < 2:
        return {"max_drawdown": None, "max_drawdown_peak_date": None, "max_drawdown_trough_date": None}
    peak_value = series[0][1]
    peak_date = series[0][0]
    worst = 0.0
    worst_peak = peak_date
    worst_trough = peak_date
    for day, value in series:
        if value > peak_value:
            peak_value = value
            peak_date = day
        change = value / peak_value - 1
        if change < worst:
            worst = change
            worst_peak = peak_date
            worst_trough = day
    return {
        "max_drawdown": worst,
        "max_drawdown_peak_date": worst_peak.isoformat(),
        "max_drawdown_trough_date": worst_trough.isoformat(),
    }


def _volatility(series: Sequence[Point]) -> Dict[str, Any]:
    if len(series) < 6:
        return {
            "annualized_volatility": None,
            "volatility_method": None,
            "volatility_reason": "净值样本少于 5 个变动，未计算年化波动。",
        }
    returns = [series[i][1] / series[i - 1][1] - 1 for i in range(1, len(series))]
    gaps = [(series[i][0] - series[i - 1][0]).days for i in range(1, len(series))]
    median_gap = statistics.median(gaps)
    deviation = statistics.stdev(returns)
    if median_gap <= 4:
        factor = 252.0
        method = "相邻公布净值收益率的样本标准差 × √252（按交易日年化）"
    else:
        factor = 365.0 / median_gap
        method = (
            f"相邻净值收益率的样本标准差 × √(365/{median_gap:.0f})"
            f"（样本间隔约 {median_gap:.0f} 天，不是日频）"
        )
    return {
        "annualized_volatility": deviation * math.sqrt(factor),
        "volatility_method": method,
        "volatility_reason": None,
    }


def _inception_period(series: Sequence[Point], inception_date: Optional[str]) -> Optional[Dict[str, Any]]:
    label = "成立以来"
    if len(series) < 2:
        return {"key": "inception", "label": label, "available": False, "return": None, "reason": "区间不足"}
    if not inception_date:
        return {"key": "inception", "label": label, "available": False, "return": None, "reason": "没有成立日期"}
    inception = _parse_day(inception_date)
    first_day, first_value = series[0]
    last_day, last_value = series[-1]
    delta = (first_day - inception).days
    if delta < -5 or delta > 31 or first_day >= last_day:
        return {
            "key": "inception",
            "label": label,
            "available": False,
            "return": None,
            "reason": f"净值序列从 {first_day.isoformat()} 开始，不能覆盖成立日 {inception.isoformat()}",
        }
    return {
        "key": "inception",
        "label": label,
        "available": True,
        "return": last_value / first_value - 1,
        "start_date": first_day.isoformat(),
        "end_date": last_day.isoformat(),
        "reason": None,
    }


def _series_period(series: Sequence[Point]) -> Dict[str, Any]:
    label = "自序列起点"
    if len(series) < 2:
        return {"key": "series", "label": label, "available": False, "return": None, "reason": "区间不足"}
    first_day, first_value = series[0]
    last_day, last_value = series[-1]
    return {
        "key": "series",
        "label": label,
        "available": True,
        "return": last_value / first_value - 1,
        "start_date": first_day.isoformat(),
        "end_date": last_day.isoformat(),
        "reason": None,
    }


def compute_performance(
    points: Sequence[Tuple[str, float]],
    *,
    inception_date: Optional[str],
    nav_basis: str,
    nav_basis_note: str,
) -> Dict[str, Any]:
    """按日历窗口计算收益。锚点必须落在窗口起点附近，否则该档写成区间不足。"""
    series = _prepare(points)
    periods: List[Dict[str, Any]] = []
    if len(series) >= 2:
        end = series[-1]
        for key, label, amount, unit, max_gap in _WINDOWS:
            periods.append(_period(series, end, _target_day(end[0], amount, unit), max_gap, key, label))
    else:
        for key, label, _amount, _unit, _gap in _WINDOWS:
            periods.append({"key": key, "label": label, "available": False, "return": None, "reason": "区间不足"})

    inception = _inception_period(series, inception_date)
    periods.append(inception)
    if not inception.get("available"):
        periods.append(_series_period(series))

    result: Dict[str, Any] = {
        "nav_basis": nav_basis,
        "nav_basis_note": nav_basis_note,
        "start_date": series[0][0].isoformat() if series else None,
        "end_date": series[-1][0].isoformat() if series else None,
        "points": len(series),
        "periods": periods,
    }
    result.update(_drawdown(series))
    result.update(_volatility(series))
    if series:
        result["risk_window"] = f"{series[0][0].isoformat()} 至 {series[-1][0].isoformat()}"
    else:
        result["risk_window"] = None
    return result


def downsample_nav(points: Sequence[Dict[str, Any]], limit: int = 480) -> List[Dict[str, Any]]:
    """图表只留有限个点，业绩仍用降采样前的序列计算。"""
    rows = list(points)
    if len(rows) <= limit or limit < 2:
        return rows
    step = (len(rows) - 1) / (limit - 1)
    chosen = [rows[round(i * step)] for i in range(limit)]
    chosen[-1] = rows[-1]
    return chosen

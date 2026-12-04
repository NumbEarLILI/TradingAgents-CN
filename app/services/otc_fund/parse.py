"""行情文本里的数字、费率和日期。不访问网络。"""

import math
import re
from typing import Any, Optional

_MISSING = {"", "-", "--", "---", "none", "nan", "null", "暂无", "暂无数据"}


def is_missing(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    return str(value).strip().lower() in _MISSING


def extract_float(value: Any) -> Optional[float]:
    if is_missing(value):
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    match = re.search(r"-?\d+(?:\.\d+)?", str(value).replace(",", ""))
    if not match:
        return None
    return float(match.group(0))


def parse_rate(value: Any) -> Optional[float]:
    """把 1.50%、1.5 或 0.015 收成小数费率。0 会保留为 0，不会当成缺失。"""
    if is_missing(value):
        return None
    text = str(value).strip()
    if "每笔" in text or "元/笔" in text:
        return None
    number = extract_float(text)
    if number is None:
        return None
    if "%" in text or number > 0.2:
        return round(number / 100.0, 6)
    return number


def parse_fee_value(value: Any) -> tuple[Optional[float], Optional[str]]:
    """返回 (小数费率, 固定费用原文)。每笔若干元或三位数以上的裸数字不当成百分比。"""
    if is_missing(value):
        return None, None
    text = str(value).strip()
    if "每笔" in text or "元/笔" in text:
        return None, text
    if "%" not in text:
        number = extract_float(text)
        if number is not None and abs(number) >= 100:
            return None, text
    return parse_rate(text), None


def normalize_date(value: Any) -> Optional[str]:
    if is_missing(value):
        return None
    text = str(value).strip()
    matched = re.search(r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日", text)
    if matched:
        year, month, day = (int(matched.group(i)) for i in range(1, 4))
        return f"{year:04d}-{month:02d}-{day:02d}"
    if len(text) >= 10 and text[4] in "-/":
        return text[:10].replace("/", "-")
    digits = "".join(ch for ch in text if ch.isdigit())
    if len(digits) >= 8:
        return f"{digits[:4]}-{digits[4:6]}-{digits[6:8]}"
    return text or None


def percent_points(value: Any) -> Optional[float]:
    """持仓和资产配置里的占比，单位已经是百分数。0.23% 记成 0.23，不再除一次。"""
    if is_missing(value):
        return None
    text = str(value).strip().replace("%", "")
    return extract_float(text)

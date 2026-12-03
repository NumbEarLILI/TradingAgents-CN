"""场外基金的申请日与确认日。

交易日 15:00 前提交，按当日申请、下一工作日确认。
15:00 及之后，或周六周日，顺延到下一工作日申请，确认日再顺延一个工作日。
这里只跳过周末，不包含交易所休市日。
"""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

SHANGHAI = ZoneInfo("Asia/Shanghai")
CUTOFF = time(15, 0)


def as_shanghai(now: datetime) -> datetime:
    if now.tzinfo is None:
        return now.replace(tzinfo=SHANGHAI)
    return now.astimezone(SHANGHAI)


def next_weekday(day: date) -> date:
    nxt = day + timedelta(days=1)
    while nxt.weekday() >= 5:
        nxt += timedelta(days=1)
    return nxt


def subscription_dates(now: datetime) -> tuple[str, str]:
    """返回 (申请日, 确认日)，格式 YYYY-MM-DD。"""
    local = as_shanghai(now)
    day = local.date()
    in_session = day.weekday() < 5 and local.time() < CUTOFF
    application = day if in_session else next_weekday(day)
    confirm = next_weekday(application)
    return application.isoformat(), confirm.isoformat()


def shanghai_now() -> datetime:
    return datetime.now(SHANGHAI)

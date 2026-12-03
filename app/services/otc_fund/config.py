"""场外基金运行配置。默认模拟，实盘要同时打开三个开关。"""

import os
from dataclasses import dataclass

from app.services.otc_fund.errors import OtcFundError
from app.services.otc_fund.qmt_broker import LIVE_CONFIRM_PHRASE


def _lookup(name: str, default: str = "") -> str:
    if name in os.environ:
        return os.environ.get(name, default) or ""
    try:
        from app.core.config import settings
        value = getattr(settings, name, default)
    except Exception:
        return default
    if value is None:
        return default
    return str(value)


def _as_bool(value: str) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class OtcFundConfig:
    broker: str = "paper"
    live_trading: bool = False
    live_confirm: str = ""
    fee_discount: float = 1.0
    qmt_account_id: str = ""
    qmt_account_type: str = "STOCK"
    qmt_code_suffix: str = ".OF"

    @property
    def live_ready(self) -> bool:
        return (
            self.broker == "qmt"
            and self.live_trading
            and self.live_confirm == LIVE_CONFIRM_PHRASE
        )

    def to_public_dict(self) -> dict:
        return {
            "broker": self.broker,
            "live_trading": self.live_trading,
            "live_ready": self.live_ready,
            "fee_discount": self.fee_discount,
            "qmt_code_suffix": self.qmt_code_suffix,
            "qmt_account_configured": bool(self.qmt_account_id),
        }


def live_fund_access_allowed(broker_name: str, is_admin: bool) -> bool:
    """QMT 实盘共用服务器上的一个资金账号，只有管理员可以查询或下单。"""
    return broker_name != "qmt" or bool(is_admin)


def load_otc_fund_config() -> OtcFundConfig:
    broker = (_lookup("OTC_FUND_BROKER", "paper") or "paper").strip().lower()
    if broker in {"sim", "simulation"}:
        broker = "paper"
    if broker not in {"paper", "qmt"}:
        raise OtcFundError("OTC_FUND_BROKER 只能是 paper 或 qmt")

    raw_discount = _lookup("OTC_FUND_FEE_DISCOUNT", "1") or "1"
    try:
        fee_discount = float(raw_discount)
    except ValueError as exc:
        raise OtcFundError("OTC_FUND_FEE_DISCOUNT 必须是 0 到 1 之间的数字") from exc
    if fee_discount < 0 or fee_discount > 1:
        raise OtcFundError("OTC_FUND_FEE_DISCOUNT 必须在 0 到 1 之间")

    suffix = (_lookup("OTC_FUND_QMT_CODE_SUFFIX", ".OF") or ".OF").strip()
    if suffix and not suffix.startswith("."):
        suffix = f".{suffix}"

    return OtcFundConfig(
        broker=broker,
        live_trading=_as_bool(_lookup("OTC_FUND_LIVE_TRADING", "false")),
        live_confirm=_lookup("OTC_FUND_LIVE_CONFIRM", "").strip(),
        fee_discount=fee_discount,
        qmt_account_id=_lookup("QMT_ACCOUNT_ID", "").strip(),
        qmt_account_type=(_lookup("QMT_ACCOUNT_TYPE", "STOCK") or "STOCK").strip() or "STOCK",
        qmt_code_suffix=suffix or ".OF",
    )

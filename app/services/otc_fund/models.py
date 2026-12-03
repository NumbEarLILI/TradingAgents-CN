"""场外基金行情与申购估算。"""

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class FundQuote:
    code: str
    name: str
    fund_type: Optional[str]
    nav: Optional[float]
    nav_date: Optional[str]
    accumulated_nav: Optional[float]
    purchase_status: str
    purchase_status_raw: Optional[str]
    redeem_status: str
    min_purchase_amount: float
    fee_rate: Optional[float]
    redeem_fee_rate: Optional[float] = None
    fee_tiers: Optional[List[Dict[str, float]]] = None
    source: str = "unknown"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class RedemptionEstimate:
    """赎回估算。只描述份额、费用和确认日，不代表已经下单。"""
    code: str
    shares: float
    nav: float
    nav_date: Optional[str]
    fee_rate: float
    fee_rate_source: str
    fee: float
    gross_amount: float
    net_amount: float
    application_date: str
    confirm_date: str
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class SubscriptionEstimate:
    code: str
    amount: float
    nav: float
    nav_date: Optional[str]
    nav_is_estimate: bool
    fee_rate: float
    fee_rate_source: str
    fee: float
    net_amount: float
    estimated_shares: float
    min_purchase_amount: float
    purchase_status: str
    application_date: str
    confirm_date: str
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

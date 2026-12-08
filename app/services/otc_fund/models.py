"""场外基金行情与申购估算。"""

import math
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


def _json_ready(value: Any) -> Any:
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None
    if isinstance(value, dict):
        return {key: _json_ready(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_json_ready(item) for item in value]
    return value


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
    full_name: Optional[str] = None
    manager: Optional[str] = None
    company: Optional[str] = None
    custodian: Optional[str] = None
    inception_date: Optional[str] = None
    aum: Optional[str] = None
    risk_level: Optional[str] = None
    risk_profile: Optional[str] = None
    investment_objective: Optional[str] = None
    investment_strategy: Optional[str] = None
    rating: Optional[str] = None
    rating_agency: Optional[str] = None
    share_scale: Optional[str] = None
    dividend_since_inception: Optional[str] = None
    issue_date: Optional[str] = None
    benchmark: Optional[str] = None
    tracking_target: Optional[str] = None
    share_class: Optional[str] = None
    fee_rate_origin: Optional[str] = None
    purchase_fee_tiers: List[Dict[str, Any]] = field(default_factory=list)
    redeem_fee_basis: Optional[str] = None
    redeem_fee_tiers: List[Dict[str, Any]] = field(default_factory=list)
    management_fee_rate: Optional[float] = None
    custody_fee_rate: Optional[float] = None
    sales_service_fee_rate: Optional[float] = None
    max_redeem_fee_rate: Optional[float] = None
    fee_gaps: List[str] = field(default_factory=list)
    performance: Optional[Dict[str, Any]] = None
    nav_series: List[Dict[str, Any]] = field(default_factory=list)
    holdings: List[Dict[str, Any]] = field(default_factory=list)
    holdings_as_of: Optional[str] = None
    asset_allocation: List[Dict[str, Any]] = field(default_factory=list)
    allocation_as_of: Optional[str] = None
    industry_allocation: List[Dict[str, Any]] = field(default_factory=list)
    bond_holdings: List[Dict[str, Any]] = field(default_factory=list)
    dividends: List[Dict[str, Any]] = field(default_factory=list)
    published_risk: List[Dict[str, Any]] = field(default_factory=list)
    profit_probability: List[Dict[str, Any]] = field(default_factory=list)
    peer: Optional[Dict[str, Any]] = None
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return _json_ready(asdict(self))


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

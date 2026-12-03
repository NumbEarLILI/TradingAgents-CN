"""国内场外基金申购。

研究行情来自项目已使用的 AKShare 公开接口。下单走可插拔经纪适配器：
默认记入现有模拟账户；迅投 QMT 实盘必须显式打开。
"""

from app.services.otc_fund.service import OtcFundService, build_otc_fund_service

__all__ = ["OtcFundService", "build_otc_fund_service"]

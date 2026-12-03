"""场外基金业务错误。路由层把它们转成 400，不当成未处理异常。"""


class OtcFundError(Exception):
    """申购、赎回或行情归一化无法继续时抛出。"""

    def __init__(self, message: str, code: str = "otc_fund_error"):
        super().__init__(message)
        self.code = code


class LiveTradingDisabled(OtcFundError):
    """实盘开关未同时满足，拒绝向券商提交委托。"""

    def __init__(self, message: str):
        super().__init__(message, code="live_trading_disabled")

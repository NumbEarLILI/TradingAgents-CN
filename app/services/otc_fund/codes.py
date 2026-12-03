"""场外基金代码校验。

6 位代码会和股票、场内 ETF 重叠（000001 既是华夏成长，也是平安银行）。
场外接口只接受调用方明确给出的基金代码，并且拒绝本项目已经当成场内 ETF 的号段。
"""

from app.services.otc_fund.errors import OtcFundError

# 与 app.routers.paper.ETF_CODE_PREFIXES 保持一致：这些号段走现有场内下单。
EXCHANGE_FUND_PREFIXES = ("50", "51", "52", "56", "58", "15", "16", "18")


def normalize_otc_fund_code(code: str) -> str:
    """把用户输入收成 6 位场外基金代码。"""
    text = str(code or "").strip().upper()
    if text.endswith((".SH", ".SZ", ".SS", ".XSHG", ".XSHE")):
        raise OtcFundError("带交易所后缀的代码属于场内品种，请使用现有股票/ETF 下单")

    if text.endswith(".OF"):
        text = text[:-3].strip()

    if not text.isdigit() or len(text) != 6:
        raise OtcFundError("场外基金代码应为 6 位数字，例如 000001")

    if text.startswith(EXCHANGE_FUND_PREFIXES):
        raise OtcFundError(
            f"{text} 是场内 ETF/LOF 号段，请走现有模拟交易下单，本接口只处理场外基金申购"
        )
    return text

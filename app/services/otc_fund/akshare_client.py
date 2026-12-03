"""通过项目已依赖的 AKShare 读取场外基金公开行情。

使用的是 AKShare 文档中的基金接口，不登录天天基金，也不保存会话。
网络失败时把异常交给上层，调用方可以用录制行情代替。
"""

from typing import Any, Dict, List

from app.services.otc_fund.errors import OtcFundError
from app.services.otc_fund.research import normalize_fund_payload


def _frame_records(frame: Any) -> List[Dict[str, Any]]:
    if frame is None:
        return []
    if hasattr(frame, "to_dict"):
        records = frame.to_dict(orient="records")
        return [dict(row) for row in records]
    if isinstance(frame, list):
        return [dict(row) for row in frame if isinstance(row, dict)]
    return []


def fetch_akshare_fund_payload(code: str) -> Dict[str, Any]:
    try:
        import akshare as ak
    except ImportError as exc:
        raise OtcFundError("未安装 akshare，无法查询场外基金行情") from exc

    payload: Dict[str, Any] = {"basic_rows": [], "nav_rows": [], "errors": []}
    try:
        basic = ak.fund_individual_basic_info_xq(symbol=code)
        payload["basic_rows"] = _frame_records(basic)
    except Exception as exc:  # noqa: BLE001 - 第三方接口失败时还要尝试净值序列
        payload["errors"].append(f"fund_individual_basic_info_xq: {exc}")

    try:
        nav = ak.fund_open_fund_info_em(symbol=code, indicator="单位净值走势")
        payload["nav_rows"] = _frame_records(nav)
    except Exception as exc:  # noqa: BLE001
        payload["errors"].append(f"fund_open_fund_info_em: {exc}")

    if not payload["basic_rows"] and not payload["nav_rows"]:
        detail = "; ".join(payload["errors"]) or "空结果"
        raise OtcFundError(f"无法从 AKShare 获取 {code} 的场外基金行情: {detail}")
    return payload


class AkshareResearchProvider:
    source = "akshare"

    def get_quote(self, code: str):
        payload = fetch_akshare_fund_payload(code)
        return normalize_fund_payload(code, payload, source=self.source)

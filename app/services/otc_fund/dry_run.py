"""场外基金申购干跑。只估算份额和费用，不写模拟账户，也不连接券商。

示例：

    python -m app.services.otc_fund.dry_run --code 000001 --amount 1000 --fixture tests/fixtures/otc_fund/000001.json --now 2026-12-02T10:00:00+08:00
"""

import argparse
import json
from datetime import datetime
from pathlib import Path
from typing import Optional, Sequence

from app.services.otc_fund.calendar import SHANGHAI
from app.services.otc_fund.codes import normalize_otc_fund_code
from app.services.otc_fund.config import load_otc_fund_config
from app.services.otc_fund.pricing import estimate_subscription
from app.services.otc_fund.research import normalize_fund_payload


def _load_fixture(path: str, code: str):
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    return normalize_fund_payload(code, payload, source="fixture")


def run_dry_run(argv: Optional[Sequence[str]] = None) -> dict:
    parser = argparse.ArgumentParser(description="估算场外基金申购份额，不会下单")
    parser.add_argument("--code", default="000001", help="6 位场外基金代码")
    parser.add_argument("--amount", type=float, default=1000, help="申购金额，单位元")
    parser.add_argument("--fixture", default="", help="录制行情 JSON。不传则走 AKShare")
    parser.add_argument("--now", default="", help="上海时间，ISO 格式。默认当前时间")
    args = parser.parse_args(list(argv) if argv is not None else None)

    code = normalize_otc_fund_code(args.code)
    if args.fixture:
        quote = _load_fixture(args.fixture, code)
    else:
        from app.services.otc_fund.akshare_client import AkshareResearchProvider
        quote = AkshareResearchProvider().get_quote(code)

    if args.now:
        moment = datetime.fromisoformat(args.now)
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=SHANGHAI)
    else:
        from app.services.otc_fund.calendar import shanghai_now
        moment = shanghai_now()

    config = load_otc_fund_config()
    estimate = estimate_subscription(quote, args.amount, now=moment, fee_discount=config.fee_discount)
    return {
        "order_placed": False,
        "quote": quote.to_dict(),
        "estimate": estimate.to_dict(),
        "execution": config.to_public_dict(),
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    try:
        print(json.dumps(run_dry_run(argv), ensure_ascii=False, indent=2))
    except Exception as exc:  # noqa: BLE001 - 命令行入口要把错误打到 stderr
        import sys
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

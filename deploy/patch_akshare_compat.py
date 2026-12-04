"""把 akshare 1.20.4x 的改名兼容层注入到 venv，修复旧函数名 AttributeError。
用法：.venv/bin/python deploy/patch_akshare_compat.py
注意：pip install -U akshare 后需要重新执行本脚本。
"""
import pathlib, sys

SHIM = """# ===== hermes compat shim v2: akshare 1.20.4x 改名/参数兼容 =====
try:
    import sys as _sys
    _mod = _sys.modules[__name__]

    # 1) 简单改名映射（旧名 -> 新名）
    for _old, _new in (
        ("stock_zh_a_hist", "stock_zh_a_hist_em"),
        ("stock_zh_a_spot", "stock_zh_a_spot_sina"),
        ("tool_trade_date_hist_sina", "calendar_trade_date_hist_sina"),
    ):
        if not hasattr(_mod, _old) and hasattr(_mod, _new):
            setattr(_mod, _old, getattr(_mod, _new))

    # 2) stock_zh_a_daily 已更名为 stock_zh_a_hist_sina 且签名变化：
    #    统一用腾讯源实现旧签名（symbol 形如 sh600519 / sz000001）
    if not hasattr(_mod, "stock_zh_a_daily"):
        def stock_zh_a_daily(symbol=None, start_date=None, end_date=None, adjust="", **kwargs):
            """兼容旧签名：内部走腾讯日线接口"""
            s = str(symbol or "")
            sd = (start_date or "19900101").replace("-", "")
            ed = (end_date or "20991231").replace("-", "")
            return _mod.stock_zh_a_hist_tx(symbol=s, start_date=sd, end_date=ed)
        setattr(_mod, "stock_zh_a_daily", stock_zh_a_daily)
except Exception:
    pass
# ===== end shim v2 ====="""

def main() -> int:
    hits = list(pathlib.Path(sys.prefix).glob("lib/python*/site-packages/akshare/__init__.py"))
    if not hits:
        print("未找到 akshare/__init__.py，确认在项目 venv 中运行")
        return 1
    init = hits[0]
    txt = init.read_text(encoding="utf-8")
    if "hermes compat shim v2" in txt:
        print("兼容层已存在:", init)
        return 0
    init.write_text(txt.rstrip() + "\n" + SHIM + "\n", encoding="utf-8")
    print("兼容层已写入:", init)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())

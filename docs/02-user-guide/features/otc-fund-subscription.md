# 场外基金申购

国内场外开放式基金按**金额**申购，不按股票的整手股数成交。这个功能和现有模拟交易共用账户、订单和持仓，默认只做模拟。

研究助手里的 `get_otc_fund_profile` 只查询资料和估算份额，**不会下单**。下单走模拟交易页面的「申购场外基金」，或下面的接口。

`000001` 在场外基金里是华夏成长混合，在股票里是平安银行。场外接口不会把这个代码送去股票下单；`510050`、`159919` 这类场内 ETF 仍走原来的模拟下单。

## 配置

写在 `.env`。不要把资金账号密码写进去。

| 变量 | 默认 | 作用 |
| --- | --- | --- |
| `OTC_FUND_BROKER` | `paper` | `paper` 记入模拟账户。`qmt` 使用已登录的 MiniQMT |
| `OTC_FUND_LIVE_TRADING` | `false` | 实盘总开关。关闭时即使选了 `qmt` 也不会提交委托 |
| `OTC_FUND_LIVE_CONFIRM` | 空 | 必须正好是 `I_UNDERSTAND_REAL_MONEY` |
| `OTC_FUND_FEE_DISCOUNT` | `1` | 申购费率折扣。`1` 不打折，`0.1` 表示 1 折 |
| `QMT_ACCOUNT_ID` | 空 | MiniQMT 里已经登录的资金账号 |
| `QMT_ACCOUNT_TYPE` | `STOCK` | 账号类型 |
| `QMT_DATA_DIR` | 空 | MiniQMT 的 `userdata` 或 `userdata_mini` 目录 |
| `OTC_FUND_QMT_CODE_SUFFIX` | `.OF` | 交给 QMT 的场外基金代码后缀 |

实盘同时需要三件事：`OTC_FUND_BROKER=qmt`、`OTC_FUND_LIVE_TRADING=true`、`OTC_FUND_LIVE_CONFIRM=I_UNDERSTAND_REAL_MONEY`。请求里还要带 `confirm_live=true`。少一个就拒绝，并且不会改用股票买入。

QMT 不保存密码。终端需要先登录，和现有 QMT 行情适配器一样。实盘通道共用这一个资金账号，所以只有管理员可以查询实盘持仓或提交实盘委托。普通用户在默认的 `paper` 模式下仍使用自己的模拟账户。

## 干跑

干跑只估算份额和费用，不写模拟账户，也不连接券商。

不访问外网时，用仓库里的录制行情：

```bash
python -m app.services.otc_fund.dry_run \
  --code 000001 \
  --amount 1000 \
  --fixture tests/fixtures/otc_fund/000001.json \
  --now 2026-12-02T10:00:00+08:00
```

输出里 `order_placed` 为 `false`。按录制净值 1.052 和 1.50% 前端申购费，1000 元对应费用 14.78 元、估算份额 936.52 份。

已安装并能访问 AKShare 时，可以去掉 `--fixture`，改查公开行情：

```bash
python -m app.services.otc_fund.dry_run --code 000001 --amount 1000
```

## 模拟申购

研究：

```http
GET /api/paper/funds/000001?amount=1000
```

申购（扣减模拟账户里的人民币，立刻记一笔待确认订单）：

```http
POST /api/paper/funds/subscribe
{"code": "000001", "amount": 1000}
```

持仓和状态：

```http
GET /api/paper/funds/positions
GET /api/paper/funds/orders
GET /api/paper/funds/orders/{order_id}
```

赎回已确认份额：

```http
POST /api/paper/funds/redeem
{"code": "000001", "shares": 100}
```

页面在「模拟交易」里。切到「场外基金」可以看到持仓；订单状态 `pending_confirm` 是待确认，`confirmed` 是已确认。

规则：

- 申购金额在申请时从可用人民币扣除。
- 份额 = 净申购金额 / 单位净值，保留 2 位小数，第 3 位舍去。净申购金额使用内扣法。
- 交易日 15:00 前申请，下一工作日确认；15:00 及之后或周末，申请日顺延到下一工作日。
- 确认日前可用份额为 0，不能赎回。
- 同一只基金再次申购时，按金额加权更新成本。

## 实盘

只有 MiniQMT 的 `xtquant` 明确提供 `OPT_OTC_FUND_PURCHASE = 201` 时才会调用 `order_stock`。委托数量是申购金额的整数元，代码形如 `000001.OF`。返回的委托号小于等于 0 视为柜台拒绝。

赎回只接受整数份额。小数份额请留在持仓里，或继续用模拟赎回。

## 做不到的事

- 不登录、不抓取天天基金或东方财富的交易页面，也不绕过验证码。
- 不用股票买入委托去代替场外申购。
- AKShare 只提供公开净值、费率和申购状态，不能下单。
- 行情没给费率时，用一套通用股票型前端申购费（100 万以下 1.5%，并在结果里标明）。这不是该基金合同里的费率。
- 默认不假设销售平台的费率折扣。
- 确认日只跳过周末，不识别交易所休市。
- 申请当时通常还没有当天净值，所以份额是估算。确认份额以基金公司或柜台为准。
- 赎回费率缺失时按 0 估算，不会自动加上持有不满 7 天的惩罚性赎回费。
- 不支持新基金认购、基金转换和修改分红方式。
- 不是所有券商的 MiniQMT 都开放场外基金柜台。常量缺失或柜台拒绝时，委托停在这里，不会自动重试。

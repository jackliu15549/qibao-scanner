# -*- coding: utf-8 -*-
"""Phase 4：事件回测引擎（自研，信号驱动）
- 买入：信号确认日的下一交易日开盘价（防前视）
- 卖出：持有 N 个交易日后收盘（N ∈ {1,3,5}）
- 指标：胜率、平均收益、盈亏比、最大回撤、信号逐年分布
输入：data/events/fakefall_signals.parquet + data/daily/*.parquet
输出：results/backtest_report.md + results/metrics.parquet
"""
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DAILY = ROOT / "data" / "daily"

sigs = pd.read_parquet(ROOT / "data" / "events" / "fakefall_signals.parquet")
if len(sigs) == 0:
    print("!!! 无假摔信号，回测终止（检查上游 leader_filter / fakefall_detect）")
    sys.exit(1)
sigs["signal_date"] = pd.to_datetime(sigs["signal_date"])
print(f"signals={len(sigs)}")

# ---------- 面板：次日开盘 + N日后收盘（shift 方案，按股票分组无前视） ----------
panel = pd.concat([pd.read_parquet(f) for f in sorted(DAILY.glob("ts_code=*.parquet"))],
                  ignore_index=True)
panel["date"] = pd.to_datetime(panel["date"])
panel["code6"] = panel["code"].str[-6:]  # baostock code=sh.600368 -> 600368
panel["open"] = pd.to_numeric(panel["open"])
panel["close"] = pd.to_numeric(panel["close"])
if "tradestatus" in panel.columns:
    panel = panel[pd.to_numeric(panel["tradestatus"], errors="coerce").fillna(1) == 1]
panel = panel.sort_values(["code6", "date"]).reset_index(drop=True)
g = panel.groupby("code6")
panel["buy_px"] = g["open"].shift(-1)      # 信号日下一交易日开盘
panel["sell1"] = g["close"].shift(-1)      # 持有1日收盘
panel["sell3"] = g["close"].shift(-3)      # 持有3日收盘
panel["sell5"] = g["close"].shift(-5)      # 持有5日收盘

buy = sigs.copy()
buy["code6"] = buy["ts_code"].str[:6]  # 605167.SH -> 605167
buy = buy.merge(panel[["code6", "date", "buy_px", "sell1", "sell3", "sell5"]],
                 left_on=["code6", "signal_date"],
                 right_on=["code6", "date"], how="inner")
buy = buy.dropna(subset=["buy_px"])
print(f"买入价命中: {len(buy)}/{len(sigs)}")

results = []
for n, col in ((1, "sell1"), (3, "sell3"), (5, "sell5")):
    b = buy.dropna(subset=[col]).copy()
    b["ret"] = b[col] / b["buy_px"] - 1
    b["hold"] = n
    results.append(b[["ts_code", "first_date", "signal_date", "buy_px",
                      col, "ret", "hold"]].rename(columns={col: "sell_px"}))

all_res = pd.concat(results, ignore_index=True)
metrics = []
for n in (1, 3, 5):
    r = all_res[all_res["hold"] == n]
    if len(r) == 0:
        continue
    wins = (r["ret"] > 0).sum()
    losses = (r["ret"] < 0).sum()
    avg_win = r.loc[r["ret"] > 0, "ret"].mean() if wins > 0 else 0.0
    avg_loss = abs(r.loc[r["ret"] < 0, "ret"].mean()) if losses > 0 else 0.0
    plr = round(avg_win / avg_loss, 3) if avg_loss > 0 else float("inf")
    metrics.append({
        "hold_days": n,
        "signals": len(r),
        "win_rate": round(wins / len(r), 4),
        "avg_ret": round(r["ret"].mean(), 4),
        "median_ret": round(r["ret"].median(), 4),
        "profit_loss_ratio": plr,
        "max_drawdown": round(r["ret"].min(), 4),
        "yearly": {str(k): int(v) for k, v in
                   r["signal_date"].dt.year.value_counts().sort_index().items()},
    })

m_df = pd.DataFrame(metrics)
out_m = ROOT / "results" / "metrics.parquet"
m_df.to_parquet(out_m, index=False)

# ---------- 报告 ----------
lines = ["# 龙头假摔策略 · 回测报告", "",
         f"- 生成时间: {pd.Timestamp.now().strftime('%Y-%m-%d %H:%M')}", ""]

# 漏斗
try:
    n_ev = len(pd.read_parquet(ROOT / "data/events/first_limit_authoritative.parquet"))
    n_cf = len(pd.read_parquet(ROOT / "data/events/candidates_filtered.parquet"))
    n_sg = len(sigs)
    lines += [f"## 策略漏斗", "",
              f"- 权威首板事件: {n_ev:,}",
              f"- 龙头前置过滤后: {n_cf:,}",
              f"- 假摔确认信号: {n_sg:,}", ""]
except Exception as e:
    print(f"funnel read fail: {e}")
lines.append("## 持有期指标")
lines.append("| 持有天数 | 信号数 | 胜率 | 平均收益 | 中位收益 | 盈亏比 | 最差单笔 |")
lines.append("|---|---|---|---|---|---|---|")
for _, row in m_df.iterrows():
    plr = "inf" if row["profit_loss_ratio"] == float("inf") else f"{row['profit_loss_ratio']:.2f}"
    lines.append(f"| {int(row['hold_days'])} | {int(row['signals'])} | "
                 f"{row['win_rate']*100:.1f}% | {row['avg_ret']*100:+.2f}% | "
                 f"{row['median_ret']*100:+.2f}% | {plr} | {row['max_drawdown']*100:+.2f}% |")
lines += ["", "## 信号逐年分布"]
for _, row in m_df.iterrows():
    yr = " ".join(f"{k}:{v}" for k, v in row["yearly"].items())
    lines.append(f"- 持有{int(row['hold_days'])}日: {yr}")
lines += ["", "> 买入=信号次日开盘；卖出=持有N日后收盘。数据：baostock 日线，不构成投资建议。"]

(ROOT / "results").mkdir(exist_ok=True)
(ROOT / "results" / "backtest_report.md").write_text("\n".join(lines), encoding="utf-8")

print("\n".join(lines))
print(f"\nsaved: {out_m}, {ROOT/'results'/'backtest_report.md'}")

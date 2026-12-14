# -*- coding: utf-8 -*-
"""B 路径：三个新信号族回测（复用现有数据管线）
信号族1 缩量平台破位：首板后5-10日缩量横盘→破平台上沿→次日开盘买
信号族2 弱转强：首板次日低开(<首板收)但收盘拉回(≥首板收)→次日开盘买
信号族3 连板动量：2连板确认后第三板开盘买
买入=信号日下一交易日开盘；卖出=持有N日后收盘(N=1/3/5)
"""
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DAILY = ROOT / "data" / "daily"

# ========== 面板加载（一次） ==========
panel = pd.concat([pd.read_parquet(f) for f in sorted(DAILY.glob("ts_code=*.parquet"))],
                  ignore_index=True)
panel["date"] = pd.to_datetime(panel["date"])
panel["code6"] = panel["code"].str[-6:]
for c in ("open", "high", "low", "close", "preclose"):
    panel[c] = pd.to_numeric(panel[c])
panel["volume"] = pd.to_numeric(panel["volume"])
panel = panel[pd.to_numeric(panel["tradestatus"], errors="coerce").fillna(1) == 1]
panel = panel.sort_values(["code6", "date"]).reset_index(drop=True)
g = panel.groupby("code6")
panel["buy_px"] = g["open"].shift(-1)
panel["sell1"] = g["close"].shift(-1)
panel["sell3"] = g["close"].shift(-3)
panel["sell5"] = g["close"].shift(-5)
print(f"panel: {len(panel)} rows")

# 预建索引：按 code6 分组，避免逐事件全表过滤
panel_by_code = {code: grp.sort_values("date").reset_index(drop=True)
                 for code, grp in panel.groupby("code6")}

cands = pd.read_parquet(ROOT / "data" / "events" / "candidates_filtered.parquet")
cands["date"] = pd.to_datetime(cands["date"])
print(f"candidates: {len(cands)}")


def backtest(sig_df, family):
    """信号表 → 三档持有期指标"""
    b = sig_df.copy()
    b["code6"] = b["ts_code"].str[:6]
    b = b.merge(panel[["code6", "date", "buy_px", "sell1", "sell3", "sell5"]],
                left_on=["code6", "signal_date"], right_on=["code6", "date"],
                how="inner").dropna(subset=["buy_px"])
    rows = []
    for n, col in ((1, "sell1"), (3, "sell3"), (5, "sell5")):
        r = b.dropna(subset=[col]).copy()
        if len(r) == 0:
            continue
        r["ret"] = r[col] / r["buy_px"] - 1
        wins = (r["ret"] > 0).sum()
        losses = (r["ret"] < 0).sum()
        avg_win = r.loc[r["ret"] > 0, "ret"].mean() if wins else 0.0
        avg_loss = abs(r.loc[r["ret"] < 0, "ret"].mean()) if losses else 0.0
        rows.append({"family": family, "hold": n, "n": len(r),
                     "win": round(wins / len(r), 4),
                     "avg": round(r["ret"].mean(), 4),
                     "med": round(r["ret"].median(), 4),
                     "plr": round(avg_win / avg_loss, 3) if avg_loss > 0 else 99.0})
    return pd.DataFrame(rows)


all_results = []

# ========== 信号族1：缩量平台破位 ==========
print("\n=== 信号族1：缩量平台破位 ===")
sig1 = []
for _, row in cands.iterrows():
    code6 = row["ts_code"][:6]
    sub = panel_by_code.get(code6)
    if sub is None:
        continue
    idx = sub.index[sub["date"] == row["date"]]
    if len(idx) == 0:
        continue
    pos = idx[0]
    d0 = row["date"]
    C0 = sub.iloc[pos]["close"]
    V0 = sub.iloc[pos]["volume"]
    if V0 <= 0:
        continue
    # 平台：首板后 5-10 日，量≤60%首板量，价格在 C0×[0.92,1.08] 内
    plat = []
    for j in range(pos + 1, min(pos + 11, len(sub))):
        r = sub.iloc[j]
        if r["volume"] <= 0.6 * V0 and C0 * 0.92 <= r["low"] and r["high"] <= C0 * 1.08:
            plat.append(j)
        else:
            break  # 平台中断
    if len(plat) < 5:
        continue
    plat_high = max(sub.iloc[j]["high"] for j in plat)
    # 破位：平台后第一日 close > plat_high
    for j in range(plat[-1] + 1, min(plat[-1] + 4, len(sub))):
        if sub.iloc[j]["close"] > plat_high:
            sig1.append({"ts_code": row["ts_code"], "first_date": d0,
                         "signal_date": sub.iloc[j]["date"]})
            break

sig1_df = pd.DataFrame(sig1)
print(f"  信号数: {len(sig1_df)}")
if len(sig1_df):
    m1 = backtest(sig1_df, "平台破位")
    all_results.append(m1)
    best = m1.loc[m1["avg"].idxmax()]
    print(f"  最优: 持有{int(best['hold'])}日 n={int(best['n'])} "
          f"胜率{best['win']*100:.0f}% 平均{best['avg']*100:+.2f}%")

# ========== 信号族2：弱转强 ==========
print("\n=== 信号族2：弱转强 ===")
sig2 = []
for _, row in cands.iterrows():
    code6 = row["ts_code"][:6]
    sub = panel_by_code.get(code6)
    if sub is None:
        continue
    idx = sub.index[sub["date"] == row["date"]]
    if len(idx) == 0 or idx[0] + 1 >= len(sub):
        continue
    d0 = row["date"]
    C0 = sub.iloc[idx[0]]["close"]
    d1 = sub.iloc[idx[0] + 1]
    # 低开（open < C0）+ 收盘拉回（close ≥ C0）
    if d1["open"] < C0 and d1["close"] >= C0:
        sig2.append({"ts_code": row["ts_code"], "first_date": d0,
                     "signal_date": d1["date"]})

sig2_df = pd.DataFrame(sig2)
print(f"  信号数: {len(sig2_df)}")
if len(sig2_df):
    m2 = backtest(sig2_df, "弱转强")
    all_results.append(m2)
    best = m2.loc[m2["avg"].idxmax()]
    print(f"  最优: 持有{int(best['hold'])}日 n={int(best['n'])} "
          f"胜率{best['win']*100:.0f}% 平均{best['avg']*100:+.2f}%")

# ========== 信号族3：连板动量 ==========
print("\n=== 信号族3：连板动量 ===")
# 从日线面板找 2 连板（非ST 10%涨停）
panel_sorted = panel.sort_values(["code6", "date"]).reset_index(drop=True)
panel_sorted["is_limit"] = panel_sorted["close"] >= (
    panel_sorted["preclose"] * 1.1).round(2) - 0.011
# 2 连板：当日涨停且前一日涨停
panel_sorted["prev_limit"] = panel_sorted.groupby("code6")["is_limit"].shift(1)
two_consec = panel_sorted[(panel_sorted["is_limit"]) &
                          (panel_sorted["prev_limit"] == True)].copy()
# 第三板开盘 = 当日 open（2连板当日开盘买入，赌第三板）
sig3 = two_consec[["code6", "date"]].copy()
sig3["ts_code"] = sig3["code6"].apply(lambda c: f"{c}.SH" if c.startswith("6") else f"{c}.SZ")
sig3 = sig3.rename(columns={"date": "signal_date"})
# 过滤：只保留主板
sig3 = sig3[sig3["ts_code"].str.match(r"^(00|60)\d{4}\.(SZ|SH)$")]
print(f"  2连板事件: {len(sig3)}")
if len(sig3):
    m3 = backtest(sig3, "连板动量")
    all_results.append(m3)
    best = m3.loc[m3["avg"].idxmax()]
    print(f"  最优: 持有{int(best['hold'])}日 n={int(best['n'])} "
          f"胜率{best['win']*100:.0f}% 平均{best['avg']*100:+.2f}%")

# ========== 汇总 ==========
all_res = pd.concat(all_results, ignore_index=True)
out = ROOT / "results" / "signal_families.parquet"
all_res.to_parquet(out, index=False)

print("\n=== 三信号族汇总（按平均收益降序） ===")
display = all_res.sort_values("avg", ascending=False)
print(display[["family", "hold", "n", "win", "avg", "med", "plr"]]
      .to_string(index=False))
print(f"\nsaved: {out}")

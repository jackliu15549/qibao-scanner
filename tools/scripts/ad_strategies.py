# -*- coding: utf-8 -*-
"""三种付费选股策略回测验证
1. 小草绿低吸（盘前）：跌1-5%+缩量+不破MA10 → 次日开盘买
2. 尾盘选股法（盘后）：涨3-5%+量比>1+换手5-10% → 次日开盘买
3. 地天板（盘中）：跌停次日平开/高开+拉升5%+ → 次日开盘买
买入=信号日次日开盘，卖出=持有N日收盘 / 止盈止损
"""
import math
import numpy as np
import pandas as pd
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DAILY = ROOT / "data" / "daily"

panel = pd.concat([pd.read_parquet(f) for f in sorted(DAILY.glob("ts_code=*.parquet"))],
                  ignore_index=True)
panel["date"] = pd.to_datetime(panel["date"])
panel["code6"] = panel["code"].str[-6:]
for c in ("open", "high", "low", "close", "preclose"):
    panel[c] = pd.to_numeric(panel[c])
panel["volume"] = pd.to_numeric(panel["volume"])
panel["amount"] = pd.to_numeric(panel["amount"])
panel = panel[pd.to_numeric(panel["tradestatus"], errors="coerce").fillna(1) == 1]
panel = panel[panel["isST"] == 0]  # 剔除ST
panel = panel.sort_values(["code6", "date"]).reset_index(drop=True)
G = panel.groupby("code6", sort=False)

def shif(col, n):
    return G[col].shift(n).reset_index(level=0, drop=True)

panel["buy_px"] = shif("open", -1)
panel["sell1"] = shif("close", -1)
panel["sell3"] = shif("close", -3)
panel["sell5"] = shif("close", -5)

for w in (5, 10, 20):
    panel[f"ma{w}"] = G["close"].rolling(w, min_periods=max(3, w//2)).mean().reset_index(level=0, drop=True)
panel["vol20"] = G["volume"].rolling(20, min_periods=10).mean().reset_index(level=0, drop=True)
panel["vol5"] = G["volume"].rolling(5, min_periods=3).mean().reset_index(level=0, drop=True)
panel["pctChg"] = pd.to_numeric(panel["pctChg"])
panel["turn"] = pd.to_numeric(panel["turn"])

# 涨停/跌停
panel["is_lim_up"] = panel["close"] >= (panel["preclose"] * 1.1).round(2) - 0.011
panel["is_lim_dn"] = panel["close"] <= (panel["preclose"] * 0.9).round(2) + 0.011

# 流通市值近似（amount/turn 不准确，改用价格区间过滤：5-50元近似50-500亿）
panel["circ_mv_proxy"] = panel["close"]  # 用价格近似

# ========== 策略1：小草绿低吸 ==========
# 核心：前一日跌1-5% + 缩量(<80%均量) + 不破MA10 + 非跌停 + 非ST
sig1 = (
    (shif("pctChg", 1) >= -5) & (shif("pctChg", 1) <= -1) &  # 前一日跌1-5%
    (shif("volume", 1) <= 0.8 * panel["vol20"]) &  # 缩量
    (panel["close"] >= panel["ma10"] * 0.97) &  # 不破MA10
    (shif("is_lim_dn", 1).fillna(False) == False) &  # 非跌停
    (panel["volume"] > 0)  # 有成交
)
print(f"策略1 小草绿低吸信号: {sig1.sum()}")

# ========== 策略2：尾盘选股法 ==========
# 核心：前一日涨3-5% + 量比>1 + 换手5-10% + 流通市值50-500亿
panel["vol_ratio"] = panel["volume"] / panel["vol20"]
sig2 = (
    (shif("pctChg", 1) >= 3) & (shif("pctChg", 1) <= 5) &
    (shif("vol_ratio", 1) >= 1) &
    (shif("turn", 1) >= 5) & (shif("turn", 1) <= 10) &
    (shif("circ_mv_proxy", 1) >= 5) & (shif("circ_mv_proxy", 1) <= 50) &  # 价格5-50元近似市值过滤
    (panel["volume"] > 0)
)
print(f"策略2 尾盘选股法信号: {sig2.sum()}")

# ========== 策略3：地天板 ==========
# 核心：前一日跌停 + 当日平开/高开 + 当日涨幅>=5%（盘中拉升）
# 用日线近似：跌停日次日开盘>=跌停日收盘 + 次日收盘涨5%+
sig3 = (
    (shif("is_lim_dn", 1).fillna(False) == True) &  # 前一日跌停
    (panel["open"] >= shif("close", 1) * 0.98) &  # 当日平开或高开
    (panel["pctChg"] >= 5) &  # 当日涨5%+
    (panel["volume"] > 0)
)
print(f"策略3 地天板信号: {sig3.sum()}")

# ========== 回测 ==========
def backtest(sig_series, family, tp=0.05, sl=-0.03, holds=(1,3,5)):
    b = panel.loc[sig_series, ["code6", "date", "buy_px", "sell1", "sell3", "sell5"]].dropna(
        subset=["buy_px"])
    if len(b) == 0:
        return []
    rows = []
    for n, col in zip(holds, ("sell1", "sell3", "sell5")):
        r = b.dropna(subset=[col]).copy()
        if len(r) == 0:
            continue
        r["ret"] = r[col] / r["buy_px"] - 1
        wins = (r["ret"] > 0).sum()
        avg_win = r.loc[r["ret"] > 0, "ret"].mean() if wins else 0
        avg_loss = abs(r.loc[r["ret"] < 0, "ret"].mean()) if (r["ret"] < 0).any() else 0
        # 止盈止损模拟：逐笔检查
        r_sorted = r.sort_values("date")
        tp_hits = 0
        sl_hits = 0
        for _, tr in r_sorted.iterrows():
            if tr["ret"] >= tp:
                tp_hits += 1
            elif tr["ret"] <= sl:
                sl_hits += 1
        rows.append({
            "family": family, "hold": n, "n": len(r),
            "win": round(wins/len(r), 4),
            "avg": round(r["ret"].mean(), 4),
            "med": round(r["ret"].median(), 4),
            "plr": round(avg_win/avg_loss, 3) if avg_loss > 0 else 99,
            "tp_hits": tp_hits, "sl_hits": sl_hits,
            "yearly": {str(y): round(v*100, 2)
                      for y, v in r.groupby(r["date"].dt.year)["ret"].mean().items()}
        })
    return rows

# 随机基线
rng = np.random.default_rng(0)
valid = panel.dropna(subset=["buy_px"])
rand_idx = rng.choice(len(valid), size=5000, replace=False)
rand = valid.iloc[rand_idx]
base3 = (rand["sell3"] / rand["buy_px"] - 1).dropna()
print(f"\n随机基线(持有3日): n={len(base3)}, 均值={base3.mean()*100:+.2f}%, 胜率={(base3>0).mean()*100:.1f}%")

# 跑三个策略
all_results = []
for name, sig in [("小草绿低吸", sig1), ("尾盘选股法", sig2), ("地天板", sig3)]:
    print(f"\n=== {name} ===")
    rows = backtest(sig, name)
    if rows:
        for r in rows:
            print(f"  持有{int(r['hold'])}日: n={r['n']}, 胜率={r['win']*100:.1f}%, "
                  f"平均={r['avg']*100:+.2f}%, 中位={r['med']*100:+.2f}%, "
                  f"盈亏比={r['plr']:.2f}")
            y = r["yearly"]
            print(f"    逐年: {', '.join(f'{k}:{v:+.2f}%' for k,v in y.items())}")
        all_results.extend(rows)

# 汇总表
print("\n" + "="*70)
print(f"{'策略':<12} {'持有':>4} {'n':>6} {'胜率':>6} {'平均':>8} {'中位':>8} {'盈亏比':>6}")
print("-"*70)
for r in sorted(all_results, key=lambda x: x["avg"], reverse=True):
    print(f"{r['family']:<12} {int(r['hold']):>4} {r['n']:>6} "
          f"{r['win']*100:>5.1f}% {r['avg']*100:>+7.2f}% {r['med']*100:>+7.2f}% {r['plr']:>6.2f}")
print(f"{'随机基线':<12} {'3日':>4} {len(base3):>6} {(base3>0).mean()*100:>5.1f}% "
      f"{base3.mean()*100:>+7.2f}% {base3.median()*100:>+7.2f}% {'-':>6}")

# 保存
out = ROOT / "results" / "ad_strategies.parquet"
pd.DataFrame(all_results).to_parquet(out, index=False)
print(f"\nsaved: {out}")

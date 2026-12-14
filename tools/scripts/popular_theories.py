# -*- coding: utf-8 -*-
"""民间炒股理论批量验证（抖音/财经自媒体常见流派，全部翻译成明确规则）
数据：本地日线面板（3212 只主板股票含退市股，2021-2026）
买入 = 信号日下一交易日开盘；卖出 = 持有 N 日收盘（N=1/3/5）
对照组：随机 2000 笔交易（无信息基线）
"""
import numpy as np
import pandas as pd
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DAILY = ROOT / "data" / "daily"

panel = pd.concat([pd.read_parquet(f) for f in sorted(DAILY.glob("ts_code=*.parquet"))],
                  ignore_index=True)
panel["date"] = pd.to_datetime(panel["date"])
panel["code6"] = panel["code"].str[-6:]
panel = panel[pd.to_numeric(panel["tradestatus"], errors="coerce").fillna(1) == 1]
panel = panel.sort_values(["code6", "date"]).reset_index(drop=True)
G = panel.groupby("code6", sort=False)


def roll(col, w, minp=None):
    return G[col].rolling(w, min_periods=minp or max(3, w // 2)) \
               .mean().reset_index(level=0, drop=True)


def rollmax(col, w):
    return G[col].rolling(w).max().shift(1).reset_index(level=0, drop=True)


def shif(col, n):
    return G[col].shift(n).reset_index(level=0, drop=True)


panel["buy_px"] = shif("open", -1)
panel["sell1"] = shif("close", -1)
panel["sell3"] = shif("close", -3)
panel["sell5"] = shif("close", -5)

# 均线
for w in (5, 10, 20, 30, 60):
    panel[f"ma{w}"] = roll("close", w)
panel["vol20"] = roll("volume", 20)
panel["hi20"] = G["high"].rolling(20).max().shift(1).reset_index(level=0, drop=True)
panel["hi30"] = G["high"].rolling(30).max().shift(1).reset_index(level=0, drop=True)
panel["lo30"] = G["low"].rolling(30).min().shift(1).reset_index(level=0, drop=True)

# MACD（标准 12/26/9）
ema12 = G["close"].ewm(span=12, adjust=False).mean().reset_index(level=0, drop=True)
ema26 = G["close"].ewm(span=26, adjust=False).mean().reset_index(level=0, drop=True)
panel["dif"] = ema12 - ema26
panel["dea"] = panel.groupby("code6")["dif"].ewm(span=9, adjust=False).mean() \
                     .reset_index(level=0, drop=True)
panel["macd_gold"] = (panel["dif"] > panel["dea"]) & (shif("dif", 1) <= shif("dea", 1))
panel["dif_pos"] = panel["dif"] > 0

# KDJ（简化：RSV 的 3 日均值代替递归 SMA）
hh9 = G["high"].rolling(9).max().reset_index(level=0, drop=True)
ll9 = G["low"].rolling(9).min().reset_index(level=0, drop=True)
rsv = ((panel["close"] - ll9) / (hh9 - ll9) * 100).fillna(50.0)
# 正确 KDJ：K=SMA(RSV,3), D=SMA(K,3) —— 用两次 3 日滚动近似
k_ = rsv.groupby(panel["code6"]).rolling(3, min_periods=1).mean().reset_index(level=0, drop=True)
d_ = k_.groupby(panel["code6"]).rolling(3, min_periods=1).mean().reset_index(level=0, drop=True)
panel["k"] = k_
panel["d"] = d_
panel["kdj_oversold_cross"] = (panel["k"] > panel["d"]) & (shif("k", 1) <= shif("d", 1)) \
                              & (panel["k"] < 30)

# 涨停日（非ST，10%）
panel["is_lim"] = (panel["close"] >= (panel["preclose"] * 1.1).round(2) - 0.011) \
                  & (panel["isST"] == 0)

# 连续下跌 4 日（今日收 < 昨日收 < 前日收 < 大前日收）
down4 = (panel["close"] < shif("close", 1)) & (shif("close", 1) < shif("close", 2)) \
        & (shif("close", 2) < shif("close", 3))
panel["down4"] = down4
prev_down4 = G["down4"].shift(1).reset_index(level=0, drop=True)

signals = {}

# 1. 老鸭头：40 日内高点（鸭头）→ 回调不破30日线×0.97 → 放量突破鸭头
head = G["close"].rolling(40).max().shift(1).reset_index(level=0, drop=True)
pull_lo = G["close"].rolling(15).min().shift(1).reset_index(level=0, drop=True)
head_lo = G["close"].rolling(40).min().shift(1).reset_index(level=0, drop=True)
recent_max = G["close"].rolling(10).max().shift(1).reset_index(level=0, drop=True)
signals["老鸭头"] = (panel["close"] > head) & (head >= head_lo * 1.15) \
                   & (recent_max < head * 0.99) \
                   & (pull_lo > panel["ma30"] * 0.97) \
                   & (panel["volume"] >= 1.5 * panel["vol20"])

# 2. 缠论三买（简化）：突破30日新高 → 之后5日最低价不重新跌回30日高下方 → 回踩结束日信号
sig2 = []
for code, sub in panel.groupby("code6"):
    sub = sub.reset_index(drop=True)
    for t in range(1, len(sub)):
        if sub.at[t, "close"] > sub.at[t, "hi30"] and sub.at[t - 1, "close"] <= sub.at[t - 1, "hi30"]:
            zh = sub.at[t, "hi30"]
            if t + 5 < len(sub) and sub["low"].iloc[t + 1:t + 6].min() > zh * 0.98:
                sig2.append((code, sub.at[t + 5, "date"]))
signals["缠论三买"] = sig2

# 3. 出水芙蓉：收盘站上 5/10/20/60 日线 + 阳线 + 放量 1.8 倍
signals["出水芙蓉"] = (panel["close"] > panel[["ma5", "ma10", "ma20", "ma60"]].max(axis=1)) \
                     & (panel["close"] > panel["open"]) \
                     & (panel["close"] >= panel["open"] * 1.03) \
                     & (panel["volume"] >= 1.8 * panel["vol20"])

# 4. MACD 水上金叉
signals["MACD水上金叉"] = panel["macd_gold"] & panel["dif_pos"]

# 5. MACD 水下金叉（抄底流派）
signals["MACD水下金叉"] = panel["macd_gold"] & (~panel["dif_pos"])

# 6. 均线多头排列 + 放量突破 20 日新高
align = (panel["ma5"] > panel["ma10"]) & (panel["ma10"] > panel["ma20"]) \
        & (panel["ma20"] > panel["ma30"])
rising = (panel["ma5"] > shif("ma5", 1)) & (panel["ma10"] > shif("ma10", 1))
signals["多头排列突破"] = align & rising & (panel["close"] > panel["hi20"]) \
                        & (panel["volume"] >= 1.5 * panel["vol20"])

# 7. 空中加油：涨停 → 横盘3日（±5%）→ 第4日涨超3%
sig7 = []
for code, sub in panel.groupby("code6"):
    sub = sub.reset_index(drop=True)
    lim_idx = sub.index[sub["is_lim"]].tolist()
    for t in lim_idx:
        if t + 4 >= len(sub):
            continue
        c0 = sub.at[t, "close"]
        side = all(abs(sub.at[t + i, "close"] / c0 - 1) <= 0.05 for i in (1, 2, 3))
        if side and sub.at[t + 4, "close"] > c0 * 1.03:
            sig7.append((code, sub.at[t + 4, "date"]))
signals["空中加油"] = sig7

# 8. 超跌反弹首阳：连跌4日后首根阳线（对照组，抄底流派）
signals["超跌首阳"] = prev_down4 & (panel["close"] > panel["open"]) \
                     & (panel["close"] >= shif("close", 1) * 1.01) \
                     & (panel["volume"] >= 1.3 * panel["vol20"])

# 9. KDJ 超卖金叉
signals["KDJ超卖金叉"] = panel["kdj_oversold_cross"]

# 随机基线
rng = np.random.default_rng(0)
valid = panel.dropna(subset=["buy_px"])
rand_idx = rng.choice(len(valid), size=2000, replace=False)
rand = valid.iloc[rand_idx]

print("=== 民间理论回测（买入=信号次日开盘，持有3日收盘） ===")
base3 = (rand["sell3"] / rand["buy_px"] - 1)
print(f"随机基线: n={len(base3)}, 均值={base3.mean()*100:+.2f}%, 胜率={(base3>0).mean()*100:.1f}%\n")

results = []
for name, s in signals.items():
    if isinstance(s, list):
        sdf = pd.DataFrame(s, columns=["code6", "date"])
    else:
        sdf = panel.loc[s, ["code6", "date"]]
    b = sdf.merge(panel[["code6", "date", "buy_px", "sell1", "sell3", "sell5"]],
                  on=["code6", "date"], how="inner").dropna(subset=["buy_px"])
    if len(b) == 0:
        print(f"{name}: 0 信号")
        continue
    row = {"theory": name, "n": len(b)}
    for hold, col in ((1, "sell1"), (3, "sell3"), (5, "sell5")):
        r = b.dropna(subset=[col])
        if len(r) == 0:
            continue
        ret = r[col] / r["buy_px"] - 1
        ranked = ret.sort_values(ascending=False)
        top5 = ranked.iloc[:5].sum() / ret.sum() if ret.sum() != 0 else np.nan
        yr = r.assign(ret=ret).groupby(r["date"].dt.year)["ret"].mean()
        row[f"h{hold}_n"] = len(r)
        row[f"h{hold}_avg"] = ret.mean()
        row[f"h{hold}_med"] = ret.median()
        row[f"h{hold}_win"] = (ret > 0).mean()
        row[f"h{hold}_top5"] = top5
        row[f"h{hold}_yr_pos"] = int((yr > 0).sum())
        row[f"h{hold}_yr_n"] = len(yr)
        row[f"h{hold}_worst_yr"] = yr.min()
    results.append(row)
    avg3 = row["h3_avg"]
    print(f"{name}: n={row['n']}, 持有3日 均值={avg3*100:+.2f}%, 胜率={row['h3_win']*100:.1f}%, "
          f"逐年正={row['h3_yr_pos']}/{row['h3_yr_n']}, 最差年={row['h3_worst_yr']*100:+.2f}%")

res = pd.DataFrame(results)
out = ROOT / "results" / "popular_theories.parquet"
res.to_parquet(out, index=False)
print(f"\nsaved: {out}")

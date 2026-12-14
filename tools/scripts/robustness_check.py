# -*- coding: utf-8 -*-
"""平台破位最优格稳健性检验：
1. 统计显著性（t 检验 + bootstrap 置信区间）
2. 收益集中度（最好5笔贡献占比 / 去掉最好10%后均值）
3. 对齐基线：全部 3352 龙头候选无脑次日开盘买、持有3日（信号是否真的加分）
4. 逐年样本与胜率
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
panel = panel[pd.to_numeric(panel["tradestatus"], errors="coerce").fillna(1) == 1]
panel = panel.sort_values(["code6", "date"]).reset_index(drop=True)
g = panel.groupby("code6")
panel["buy_px"] = g["open"].shift(-1)
panel["sell3"] = g["close"].shift(-3)

panel_by_code = {c: grp.sort_values("date").reset_index(drop=True)
                 for c, grp in panel.groupby("code6")}
cands = pd.read_parquet(ROOT / "data" / "events" / "candidates_filtered.parquet")
cands["date"] = pd.to_datetime(cands["date"])

# ========== 重新生成最优格信号（vc=0.8, bd=0.12, w=6, m=5, 非连续, 破位窗3日） ==========
sigs = []
for _, row in cands.iterrows():
    sub = panel_by_code.get(row["code6"])
    if sub is None:
        continue
    idx = sub.index[sub["date"] == row["date"]]
    if len(idx) == 0:
        continue
    pos = idx[0]
    C0, V0 = sub.iloc[pos]["close"], sub.iloc[pos]["volume"]
    if V0 <= 0:
        continue
    lo, hi = C0 * 0.88, C0 * 1.12
    plat = [j for j in range(pos + 1, min(pos + 7, len(sub)))
            if sub.iloc[j]["volume"] <= 0.8 * V0
            and lo <= sub.iloc[j]["low"] and sub.iloc[j]["high"] <= hi]
    if len(plat) < 5:
        continue
    plat_high = max(sub.iloc[j]["high"] for j in plat)
    for j in range(plat[-1] + 1, min(plat[-1] + 4, len(sub))):
        if sub.iloc[j]["close"] > plat_high:
            sigs.append({"code6": row["code6"], "signal_date": sub.iloc[j]["date"],
                         "year": sub.iloc[j]["date"].year})
            break

sig_df = pd.DataFrame(sigs)
print(f"最优格信号: {len(sig_df)}")

b = sig_df.merge(panel[["code6", "date", "buy_px", "sell3"]],
                 left_on=["code6", "signal_date"], right_on=["code6", "date"],
                 how="inner").dropna(subset=["buy_px", "sell3"])
b["ret"] = b["sell3"] / b["buy_px"] - 1
r = b["ret"].dropna()
n = len(r)

# 1. 显著性
t_stat = r.mean() / (r.std(ddof=1) / np.sqrt(n))
# scipy 未安装，用正态近似 p 值（n=56，t 与正态差异很小），bootstrap CI 为主证据
p_two = 2 * (1 - 0.5 * (1 + math.erf(abs(t_stat) / np.sqrt(2))))
rng = np.random.default_rng(42)
boot = rng.choice(r, size=(2000, n), replace=True).mean(axis=1)
ci_lo, ci_hi = np.percentile(boot, [2.5, 97.5])

# 2. 集中度
ranked = r.sort_values(ascending=False)
top5_share = ranked.iloc[:5].sum() / r.sum() if r.sum() != 0 else float("nan")
trim10 = ranked.iloc[: int(n * 0.1)]
trimmed_mean = r.drop(trim10.index).mean()

# 3. 基线：全部候选无脑买
base = cands.merge(panel[["code6", "date", "buy_px", "sell3"]],
                   left_on=["code6", "date"], right_on=["code6", "date"],
                   how="inner").dropna(subset=["buy_px", "sell3"])
base = base[base["date"] > pd.Timestamp("2021-12-31")]  # 与信号样本同窗口
base["ret"] = base["sell3"] / base["buy_px"] - 1
br = base["ret"].dropna()

# 4. 逐年
yearly = b.groupby("year")["ret"].agg(["count", "mean"]).rename(
    columns={"count": "n", "mean": "avg"})
yearly["win"] = b.groupby("year")["ret"].apply(lambda s: (s > 0).mean())

print("\n=== 最优格稳健性（vc=0.8, bd=0.12, w=6, m=5；持有3日） ===")
print(f"n={n}, 均值={r.mean()*100:+.2f}%, 中位={r.median()*100:+.2f}%, 胜率={(r>0).mean()*100:.1f}%")
print(f"t={t_stat:.2f}, p={p_two:.4f}, bootstrap 95%CI=[{ci_lo*100:+.2f}%, {ci_hi*100:+.2f}%]")
print(f"最好5笔贡献占比={top5_share*100:.0f}%, 去顶10%后均值={trimmed_mean*100:+.2f}%")
print(f"基线(全部候选无脑买3日): n={len(br)}, 均值={br.mean()*100:+.2f}%, 胜率={(br>0).mean()*100:.1f}%")
print(f"信号 vs 基线超额: {(r.mean()-br.mean())*100:+.2f}%")
print("\n逐年:")
print(yearly.to_string())

out = ROOT / "results" / "robustness_check.parquet"
yearly.reset_index().to_parquet(out, index=False)
print(f"\nsaved: {out}")

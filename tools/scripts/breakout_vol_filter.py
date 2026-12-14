# -*- coding: utf-8 -*-
"""平台破位最优格 + 破位日量能确认过滤

假设：真突破日成交量应显著放大（>= 平台日均量的 k 倍），
过滤掉缩量假突破，压平右偏分布、提升显著性。
对照：不过滤 / k=1.2 / 1.5 / 2.0 / 2.5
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

# 生成带平台均量的信号
raw = []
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
    plat_avg_vol = sub.iloc[plat]["volume"].mean()
    for j in range(plat[-1] + 1, min(plat[-1] + 4, len(sub))):
        if sub.iloc[j]["close"] > plat_high:
            raw.append({"code6": row["code6"], "signal_date": sub.iloc[j]["date"],
                        "break_vol": sub.iloc[j]["volume"],
                        "plat_avg_vol": plat_avg_vol})
            break

sig_df = pd.DataFrame(raw)
print(f"基础信号: {len(sig_df)}")

b = sig_df.merge(panel[["code6", "date", "buy_px", "sell3"]],
                 left_on=["code6", "signal_date"], right_on=["code6", "date"],
                 how="inner").dropna(subset=["buy_px", "sell3"])
b["ret"] = b["sell3"] / b["buy_px"] - 1
b["vol_ratio"] = b["break_vol"] / b["plat_avg_vol"]

rows = []
for k, label in ((0, "不过滤"), (1.2, "k=1.2"), (1.5, "k=1.5"), (2.0, "k=2.0"), (2.5, "k=2.5")):
    if k == 0:
        s = b.copy()
    else:
        s = b[b["vol_ratio"] >= k].copy()
    if len(s) == 0:
        continue
    r = s["ret"]
    n = len(r)
    t_stat = r.mean() / (r.std(ddof=1) / np.sqrt(n))
    p_two = 2 * (1 - 0.5 * (1 + math.erf(abs(t_stat) / np.sqrt(2))))
    ranked = r.sort_values(ascending=False)
    top5_share = ranked.iloc[:5].sum() / r.sum() if r.sum() != 0 else float("nan")
    trimmed = ranked.iloc[: max(1, int(n * 0.1))]
    trim_mean = r.drop(trimmed.index).mean()
    yearly = s.groupby(s["signal_date"].dt.year)["ret"].mean()
    rows.append({"filter": label, "n": n, "avg": r.mean(), "med": r.median(),
                 "win": (r > 0).mean(), "t": t_stat, "p": p_two,
                 "top5_share": top5_share, "trim_mean": trim_mean,
                 "yearly_pos": int((yearly > 0).sum()), "yearly_n": len(yearly),
                 "vol_ratio_med": s["vol_ratio"].median()})

res = pd.DataFrame(rows)
print("\n=== 破位日量能过滤（持有3日） ===")
print(res[["filter", "n", "avg", "med", "win", "t", "p", "top5_share", "trim_mean",
           "yearly_pos", "yearly_n"]]
      .assign(avg=lambda d: d["avg"] * 100, med=lambda d: d["med"] * 100,
              trim_mean=lambda d: d["trim_mean"] * 100)
      .to_string(index=False))
for _, r in res.iterrows():
    k = 0 if r["filter"] == "不过滤" else float(r["filter"][2:])
    s = b if k == 0 else b[b["vol_ratio"] >= k]
    yr = s.groupby(s["signal_date"].dt.year)["ret"].mean()
    print(f"  {r['filter']} 逐年: " + ", ".join(f"{y}: {v*100:+.2f}%" for y, v in yr.items()))

out = ROOT / "results" / "breakout_vol_filter.parquet"
res.to_parquet(out, index=False)
print(f"\nsaved: {out}")

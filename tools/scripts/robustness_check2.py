# -*- coding: utf-8 -*-
"""平台破位 w=10 变体（197 信号）稳健性检验
vc=0.8, bd=0.12, w=10, m=5, 非连续, 破位窗3日
"""
import math
import sys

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
panel["sell5"] = g["close"].shift(-5)

panel_by_code = {c: grp.sort_values("date").reset_index(drop=True)
                 for c, grp in panel.groupby("code6")}
cands = pd.read_parquet(ROOT / "data" / "events" / "candidates_filtered.parquet")
cands["date"] = pd.to_datetime(cands["date"])

VC, BD, WIN, MIN_DAYS = 0.8, 0.12, 10, 5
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
    lo, hi = C0 * (1 - BD), C0 * (1 + BD)
    plat = [j for j in range(pos + 1, min(pos + 1 + WIN, len(sub)))
            if sub.iloc[j]["volume"] <= VC * V0
            and lo <= sub.iloc[j]["low"] and sub.iloc[j]["high"] <= hi]
    if len(plat) < MIN_DAYS:
        continue
    plat_high = max(sub.iloc[j]["high"] for j in plat)
    for j in range(plat[-1] + 1, min(plat[-1] + 4, len(sub))):
        if sub.iloc[j]["close"] > plat_high:
            sigs.append({"code6": row["code6"], "signal_date": sub.iloc[j]["date"]})
            break

sig_df = pd.DataFrame(sigs)
print(f"w=10 信号: {len(sig_df)}")

b = sig_df.merge(panel[["code6", "date", "buy_px", "sell3", "sell5"]],
                 left_on=["code6", "signal_date"], right_on=["code6", "date"],
                 how="inner").dropna(subset=["buy_px"])

out_rows = []
for hold, col in ((3, "sell3"), (5, "sell5")):
    s = b.dropna(subset=[col]).copy()
    s["ret"] = s[col] / s["buy_px"] - 1
    r = s["ret"]
    n = len(r)
    t_stat = r.mean() / (r.std(ddof=1) / np.sqrt(n))
    p_two = 2 * (1 - 0.5 * (1 + math.erf(abs(t_stat) / np.sqrt(2))))
    rng = np.random.default_rng(42)
    boot = rng.choice(r, size=(2000, n), replace=True).mean(axis=1)
    ci_lo, ci_hi = np.percentile(boot, [2.5, 97.5])
    ranked = r.sort_values(ascending=False)
    top5_share = ranked.iloc[:5].sum() / r.sum() if r.sum() != 0 else float("nan")
    trimmed = ranked.iloc[: max(1, int(n * 0.1))]
    trim_mean = r.drop(trimmed.index).mean()
    yearly = s.groupby(s["signal_date"].dt.year)["ret"].agg(["count", "mean"])
    yearly["win"] = s.groupby(s["signal_date"].dt.year)["ret"].apply(lambda x: (x > 0).mean())
    print(f"\n=== 持有{hold}日 ===")
    print(f"n={n}, 均值={r.mean()*100:+.2f}%, 中位={r.median()*100:+.2f}%, 胜率={(r>0).mean()*100:.1f}%")
    print(f"t={t_stat:.2f}, p={p_two:.4f}, bootstrap 95%CI=[{ci_lo*100:+.2f}%, {ci_hi*100:+.2f}%]")
    print(f"top5占比={top5_share*100:.0f}%, 去顶10%后均值={trim_mean*100:+.2f}%")
    print("逐年:")
    print(yearly.to_string())
    out_rows.append({"hold": hold, "n": n, "avg": r.mean(), "med": r.median(),
                     "win": (r > 0).mean(), "t": t_stat, "p": p_two,
                     "ci_lo": ci_lo, "ci_hi": ci_hi,
                     "top5_share": top5_share, "trim_mean": trim_mean})

out = ROOT / "results" / "robustness_w10.parquet"
pd.DataFrame(out_rows).to_parquet(out, index=False)
print(f"\nsaved: {out}")

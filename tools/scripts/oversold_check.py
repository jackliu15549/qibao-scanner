# -*- coding: utf-8 -*-
"""超跌首阳稳健性检验：显著性 / 集中度 / 逐年明细 / 去顶"""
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
panel = panel[pd.to_numeric(panel["tradestatus"], errors="coerce").fillna(1) == 1]
panel = panel.sort_values(["code6", "date"]).reset_index(drop=True)
G = panel.groupby("code6", sort=False)


def shif(col, n):
    return G[col].shift(n).reset_index(level=0, drop=True)


panel["buy_px"] = shif("open", -1)
panel["sell1"] = shif("close", -1)
panel["sell3"] = shif("close", -3)
panel["sell5"] = shif("close", -5)
panel["vol20"] = G["volume"].rolling(20, min_periods=10).mean().reset_index(level=0, drop=True)

down4 = (panel["close"] < shif("close", 1)) & (shif("close", 1) < shif("close", 2)) \
        & (shif("close", 2) < shif("close", 3))
panel["down4"] = down4
prev_down4 = G["down4"].shift(1).reset_index(level=0, drop=True)

sig = prev_down4 & (panel["close"] > panel["open"]) \
      & (panel["close"] >= shif("close", 1) * 1.01) \
      & (panel["volume"] >= 1.3 * panel["vol20"])

b = panel.loc[sig, ["code6", "date", "buy_px", "sell1", "sell3", "sell5"]].dropna(
    subset=["buy_px"])
print(f"超跌首阳信号: {len(b)}")

out = []
for hold, col in ((1, "sell1"), (3, "sell3"), (5, "sell5")):
    s = b.dropna(subset=[col]).copy()
    s["ret"] = s[col] / s["buy_px"] - 1
    r = s["ret"]
    n = len(r)
    t_stat = r.mean() / (r.std(ddof=1) / np.sqrt(n))
    p_two = 2 * (1 - 0.5 * (1 + math.erf(abs(t_stat) / np.sqrt(2))))
    rng = np.random.default_rng(7)
    boot = rng.choice(r, size=(2000, n), replace=True).mean(axis=1)
    ci_lo, ci_hi = np.percentile(boot, [2.5, 97.5])
    ranked = r.sort_values(ascending=False)
    top5 = ranked.iloc[:5].sum() / r.sum() if r.sum() != 0 else np.nan
    trimmed = ranked.iloc[: max(1, int(n * 0.1))]
    trim_mean = r.drop(trimmed.index).mean()
    yr = s.groupby(s["date"].dt.year)["ret"].agg(["count", "mean"])
    yr["win"] = s.groupby(s["date"].dt.year)["ret"].apply(lambda x: (x > 0).mean())
    print(f"\n=== 持有{hold}日 ===")
    print(f"n={n}, 均值={r.mean()*100:+.2f}%, 中位={r.median()*100:+.2f}%, "
          f"胜率={(r>0).mean()*100:.1f}%")
    print(f"t={t_stat:.2f}, p={p_two:.4f}, bootstrap 95%CI=[{ci_lo*100:+.2f}%, {ci_hi*100:+.2f}%]")
    print(f"top5占比={top5*100:.0f}%, 去顶10%后均值={trim_mean*100:+.2f}%")
    print(yr.to_string())
    out.append({"hold": hold, "n": n, "avg": r.mean(), "med": r.median(),
                "win": (r > 0).mean(), "t": t_stat, "p": p_two,
                "ci_lo": ci_lo, "ci_hi": ci_hi, "top5": top5, "trim": trim_mean})

pd.DataFrame(out).to_parquet(ROOT / "results" / "oversold_check.parquet", index=False)
print("\nsaved")

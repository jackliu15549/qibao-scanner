# -*- coding: utf-8 -*-
"""参数敏感性扫描：量比窗口 × 偏移窗口 × ST剔除 网格
- 依赖 data/min5/min5_cache.parquet（fetch_min5_cache.py 产出），零网络
- 每组参数：fakefall_detect 判定信号 → 事件回测指标
- 输出 results/sweep_grid.parquet + 控制台排序表
"""
import subprocess
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
PY = ROOT / "tools" / "venv" / "Scripts" / "python.exe"

GRID = [
    # (vol_lo, vol_hi, min_off, max_off, exclude_st, max_dd, next_vol_cap)
    (0.30, 0.40, 3, 7, 1, 1.00, 99.0),   # 旧基线（新条件关闭）
    (0.30, 0.40, 3, 5, 1, 1.00, 99.0),   # 旧最优格（新条件关闭）
    (0.30, 0.40, 3, 7, 1, 0.10, 1.5),   # 新条件：dd10% + 次日量1.5×
    (0.30, 0.40, 3, 5, 1, 0.10, 1.5),   # 新条件 on 旧最优格
    (0.25, 0.35, 3, 7, 1, 0.10, 1.5),   # 新条件 on 次优格
    (0.30, 0.40, 3, 7, 1, 0.05, 1.2),   # 更严：dd5% + 次日量1.2×
    (0.30, 0.40, 3, 7, 1, 0.15, 1.5),   # 更宽：dd15%
    (0.25, 0.50, 3, 7, 1, 0.10, 1.5),   # 宽量比 + 新条件
]

# 面板（买入/卖出价，一次加载）
panel = pd.concat([pd.read_parquet(f) for f in
                   sorted((ROOT / "data" / "daily").glob("ts_code=*.parquet"))],
                  ignore_index=True)
panel["date"] = pd.to_datetime(panel["date"])
panel["code6"] = panel["code"].str[-6:]
panel["open"] = pd.to_numeric(panel["open"])
panel["close"] = pd.to_numeric(panel["close"])
if "tradestatus" in panel.columns:
    panel = panel[pd.to_numeric(panel["tradestatus"], errors="coerce").fillna(1) == 1]
panel = panel.sort_values(["code6", "date"]).reset_index(drop=True)
g = panel.groupby("code6")
panel["buy_px"] = g["open"].shift(-1)
panel["sell1"] = g["close"].shift(-1)
panel["sell3"] = g["close"].shift(-3)
panel["sell5"] = g["close"].shift(-5)
print(f"panel loaded: {len(panel)} rows")


def backtest(sig_df):
    """信号表 → 三档持有期指标"""
    b = sig_df.copy()
    b["code6"] = b["ts_code"].str[:6]
    b = b.merge(panel[["code6", "date", "buy_px", "sell1", "sell3", "sell5"]],
                left_on=["code6", "signal_date"], right_on=["code6", "date"],
                how="inner").dropna(subset=["buy_px"])
    rows = []
    for n, col in ((1, "sell1"), (3, "sell3"), (5, "sell5")):
        r = b.dropna(subset=[col])
        if len(r) == 0:
            continue
        r = r.assign(ret=r[col] / r["buy_px"] - 1)
        wins = (r["ret"] > 0).sum()
        losses = (r["ret"] < 0).sum()
        avg_win = r.loc[r["ret"] > 0, "ret"].mean() if wins else 0.0
        avg_loss = abs(r.loc[r["ret"] < 0, "ret"].mean()) if losses else 0.0
        rows.append({"hold": n, "n": len(r),
                     "win": round(wins / len(r), 4),
                     "avg": round(r["ret"].mean(), 4),
                     "med": round(r["ret"].median(), 4),
                     "plr": round(avg_win / avg_loss, 3) if avg_loss > 0 else 99.0})
    return pd.DataFrame(rows)


results = []
for (lo, hi, mo, mx, st, dd, nvc) in GRID:
    tag = (f"v{lo:.2f}_{hi:.2f}_o{mo}_{mx}"
           + ("_nost" if st else "")
           + f"_dd{dd:.2f}_nv{nvc:.1f}")
    r = subprocess.run([PY, str(ROOT / "tools" / "scripts" / "fakefall_detect.py"),
                        str(lo), str(hi), str(mo), str(mx), str(st),
                        str(dd), str(nvc)],
                       cwd=ROOT, capture_output=True, text=True)
    if r.returncode != 0:
        print(f"FAIL {tag}: {r.stderr[-200:]}")
        continue
    sig_df = pd.read_parquet(ROOT / "data" / "events" / f"fakefall_signals_{tag}.parquet")
    if len(sig_df) == 0:
        print(f"{tag}: 0 signals")
        continue
    m = backtest(sig_df)
    if len(m) == 0:
        print(f"{tag}: signals={len(sig_df)}, 回测无有效样本")
        continue
    for _, row in m.iterrows():
        results.append({"vol": f"[{lo:.2f},{hi:.2f}]", "off": f"[{mo},{mx}]",
                        "dd": f"≤{dd*100:.0f}%", "nv": f"≤{nvc:.1f}×",
                        "st_excluded": bool(st), "hold": int(row["hold"]),
                        "n": int(row["n"]), "win": row["win"], "avg": row["avg"],
                        "med": row["med"], "plr": row["plr"]})
    best = m.loc[m["avg"].idxmax()]
    print(f"{tag}: signals={len(sig_df)}, 最优持有{int(best['hold'])}日 "
          f"胜率{best['win']*100:.0f}% 平均{best['avg']*100:+.2f}%")

grid = pd.DataFrame(results)
grid = grid.sort_values("avg", ascending=False)
out = ROOT / "results" / "sweep_grid2.parquet"
grid.to_parquet(out, index=False)

print("\n=== 参数网格 v2（含新条件，按平均收益降序） ===")
display = grid.drop_duplicates(["vol", "off", "dd"], keep="first").head(12)
print(display[["vol", "off", "dd", "nv", "n", "win", "avg", "med", "plr"]]
      .to_string(index=False))
print(f"\nsaved: {out}")

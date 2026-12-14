# -*- coding: utf-8 -*-
"""平台破位（弹簧蓄力）信号族：严格/放宽两版 + 参数网格 + 稳健性检查

严格版（signal_families.py 原逻辑）：首板后 5-10 日**连续**缩量横盘
  （量<=60%首板量、价格在 C0x[0.92,1.08]）→ 破平台上沿
放宽版：8 日窗口内**非连续** >=5 日满足（量<=80%首板量、价格 C0x[0.88,1.12]）
  → 平台高=窗口内满足日的最高价 → 之后 3 日内 close>平台高 触发

买入=信号日下一交易日开盘；卖出=持有 N 日后收盘（N=1/3/5）
稳健性：逐年分布 / 去掉最好5笔后的平均 / 中位 vs 均值（右偏检验）
"""
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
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

panel_by_code = {code: grp.sort_values("date").reset_index(drop=True)
                 for code, grp in panel.groupby("code6")}

cands = pd.read_parquet(ROOT / "data" / "events" / "candidates_filtered.parquet")
cands["date"] = pd.to_datetime(cands["date"])
print(f"panel: {len(panel)} rows | candidates: {len(cands)}")


# ========== 信号生成（参数化） ==========
def gen_signals(vol_cap, band, win_days, min_days, consecutive, break_days):
    """放宽平台破位：win_days 窗口内 >=min_days 日满足缩量横盘 → 破位"""
    sigs = []
    for _, row in cands.iterrows():
        code6 = row["code6"]
        sub = panel_by_code.get(code6)
        if sub is None:
            continue
        idx = sub.index[sub["date"] == row["date"]]
        if len(idx) == 0:
            continue
        pos = idx[0]
        C0 = sub.iloc[pos]["close"]
        V0 = sub.iloc[pos]["volume"]
        if V0 <= 0:
            continue
        lo, hi = C0 * (1 - band), C0 * (1 + band)
        plat = []
        for j in range(pos + 1, min(pos + 1 + win_days, len(sub))):
            r = sub.iloc[j]
            ok = r["volume"] <= vol_cap * V0 and lo <= r["low"] and r["high"] <= hi
            if not ok:
                if consecutive:
                    break  # 连续版：平台中断即结束
                continue  # 非连续版：只跳过该日
            plat.append(j)
        if len(plat) < min_days:
            continue
        plat_high = max(sub.iloc[j]["high"] for j in plat)
        for j in range(plat[-1] + 1, min(plat[-1] + 1 + break_days, len(sub))):
            if sub.iloc[j]["close"] > plat_high:
                sigs.append({"ts_code": row["ts_code"], "code6": code6,
                             "first_date": row["date"],
                             "signal_date": sub.iloc[j]["date"]})
                break
    return pd.DataFrame(sigs)


# ========== 回测 ==========
def backtest(sig_df, family):
    b = sig_df.copy()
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
        # 稳健性：去掉最好5笔
        r_sorted = r.sort_values("ret", ascending=False)
        trimmed = r_sorted.iloc[5:]
        rows.append({"family": family, "hold": n, "n": len(r),
                     "win": round(wins / len(r), 4),
                     "avg": round(r["ret"].mean(), 4),
                     "med": round(r["ret"].median(), 4),
                     "plr": round(avg_win / avg_loss, 3) if avg_loss > 0 else 99.0,
                     "avg_trim5": round(trimmed["ret"].mean(), 4) if len(trimmed) else None,
                     "yearly": {str(y): round(v * 100, 2)
                                for y, v in r.groupby(r["signal_date"].dt.year)["ret"].mean().items()}})
    return pd.DataFrame(rows)


def report(name, sig_df):
    if len(sig_df) == 0:
        print(f"{name}: 0 信号")
        return None
    m = backtest(sig_df, name)
    best = m[m["hold"] == 3]
    if len(best) == 0:
        best = m
    b = best.iloc[0]
    print(f"\n{name}: {len(sig_df)} 信号")
    for _, r in m.iterrows():
        trim = f"{r['avg_trim5']*100:+.2f}%" if r["avg_trim5"] is not None else "n/a"
        print(f"  持有{int(r['hold'])}日: n={int(r['n'])}, 胜率={r['win']*100:.1f}%, "
              f"平均={r['avg']*100:+.2f}%, 中位={r['med']*100:+.2f}%, "
              f"盈亏比={r['plr']:.2f}, 去顶5笔={trim}")
    y = b["yearly"]
    print("  逐年(持有3日): " + ", ".join(f"{k}: {v:+.2f}%" for k, v in y.items()))
    return m


if __name__ == "__main__":
    rows = []

    # 严格版（对照）
    m = report("平台破位(严格)", gen_signals(0.6, 0.08, 10, 5, True, 3))
    if m is not None:
        rows.append(m)

    # 放宽版（summary 中的赢家配置）
    m = report("平台破位(放宽)", gen_signals(0.8, 0.12, 8, 5, False, 3))
    if m is not None:
        rows.append(m)

    # 参数网格：围绕放宽版做敏感性
    grid = [
        (0.7, 0.10, 8, 5),
        (0.8, 0.10, 8, 5),
        (0.8, 0.12, 6, 5),
        (0.8, 0.12, 8, 6),
        (0.8, 0.12, 10, 5),
        (0.9, 0.12, 8, 5),
        (0.8, 0.14, 8, 5),
    ]
    for vc, bd, wd, md in grid:
        sig = gen_signals(vc, bd, wd, md, False, 3)
        m = report(f"平台破位(vc={vc},bd={bd},w={wd},m={md})", sig)
        if m is not None:
            rows.append(m)

    all_res = pd.concat([r for r in rows if r is not None], ignore_index=True)
    out = ROOT / "results" / "platform_breakout.parquet"
    all_res.to_parquet(out, index=False)

    print("\n=== 汇总（持有3日，按平均降序） ===")
    h3 = all_res[all_res["hold"] == 3].sort_values("avg", ascending=False)
    print(h3[["family", "n", "win", "avg", "med", "plr", "avg_trim5"]].to_string(index=False))
    print(f"\nsaved: {out}")

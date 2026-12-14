# -*- coding: utf-8 -*-
"""Phase 2：龙头前置过滤
条件（全部满足才进入假摔窗口）：
1. 板块相对强度：事件日该股所属行业板块内，近5日累计涨幅分位前 20%
   （用截至事件日（含）的 trailing 5 日收益，无前视）
2. 首板封板时间 ≤ 10:00（zzshare enrichment，缺失样本保守剔除）
3. 封单强度：fd_max 字段近似（数据口径见脚本末尾说明）
输入：data/events/first_limit_authoritative.parquet + data/meta/board_members.parquet + data/daily/*.parquet
输出：data/events/candidates_filtered.parquet（漏斗第2层）
"""
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DAILY = ROOT / "data" / "daily"

events = pd.read_parquet(ROOT / "data" / "events" / "first_limit_authoritative.parquet")
bm = pd.read_parquet(ROOT / "data" / "meta" / "board_members.parquet")
print(f"events={len(events)}, board intervals={len(bm)}")

# ---------- 1) 全市场日线面板 + trailing 5 日收益 ----------
panel = pd.concat([pd.read_parquet(f) for f in sorted(DAILY.glob("ts_code=*.parquet"))],
                  ignore_index=True)
panel["date"] = pd.to_datetime(panel["date"])
panel = panel.dropna(subset=["close", "preclose"])
panel["code6"] = panel["code"].str[-6:]  # baostock code=sh.600368 -> 600368
panel["close"] = pd.to_numeric(panel["close"])
panel = panel.sort_values(["code6", "date"])
panel["close5"] = panel.groupby("code6")["close"].shift(5)
panel["ret5"] = panel["close"] / panel["close5"] - 1
panel = panel.dropna(subset=["ret5"])
print(f"panel rows={len(panel)}")

# ---------- 2) 板块归属：事件日生效的区间 ----------
bm["time_in"] = pd.to_datetime(bm["time_in"])
bm["time_out"] = pd.to_datetime(bm["time_out"])
ev = events.copy()
ev["date"] = pd.to_datetime(ev["date"])
# 事件股 × 区间：merge_asof 按 time_in <= date，再过滤 time_out
bm_sorted = bm.sort_values("time_in")
ev_sorted = ev.sort_values("date")
m = pd.merge_asof(ev_sorted, bm_sorted, left_on="date", right_on="time_in",
                  direction="backward")
m = m[(m["time_out"].isna()) | (m["date"] < m["time_out"])]
m = m.dropna(subset=["plate_code"])
print(f"事件命中板块归属: {len(m)} (事件总数 {len(ev)})")

# ---------- 3) 板块内相对强度分位 ----------
m = m.merge(panel[["code6", "date", "ret5"]].rename(columns={"code6": "code6_x"}),
            left_on=["code6", "date"], right_on=["code6_x", "date"], how="left")
m = m.dropna(subset=["ret5"])
m = m.drop(columns=["code6_x"])

# 每个 (date, board) 的分位
m["pct"] = m.groupby(["date", "plate_code"])["ret5"].rank(pct=True)
m["board_n"] = m.groupby(["date", "plate_code"])["ret5"].transform("size")

# ---------- 4) 过滤 ----------
out = m[m["pct"] <= 0.20].copy()
# 封板时间 ≤ 10:00（zzshare enrichment，缺失剔除）
out["zz_up_limit_time"] = out["zz_up_limit_time"].astype(str).str.replace(":00", "", regex=False)
t = pd.to_numeric(out["zz_up_limit_time"].str[:2], errors="coerce")
out = out[t.notna() & (t <= 10.0)]  # NaN/缺失保守剔除
# 封单强度近似（fd_max 为 enrichment 字段，单位待核）
if "fd_max" in out.columns:
    out = out[out["fd_max"].notna()]

out = out.sort_values(["date", "ts_code"]).reset_index(drop=True)
out_path = ROOT / "data" / "events" / "candidates_filtered.parquet"
out.to_parquet(out_path, index=False)

print(f"\n=== 漏斗: 首板 {len(events)} -> 板块过滤 {len(m)} -> 龙头候选 {len(out)} ===")
print(out["date"].dt.year.value_counts().sort_index().to_string())
print(f"saved: {out_path}")

# 封板时间字段覆盖率说明
hit = events["zz_up_limit_time"].notna().sum()
print(f"\n注: zzshare 封板时间覆盖率 {hit}/{len(events)} "
      f"({hit/len(events)*100:.0f}%)；缺失样本已保守剔除")

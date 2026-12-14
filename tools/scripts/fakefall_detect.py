# -*- coding: utf-8 -*-
"""假摔信号判定（读分钟缓存，参数化）
用法: python fakefall_detect.py [vol_lo] [vol_hi] [min_off] [max_off] [exclude_st] [max_dd] [next_vol_cap]
默认: 0.30 0.40 3 7 1 0.10 1.5
- 条件1: 当日成交量/首板日成交量 ∈ [vol_lo, vol_hi]
- 条件2: 收盘价 ≥ 首板最低价
- 条件3: 距首板 [min_off, max_off] 个交易日
- 条件4(附加): 窗口内不放量跌破首板最低价
- 条件5(新): 信号日收盘 ≥ 首板收盘×(1-max_dd)——防止"股价已涨飞、最低价条件失效"
- 条件6(新): 信号次日成交量 ≤ next_vol_cap×首板量——过滤派发（603813 案例：次日量 2.9×首板量）
- exclude_st=1 时剔除 ST 事件
输入: data/min5/min5_cache.parquet + data/events/candidates_filtered.parquet
输出: data/events/fakefall_signals_<params>.parquet
"""
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]

VOL_LO = float(sys.argv[1]) if len(sys.argv) > 1 else 0.30
VOL_HI = float(sys.argv[2]) if len(sys.argv) > 2 else 0.40
MIN_OFF = int(sys.argv[3]) if len(sys.argv) > 3 else 3
MAX_OFF = int(sys.argv[4]) if len(sys.argv) > 4 else 7
EXCLUDE_ST = int(sys.argv[5]) if len(sys.argv) > 5 else 1
MAX_DD = float(sys.argv[6]) if len(sys.argv) > 6 else 0.10
NEXT_VOL_CAP = float(sys.argv[7]) if len(sys.argv) > 7 else 1.5

cache = pd.read_parquet(ROOT / "data" / "min5" / "min5_cache.parquet")
cands = pd.read_parquet(ROOT / "data" / "events" / "candidates_filtered.parquet")
cands["date"] = pd.to_datetime(cands["date"])
if EXCLUDE_ST and "is_st" in cands.columns:
    cands = cands[pd.to_numeric(cands["is_st"], errors="coerce").fillna(0) == 0]

keys = cands[["ts_code", "date"]].drop_duplicates()
print(f"cache={len(cache)} 行, candidates(参数后)={len(cands)}, events={len(keys)}")

signals = []
for _, row in keys.iterrows():
    sub = cache[(cache["ts_code"] == row["ts_code"])
                & (cache["first_date"] == row["date"])]
    if len(sub) == 0:
        continue
    d0 = row["date"]
    d0_rows = sub.loc[sub["date"] == d0]
    base_vol = d0_rows["volume"].sum()
    base_low = d0_rows["low"].min()
    base_close = d0_rows["close"].iloc[-1] if len(d0_rows) else None  # 首板收盘
    # 缓存缺首板日分钟数据（baostock 部分窗口缺早期日）→ 无法判定，跳过
    if base_vol <= 0 or pd.isna(base_low) or base_close is None:
        continue
    # 窗口内各交易日成交量与收盘
    daily = sub.groupby("date").agg(vol=("volume", "sum"),
                                   close=("close", "last")).reset_index()
    daily = daily.sort_values("date")
    d0_pos = daily.index[daily["date"] == d0]
    if len(d0_pos) == 0:
        continue
    d0_pos = d0_pos[0]
    sig = None
    for off in range(d0_pos + 1, len(daily)):
        if not (MIN_OFF <= off - d0_pos <= MAX_OFF):
            continue
        dv = daily.iloc[off]
        ratio = dv["vol"] / base_vol
        if not (VOL_LO <= ratio <= VOL_HI):
            continue
        if dv["close"] < base_low:
            continue
        # 条件5：信号日收盘未涨飞（≥ 首板收盘×(1-max_dd)）；MAX_DD<0 关闭
        if MAX_DD >= 0 and dv["close"] < base_close * (1 - MAX_DD):
            continue
        # 条件5b（pullback 模式，MAX_DD<0 时启用）：收盘须回落到首板收盘之下（真·假摔）
        if MAX_DD < 0 and dv["close"] > base_close:
            continue
        # 附加：窗口内（含当日）放量跌破
        win = sub[(sub["date"] >= d0) & (sub["date"] <= dv["date"])]
        breach = (win["low"] < base_low) & (win["volume"] > base_vol / 48 * 3)
        if breach.any():
            continue
        # 条件6：信号次日不放量（过滤派发）；nv>=99 视为关闭；次日不在缓存则保守剔除
        if NEXT_VOL_CAP < 99:
            nxt = sub[sub["date"] > dv["date"]]
            if len(nxt) == 0:
                continue  # 无法验证次日，保守剔除
            if nxt["volume"].sum() > NEXT_VOL_CAP * base_vol:
                continue
        sig = dv["date"]
        break
    if sig is not None:
        signals.append({"ts_code": row["ts_code"], "first_date": d0,
                        "signal_date": sig, "base_low": base_low,
                        "base_close": base_close, "base_vol": base_vol})

sig_df = pd.DataFrame(signals)
tag = (f"v{VOL_LO:.2f}_{VOL_HI:.2f}_o{MIN_OFF}_{MAX_OFF}"
       + ("_nost" if EXCLUDE_ST else "")
       + f"_dd{MAX_DD:.2f}_nv{NEXT_VOL_CAP:.1f}")
out = ROOT / "data" / "events" / f"fakefall_signals_{tag}.parquet"
sig_df.to_parquet(out, index=False)
print(f"=== 假摔信号 {len(sig_df)} -> {out} ===")
if len(sig_df):
    print(sig_df["signal_date"].dt.year.value_counts().sort_index().to_string())

# -*- coding: utf-8 -*-
"""大牛股启动前特征分析
1. 全市场扫描：5年内任意60日窗口涨幅 >= 50% 的股票 → 大牛股池
2. 对每只大牛股，定位启动日（60日窗口最高收益起点），提取启动前20日特征
3. 特征：量能趋势 / 价格形态 / 技术指标 / 涨停前兆 / 板块背景
4. 对比：大牛股 vs 普通股票（随机抽样）的启动前特征差异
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

# ========== 1. 找大牛股：60日窗口最大涨幅 >= 50% ==========
print("扫描大牛股...")
winners = []
for code, sub in panel.groupby("code6"):
    sub = sub.reset_index(drop=True)
    if len(sub) < 60:
        continue
    # 滑动60日窗口，找最大涨幅
    rets = sub["close"].pct_change(60)
    max_idx = rets.idxmax()
    if pd.isna(max_idx):
        continue
    max_ret = rets[max_idx]
    if max_ret >= 0.50:
        launch_date = sub.at[max_idx, "date"]
        launch_close = sub.at[max_idx, "close"]
        base_close = sub.at[max_idx - 60, "close"] if max_idx >= 60 else None
        winners.append({
            "code6": code, "launch_date": launch_date,
            "launch_close": launch_close, "base_close": base_close,
            "ret60": max_ret
        })

winners_df = pd.DataFrame(winners)
print(f"大牛股（60日涨幅>=50%）: {len(winners_df)} 只")
print(winners_df["ret60"].describe())

# ========== 2. 提取启动前20日特征 ==========
panel_by_code = {c: grp.sort_values("date").reset_index(drop=True)
                 for c, grp in panel.groupby("code6")}

def extract_features(code6, launch_date):
    sub = panel_by_code.get(code6)
    if sub is None:
        return None
    idx = sub.index[sub["date"] == launch_date]
    if len(idx) == 0:
        return None
    pos = idx[0]
    if pos < 25:  # 需要前25日数据
        return None

    pre = sub.iloc[max(0, pos - 25):pos]  # 启动前25日
    pre20 = sub.iloc[pos - 20:pos]        # 启动前20日

    # --- 量能特征 ---
    vol_pre20 = pre20["volume"].values
    vol_pre5 = pre.iloc[-5:]["volume"].values
    vol_ma20 = pre20["volume"].mean()
    vol_ma5 = pre.iloc[-5:]["volume"].mean()
    vol_ratio_5_20 = vol_ma5 / vol_ma20 if vol_ma20 > 0 else np.nan
    vol_trend = "expanding" if vol_ma5 > vol_ma20 * 1.2 else (
        "shrinking" if vol_ma5 < vol_ma20 * 0.8 else "stable")

    # --- 价格形态 ---
    c_pre20 = pre20["close"].values
    price_range = (c_pre20.max() - c_pre20.min()) / c_pre20.mean() if c_pre20.mean() > 0 else np.nan
    price_slope = np.polyfit(range(len(c_pre20)), c_pre20, 1)[0] / c_pre20.mean() if len(c_pre20) > 2 else np.nan
    # 横盘度：标准差/均值
    price_volatility = c_pre20.std() / c_pre20.mean() if c_pre20.mean() > 0 else np.nan

    # 距前高的回撤幅度
    hi_before = pre["high"].max()
    close_before = pre["close"].iloc[-1]
    drawdown_from_hi = (close_before - hi_before) / hi_before if hi_before > 0 else np.nan

    # --- 技术指标 ---
    # MACD 位置
    ema12 = pre["close"].ewm(span=12, adjust=False).mean().iloc[-1]
    ema26 = pre["close"].ewm(span=26, adjust=False).mean().iloc[-1]
    dif = ema12 - ema26
    dif_position = "above_zero" if dif > 0 else "below_zero"

    # 均线排列
    ma5 = pre["close"].rolling(5).mean().iloc[-1]
    ma10 = pre["close"].rolling(10).mean().iloc[-1]
    ma20 = pre["close"].rolling(20).mean().iloc[-1]
    ma_align = "bullish" if ma5 > ma10 > ma20 else (
        "bearish" if ma5 < ma10 < ma20 else "mixed")

    # KDJ
    hh9 = pre["high"].rolling(9).max()
    ll9 = pre["low"].rolling(9).min()
    rsv = ((pre["close"] - ll9) / (hh9 - ll9) * 100).fillna(50)
    k_val = rsv.rolling(3).mean().iloc[-1]
    d_val = rsv.rolling(3).mean().rolling(3).mean().iloc[-1]
    kdj_state = "oversold" if k_val < 20 else ("overbought" if k_val > 80 else "mid")

    # --- 涨停前兆 ---
    is_lim = (pre["close"] >= (pre["preclose"] * 1.1).round(2) - 0.011) & (pre["isST"] == 0)
    limit_count = is_lim.sum()
    last_limit_days_ago = len(pre) - 1 - pre.index[is_lim][-1] if is_lim.any() else 99

    # --- 启动日特征 ---
    launch = sub.iloc[pos]
    launch_pct = (launch["close"] / sub.iloc[pos - 1]["close"] - 1) * 100
    launch_vol_ratio = launch["volume"] / vol_ma20 if vol_ma20 > 0 else np.nan

    return {
        "code6": code6, "launch_date": launch_date, "ret60": pre.iloc[0]["close"] and 0,
        "vol_ratio_5_20": vol_ratio_5_20, "vol_trend": vol_trend,
        "price_range_20d": price_range, "price_slope": price_slope,
        "price_volatility": price_volatility, "drawdown_from_hi": drawdown_from_hi,
        "dif_position": dif_position, "ma_align": ma_align, "kdj_state": kdj_state,
        "limit_count_pre20": limit_count, "last_limit_days_ago": last_limit_days_ago,
        "launch_pct": launch_pct, "launch_vol_ratio": launch_vol_ratio,
    }

# 提取大牛股特征
print("\n提取大牛股启动前20日特征...")
win_feats = []
for _, row in winners_df.iterrows():
    f = extract_features(row["code6"], row["launch_date"])
    if f is not None:
        f["ret60"] = row["ret60"]
        win_feats.append(f)
win_feats_df = pd.DataFrame(win_feats)
print(f"有效特征: {len(win_feats_df)}/{len(winners_df)}")

# 随机对照组（同样数量）
rng = np.random.default_rng(42)
codes = panel["code6"].unique()
rand_codes = rng.choice(codes, size=min(len(win_feats_df), 500), replace=False)
rand_dates = panel[panel["code6"].isin(rand_codes)].groupby("code6")["date"].apply(
    lambda x: rng.choice(x)).values

rand_feats = []
for code6, d in zip(rand_codes, rand_dates):
    f = extract_features(code6, pd.Timestamp(d))
    if f is not None:
        rand_feats.append(f)
rand_feats_df = pd.DataFrame(rand_feats)
print(f"随机对照: {len(rand_feats_df)}")

# ========== 3. 对比统计 ==========
print("\n" + "=" * 60)
print("大牛股启动前20日特征 vs 随机对照")
print("=" * 60)

# 量能
print("\n--- 量能趋势 ---")
print(f"大牛股: {win_feats_df['vol_trend'].value_counts(normalize=True).round(3).to_dict()}")
print(f"对照组: {rand_feats_df['vol_trend'].value_counts(normalize=True).round(3).to_dict()}")

print("\n--- 量比(5日均/20日均) ---")
print(f"大牛股: 均值={win_feats_df['vol_ratio_5_20'].mean():.3f}, "
      f"中位={win_feats_df['vol_ratio_5_20'].median():.3f}")
print(f"对照组: 均值={rand_feats_df['vol_ratio_5_20'].mean():.3f}, "
      f"中位={rand_feats_df['vol_ratio_5_20'].median():.3f}")

# 价格形态
print("\n--- 价格波动(20日标准差/均值) ---")
print(f"大牛股: 均值={win_feats_df['price_volatility'].mean():.3f}, "
      f"中位={win_feats_df['price_volatility'].median():.3f}")
print(f"对照组: 均值={rand_feats_df['price_volatility'].mean():.3f}, "
      f"中位={rand_feats_df['price_volatility'].median():.3f}")

print("\n--- 距前高回撤 ---")
print(f"大牛股: 均值={win_feats_df['drawdown_from_hi'].mean():.3f}, "
      f"中位={win_feats_df['drawdown_from_hi'].median():.3f}")
print(f"对照组: 均值={rand_feats_df['drawdown_from_hi'].mean():.3f}, "
      f"中位={rand_feats_df['drawdown_from_hi'].median():.3f}")

# 技术指标
print("\n--- MACD位置 ---")
print(f"大牛股: {win_feats_df['dif_position'].value_counts(normalize=True).round(3).to_dict()}")
print(f"对照组: {rand_feats_df['dif_position'].value_counts(normalize=True).round(3).to_dict()}")

print("\n--- 均线排列 ---")
print(f"大牛股: {win_feats_df['ma_align'].value_counts(normalize=True).round(3).to_dict()}")
print(f"对照组: {rand_feats_df['ma_align'].value_counts(normalize=True).round(3).to_dict()}")

print("\n--- KDJ状态 ---")
print(f"大牛股: {win_feats_df['kdj_state'].value_counts(normalize=True).round(3).to_dict()}")
print(f"对照组: {rand_feats_df['kdj_state'].value_counts(normalize=True).round(3).to_dict()}")

# 涨停前兆
print("\n--- 启动前20日内涨停次数 ---")
print(f"大牛股: 均值={win_feats_df['limit_count_pre20'].mean():.2f}, "
      f"有涨停比例={((win_feats_df['limit_count_pre20']>0).mean()):.1%}")
print(f"对照组: 均值={rand_feats_df['limit_count_pre20'].mean():.2f}, "
      f"有涨停比例={((rand_feats_df['limit_count_pre20']>0).mean()):.1%}")

print("\n--- 启动日涨幅 ---")
print(f"大牛股: 均值={win_feats_df['launch_pct'].mean():.1f}%, "
      f"中位={win_feats_df['launch_pct'].median():.1f}%")
print(f"对照组: 均值={rand_feats_df['launch_pct'].mean():.1f}%, "
      f"中位={rand_feats_df['launch_pct'].median():.1f}%")

print("\n--- 启动日量比(相对20日均) ---")
print(f"大牛股: 均值={win_feats_df['launch_vol_ratio'].mean():.2f}, "
      f"中位={win_feats_df['launch_vol_ratio'].median():.2f}")
print(f"对照组: 均值={rand_feats_df['launch_vol_ratio'].mean():.2f}, "
      f"中位={rand_feats_df['launch_vol_ratio'].median():.2f}")

# 保存
out = ROOT / "results" / "winner_profiles.parquet"
combined = pd.concat([
    win_feats_df.assign(group="winner"),
    rand_feats_df.assign(group="random")
], ignore_index=True)
combined.to_parquet(out, index=False)
print(f"\nsaved: {out}")

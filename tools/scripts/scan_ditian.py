# -*- coding: utf-8 -*-
"""扫描沪深主板全部地天板事件，回测前置技术特征。
地天板定义: 当日最低触及跌停价(<=prev*0.9+容差) 且 收盘涨停(>=prev*1.1-容差)
"""
import pandas as pd
import numpy as np
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DAILY = ROOT / "data" / "daily"

print("加载数据...")
panel = pd.concat([pd.read_parquet(f) for f in sorted(DAILY.glob("ts_code=*.parquet"))],
                  ignore_index=True)
panel["date"] = pd.to_datetime(panel["date"])
panel["code6"] = panel["code"].str[-6:]
for c in ("open", "high", "low", "close", "preclose"):
    panel[c] = pd.to_numeric(panel[c])
panel["volume"] = pd.to_numeric(panel["volume"])
panel["pctChg"] = pd.to_numeric(panel["pctChg"])
panel = panel[pd.to_numeric(panel["tradestatus"], errors="coerce").fillna(1) == 1]
panel = panel[panel["isST"] == 0]
panel = panel[panel["code6"].str.match(r"^(00|60)\d{4}$")]
panel = panel.sort_values(["code6", "date"]).reset_index(drop=True)
G = panel.groupby("code6", sort=False)

def shif(col, n):
    return G[col].shift(n).reset_index(level=0, drop=True)

# MACD
ema12 = G["close"].ewm(span=12, adjust=False).mean().reset_index(level=0, drop=True)
ema26 = G["close"].ewm(span=26, adjust=False).mean().reset_index(level=0, drop=True)
panel["dif"] = ema12 - ema26
panel["dea"] = panel.groupby("code6")["dif"].ewm(span=9, adjust=False).mean().reset_index(level=0, drop=True)
panel["macd_hist"] = (panel["dif"] - panel["dea"]) * 2

# 均线
for w in (5, 10, 20):
    panel[f"ma{w}"] = G["close"].rolling(w, min_periods=max(3, w//2)).mean().reset_index(level=0, drop=True)
panel["vol20"] = G["volume"].rolling(20, min_periods=10).mean().reset_index(level=0, drop=True)
panel["hi20"] = G["high"].rolling(20).max().reset_index(level=0, drop=True)
panel["lo20"] = G["low"].rolling(20).min().reset_index(level=0, drop=True)

# 涨停
panel["is_lim"] = panel["close"] >= (panel["preclose"] * 1.1).round(2) - 0.011

# === 地天板检测 ===
# 当日最低 <= prev_close * 0.9 (跌停) 且 收盘 >= prev_close * 1.1 (涨停)
panel["limit_down_price"] = (panel["preclose"] * 0.9).round(2)
panel["limit_up_price"] = (panel["preclose"] * 1.1).round(2)
panel["hit_limit_down"] = panel["low"] <= panel["limit_down_price"] + 0.02
panel["hit_limit_up"] = panel["close"] >= panel["limit_up_price"] - 0.02
panel["ditian"] = panel["hit_limit_down"] & panel["hit_limit_up"]

# 只保留主板
ditian_events = panel[panel["ditian"]].copy()
print(f"地天板事件总数: {len(ditian_events)} 只次")

# 去重：同一天同一只票只算一次
ditian_events = ditian_events.drop_duplicates(subset=["code6", "date"])
print(f"去重后: {len(ditian_events)} 只次")

# === 提取前置技术特征 ===
# 地天板前一天的技术状态
panel["prev_macd_hist"] = panel.groupby("code6")["macd_hist"].shift(1)
panel["prev_dif"] = panel.groupby("code6")["dif"].shift(1)
panel["prev_dea"] = panel.groupby("code6")["dea"].shift(1)
panel["prev_ma5"] = panel.groupby("code6")["ma5"].shift(1)
panel["prev_ma10"] = panel.groupby("code6")["ma10"].shift(1)
panel["prev_ma20"] = panel.groupby("code6")["ma20"].shift(1)
panel["prev_vol_ratio"] = panel.groupby("code6")["volume"].shift(1) / panel.groupby("code6")["vol20"].shift(1)
panel["prev_hi20_ratio"] = panel.groupby("code6")["close"].shift(1) / panel.groupby("code6")["hi20"].shift(1)

# RSI6
panel["rsi6"] = panel["close"].diff().clip(lower=0).rolling(6).mean() / \
                (panel["close"].diff().abs().rolling(6).mean() + 0.001) * 100
panel["prev_rsi6"] = panel.groupby("code6")["rsi6"].shift(1)

# 近20日涨停次数（前一天视角）
panel["lim_count_20d_prev"] = panel.groupby("code6")["is_lim"].rolling(20, min_periods=1).sum().shift(1).reset_index(level=0, drop=True)

# 近5日阴线数（前一天视角）
panel["prev_down_days"] = panel.groupby("code6")["close"].shift(1) < panel.groupby("code6")["open"].shift(1)
panel["prev_down_count_5d"] = panel.groupby("code6")["prev_down_days"].rolling(5, min_periods=1).sum().shift(1).reset_index(level=0, drop=True)

# === 构建地天板事件表 ===
events = []
for _, row in ditian_events.iterrows():
    code6 = row["code6"]
    date = row["date"]
    prev_row = panel[(panel["code6"] == code6) & (panel["date"] < date)].iloc[-1] if len(panel[(panel["code6"] == code6) & (panel["date"] < date)]) > 0 else None
    
    if prev_row is None or prev_row["dif"] is None or pd.isna(prev_row["dif"]):
        continue
    
    # 地天板当天的特征
    day_low_pct = (row["low"] / row["preclose"] - 1) * 100
    day_close_pct = row["pctChg"]
    
    # 前一天特征
    prev_close = prev_row["close"]
    prev_pct = prev_row["pctChg"]
    prev_dif = prev_row["dif"]
    prev_dea = prev_row["dea"]
    prev_macd = prev_row["macd_hist"]
    prev_ma5 = prev_row["ma5"]
    prev_ma10 = prev_row["ma10"]
    prev_ma20 = prev_row["ma20"]
    prev_vol_ratio = prev_row["volume"] / prev_row["vol20"] if prev_row["vol20"] > 0 else 0
    prev_hi20_ratio = prev_close / prev_row["hi20"] * 100 if prev_row["hi20"] > 0 else 0
    prev_rsi = prev_row["rsi6"]
    prev_lim_count = prev_row["lim_count_20d_prev"] if not pd.isna(prev_row["lim_count_20d_prev"]) else 0
    prev_down_count = prev_row["prev_down_count_5d"] if not pd.isna(prev_row["prev_down_count_5d"]) else 0
    
    # 近5日涨跌幅
    sub5 = panel[(panel["code6"] == code6) & (panel["date"] <= date)].tail(5)
    if len(sub5) >= 2:
        chg5 = (sub5.iloc[-1]["close"] / sub5.iloc[0]["close"] - 1) * 100
    else:
        chg5 = 0
    
    events.append({
        "code6": code6,
        "date": date,
        "prev_date": prev_row["date"],
        "prev_close": prev_close,
        "prev_pct": prev_pct,
        "prev_dif": round(prev_dif, 3),
        "prev_dea": round(prev_dea, 3),
        "prev_macd": round(prev_macd, 3),
        "prev_ma_align": prev_ma5 > prev_ma10 > prev_ma20,
        "prev_vol_ratio": round(prev_vol_ratio, 2),
        "prev_hi20_ratio": round(prev_hi20_ratio, 1),
        "prev_rsi6": round(prev_rsi, 1),
        "prev_lim_20d": int(prev_lim_count),
        "prev_down_5d": int(prev_down_count),
        "chg5": round(chg5, 2),
        "day_low_pct": round(day_low_pct, 2),
        "day_close_pct": round(day_close_pct, 2),
    })

df = pd.DataFrame(events)
df = df.sort_values("date", ascending=False)

print(f"\n有效地天板事件: {len(df)} 只次\n")
if len(df) > 0:
    print(f"{'代码':<8} {'日期':<12} {'前收':>7} {'前日涨跌':>7} {'DIF':>7} {'DEA':>7} {'MACD柱':>7} "
          f"{'均线多头':>8} {'量比':>5} {'近高%':>6} {'RSI6':>5} {'涨停20d':>8} {'阴线5d':>7} "
          f"{'5日涨跌':>7} {'当日最低':>7} {'当日收盘':>7}")
    print("-" * 140)
    for _, r in df.head(30).iterrows():
        ma_str = "Y" if r["prev_ma_align"] else "N"
        print(f"{r['code6']:<8} {str(r['date'])[:10]:<12} {r['prev_close']:>7.2f} {r['prev_pct']:>+6.1f}% "
              f"{r['prev_dif']:>7.3f} {r['prev_dea']:>7.3f} {r['prev_macd']:>7.3f} "
              f"{ma_str:>8} {r['prev_vol_ratio']:>5.1f} {r['prev_hi20_ratio']:>5.1f}% {r['prev_rsi6']:>5.1f} "
              f"{r['prev_lim_20d']:>8} {r['prev_down_5d']:>7} {r['chg5']:>+6.1f}% "
              f"{r['day_low_pct']:>+6.1f}% {r['day_close_pct']:>+6.1f}%")

    # === 统计前置特征 ===
    print("\n" + "=" * 70)
    print("  地天板前置特征统计")
    print("=" * 70)
    
    print(f"\n  样本数: {len(df)}")
    print(f"  日期范围: {df['date'].min().date()} ~ {df['date'].max().date()}")
    
    # MACD水上金叉
    macd_above = (df["prev_dif"] > 0) & (df["prev_dea"] > 0) & (df["prev_dif"] > df["prev_dea"])
    print(f"\n  MACD水上金叉(前日): {macd_above.sum()}/{len(df)} ({macd_above.sum()/len(df)*100:.1f}%)")
    
    # MACD红柱
    macd_red = df["prev_macd"] > 0
    print(f"  MACD红柱(前日): {macd_red.sum()}/{len(df)} ({macd_red.sum()/len(df)*100:.1f}%)")
    
    # 均线多头
    print(f"  均线多头排列(前日): {df['prev_ma_align'].sum()}/{len(df)} ({df['prev_ma_align'].sum()/len(df)*100:.1f}%)")
    
    # 量比>1.5
    vol_high = df["prev_vol_ratio"] > 1.5
    print(f"  量比>1.5(前日): {vol_high.sum()}/{len(df)} ({vol_high.sum()/len(df)*100:.1f}%)")
    
    # RSI
    print(f"\n  RSI6(前日)分布:")
    print(f"    <70: {(df['prev_rsi6']<70).sum()} ({(df['prev_rsi6']<70).sum()/len(df)*100:.1f}%)")
    print(f"    70-80: {((df['prev_rsi6']>=70)&(df['prev_rsi6']<80)).sum()} ({((df['prev_rsi6']>=70)&(df['prev_rsi6']<80)).sum()/len(df)*100:.1f}%)")
    print(f"    80-90: {((df['prev_rsi6']>=80)&(df['prev_rsi6']<90)).sum()} ({((df['prev_rsi6']>=80)&(df['prev_rsi6']<90)).sum()/len(df)*100:.1f}%)")
    print(f"    90-95: {((df['prev_rsi6']>=90)&(df['prev_rsi6']<95)).sum()} ({((df['prev_rsi6']>=90)&(df['prev_rsi6']<95)).sum()/len(df)*100:.1f}%)")
    print(f"    >=95: {(df['prev_rsi6']>=95).sum()} ({(df['prev_rsi6']>=95).sum()/len(df)*100:.1f}%)")
    print(f"    中位数: {df['prev_rsi6'].median():.1f}")
    
    # 近高%
    print(f"\n  近高%(前日)分布:")
    print(f"    <85%: {(df['prev_hi20_ratio']<85).sum()} ({(df['prev_hi20_ratio']<85).sum()/len(df)*100:.1f}%)")
    print(f"    85-95%: {((df['prev_hi20_ratio']>=85)&(df['prev_hi20_ratio']<95)).sum()} ({((df['prev_hi20_ratio']>=85)&(df['prev_hi20_ratio']<95)).sum()/len(df)*100:.1f}%)")
    print(f"    95-100%: {((df['prev_hi20_ratio']>=95)&(df['prev_hi20_ratio']<100)).sum()} ({((df['prev_hi20_ratio']>=95)&(df['prev_hi20_ratio']<100)).sum()/len(df)*100:.1f}%)")
    print(f"    =100%: {(df['prev_hi20_ratio']>=99.9).sum()} ({(df['prev_hi20_ratio']>=99.9).sum()/len(df)*100:.1f}%)")
    print(f"    中位数: {df['prev_hi20_ratio'].median():.1f}")
    
    # 近20日涨停
    print(f"\n  近20日涨停次数(前日):")
    print(f"    0次: {(df['prev_lim_20d']==0).sum()} ({(df['prev_lim_20d']==0).sum()/len(df)*100:.1f}%)")
    print(f"    1-3次: {((df['prev_lim_20d']>=1)&(df['prev_lim_20d']<=3)).sum()} ({((df['prev_lim_20d']>=1)&(df['prev_lim_20d']<=3)).sum()/len(df)*100:.1f}%)")
    print(f"    4-6次: {((df['prev_lim_20d']>=4)&(df['prev_lim_20d']<=6)).sum()} ({((df['prev_lim_20d']>=4)&(df['prev_lim_20d']<=6)).sum()/len(df)*100:.1f}%)")
    print(f"    >=7次: {(df['prev_lim_20d']>=7).sum()} ({(df['prev_lim_20d']>=7).sum()/len(df)*100:.1f}%)")
    print(f"    中位数: {df['prev_lim_20d'].median():.0f}")
    
    # 近5日阴线
    print(f"\n  近5日阴线数(前日):")
    print(f"    0天: {(df['prev_down_5d']==0).sum()} ({(df['prev_down_5d']==0).sum()/len(df)*100:.1f}%)")
    print(f"    1天: {(df['prev_down_5d']==1).sum()} ({(df['prev_down_5d']==1).sum()/len(df)*100:.1f}%)")
    print(f"    2天: {(df['prev_down_5d']==2).sum()} ({(df['prev_down_5d']==2).sum()/len(df)*100:.1f}%)")
    print(f"    >=3天: {(df['prev_down_5d']>=3).sum()} ({(df['prev_down_5d']>=3).sum()/len(df)*100:.1f}%)")
    
    # 近5日涨跌
    print(f"\n  近5日涨跌(%)分布:")
    print(f"    中位数: {df['chg5'].median():+.1f}%")
    print(f"    >0%: {(df['chg5']>0).sum()} ({(df['chg5']>0).sum()/len(df)*100:.1f}%)")
    print(f"    >5%: {(df['chg5']>5).sum()} ({(df['chg5']>5).sum()/len(df)*100:.1f}%)")
    print(f"    >10%: {(df['chg5']>10).sum()} ({(df['chg5']>10).sum()/len(df)*100:.1f}%)")
    print(f"    >20%: {(df['chg5']>20).sum()} ({(df['chg5']>20).sum()/len(df)*100:.1f}%)")

    # 保存
    out = ROOT / "results" / "ditian_events.parquet"
    df.to_parquet(out, index=False)
    print(f"\nsaved: {out}")
else:
    print("无地天板事件")

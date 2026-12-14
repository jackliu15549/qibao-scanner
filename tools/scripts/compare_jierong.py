# -*- coding: utf-8 -*-
"""获取捷荣技术(002855)当前技术指标，与历史地天板事件对比。"""
import pandas as pd
import numpy as np
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DAILY = ROOT / "data" / "daily"

# === 1. 加载捷荣技术数据 ===
jr = pd.read_parquet(DAILY / "ts_code=sz.002855.parquet")
jr["date"] = pd.to_datetime(jr["date"])
for c in ("open", "high", "low", "close", "preclose"):
    jr[c] = pd.to_numeric(jr[c])
jr["volume"] = pd.to_numeric(jr["volume"])
jr["pctChg"] = pd.to_numeric(jr["pctChg"])
jr = jr[jr["tradestatus"] == 1].sort_values("date").reset_index(drop=True)

# MACD
ema12 = jr["close"].ewm(span=12, adjust=False).mean()
ema26 = jr["close"].ewm(span=26, adjust=False).mean()
jr["dif"] = ema12 - ema26
jr["dea"] = jr["dif"].ewm(span=9, adjust=False).mean()
jr["macd_hist"] = (jr["dif"] - jr["dea"]) * 2

# 均线
for w in (5, 10, 20):
    jr[f"ma{w}"] = jr["close"].rolling(w, min_periods=max(3, w//2)).mean()
jr["vol20"] = jr["volume"].rolling(20, min_periods=10).mean()
jr["hi20"] = jr["high"].rolling(20).max()
jr["lo20"] = jr["low"].rolling(20).min()

# 涨停
jr["is_lim"] = jr["close"] >= (jr["preclose"] * 1.1).round(2) - 0.011

# RSI6
jr["rsi6"] = jr["close"].diff().clip(lower=0).rolling(6).mean() / \
             (jr["close"].diff().abs().rolling(6).mean() + 0.001) * 100

# 最近5天
print("=" * 70)
print("  捷荣技术(002855) 近期走势")
print("=" * 70)
print(f"\n{'日期':<12} {'开盘':>7} {'最高':>7} {'最低':>7} {'收盘':>7} {'涨跌':>7} {'量比':>6} {'RSI6':>6} {'MACD柱':>8}")
print("-" * 80)
recent = jr.tail(10)
for _, r in recent.iterrows():
    vr = r["volume"] / r["vol20"] if r["vol20"] > 0 else 0
    print(f"{str(r['date'])[:10]:<12} {r['open']:>7.2f} {r['high']:>7.2f} {r['low']:>7.2f} {r['close']:>7.2f} {r['pctChg']:>+6.1f}% {vr:>6.1f} {r['rsi6']:>6.1f} {r['macd_hist']:>8.3f}")

# 最新一天指标
latest = jr.iloc[-1]
prev = jr.iloc[-2] if len(jr) >= 2 else None

print("\n" + "=" * 70)
print("  捷荣技术 当前技术指标（最新交易日）")
print("=" * 70)

# 用最新交易日（12-11）的指标
d = jr.iloc[-1]
print(f"  日期: {d['date'].date()}")
print(f"  收盘: {d['close']:.2f}")
print(f"  DIF: {d['dif']:.3f}  DEA: {d['dea']:.3f}  MACD柱: {d['macd_hist']:.3f}")
print(f"  MA5: {d['ma5']:.2f}  MA10: {d['ma10']:.2f}  MA20: {d['ma20']:.2f}")
print(f"  均线多头: {'是' if d['ma5'] > d['ma10'] > d['ma20'] else '否'}")
vr = d["volume"] / d["vol20"] if d["vol20"] > 0 else 0
print(f"  量比: {vr:.2f}")
hip = d["close"] / d["hi20"] * 100 if d["hi20"] > 0 else 0
print(f"  近高%: {hip:.1f}%")
print(f"  RSI6: {d['rsi6']:.1f}")
lim20 = jr.tail(20)["is_lim"].sum()
print(f"  近20日涨停: {lim20}次")
down5 = (jr.tail(5)["close"] < jr.tail(5)["open"]).sum()
print(f"  近5日阴线: {down5}天")
chg5 = (jr.tail(5).iloc[-1]["close"] / jr.tail(5).iloc[0]["close"] - 1) * 100
print(f"  近5日涨跌: {chg5:+.1f}%")

# MACD水上金叉?
macd_above = d["dif"] > 0 and d["dea"] > 0 and d["dif"] > d["dea"]
print(f"  MACD水上金叉: {'是' if macd_above else '否'}")

# === 2. 加载地天板事件 ===
events = pd.read_parquet(ROOT / "results" / "ditian_events.parquet")

# === 3. 找最相似的事件 ===
# 相似度 = 多维距离加权
def similarity_score(event_row, jr_d):
    """计算地天板事件与捷荣技术当前指标的相似度（0-100）"""
    score = 0
    weights = {
        "macd_above": 15,    # MACD水上金叉
        "macd_red": 10,      # MACD红柱
        "ma_align": 15,      # 均线多头
        "vol_ratio": 10,     # 量比接近
        "hi20": 15,          # 近高%接近
        "rsi": 15,           # RSI接近
        "lim_count": 10,     # 涨停次数接近
        "down_days": 5,      # 阴线数接近
        "chg5": 10,          # 5日涨跌接近
    }
    
    # MACD水上金叉
    if event_row["prev_ma_align"] and macd_above:
        score += weights["macd_above"]
    elif not event_row["prev_ma_align"] and not macd_above:
        score += weights["macd_above"] * 0.5
    
    # MACD红柱
    if event_row["prev_macd"] > 0 and d["macd_hist"] > 0:
        score += weights["macd_red"]
    
    # 均线多头
    if event_row["prev_ma_align"] and d["ma5"] > d["ma10"] > d["ma20"]:
        score += weights["ma_align"]
    
    # 量比接近度
    vol_diff = abs(event_row["prev_vol_ratio"] - vr)
    vol_score = max(0, weights["vol_ratio"] - vol_diff * 3)
    score += vol_score
    
    # 近高%接近度
    hip_diff = abs(event_row["prev_hi20_ratio"] - hip)
    hip_score = max(0, weights["hi20"] - hip_diff * 1.5)
    score += hip_score
    
    # RSI接近度
    rsi_diff = abs(event_row["prev_rsi6"] - d["rsi6"])
    rsi_score = max(0, weights["rsi"] - rsi_diff * 0.8)
    score += rsi_score
    
    # 涨停次数接近度
    lim_diff = abs(event_row["prev_lim_20d"] - lim20)
    lim_score = max(0, weights["lim_count"] - lim_diff * 2)
    score += lim_score
    
    # 阴线数
    if event_row["prev_down_5d"] == down5:
        score += weights["down_days"]
    elif abs(event_row["prev_down_5d"] - down5) <= 1:
        score += weights["down_days"] * 0.5
    
    # 5日涨跌接近度
    chg5_diff = abs(event_row["chg5"] - chg5)
    chg5_score = max(0, weights["chg5"] - chg5_diff * 0.3)
    score += chg5_score
    
    return min(100, score)

# 计算每只事件的相似度
events["similarity"] = events.apply(lambda r: similarity_score(r, d), axis=1)
events = events.sort_values("similarity", ascending=False)

# 排除ST、退市等
events = events[events["code6"].str.match(r"^(00|60)\d{4}$")]

print("\n" + "=" * 70)
print(f"  最相似 TOP 15 历史地天板事件")
print("=" * 70)
print(f"\n{'相似度':>6} {'代码':<8} {'日期':<12} {'前收':>7} {'前日涨跌':>7} {'DIF':>7} {'DEA':>7} "
      f"{'MACD柱':>7} {'均线':>4} {'量比':>5} {'近高%':>6} {'RSI6':>5} {'涨停':>4} {'阴线':>4} "
      f"{'5日涨跌':>7} {'当日最低':>7} {'当日收盘':>7}")
print("-" * 150)

for _, r in events.head(15).iterrows():
    ma_str = "Y" if r["prev_ma_align"] else "N"
    print(f"{r['similarity']:>5.1f} {r['code6']:<8} {str(r['date'])[:10]:<12} {r['prev_close']:>7.2f} {r['prev_pct']:>+6.1f}% "
          f"{r['prev_dif']:>7.3f} {r['prev_dea']:>7.3f} {r['prev_macd']:>7.3f} {ma_str:>4} {r['prev_vol_ratio']:>5.1f} {r['prev_hi20_ratio']:>5.1f}% {r['prev_rsi6']:>5.1f} "
          f"{r['prev_lim_20d']:>4} {r['prev_down_5d']:>4} {r['chg5']:>+6.1f}% {r['day_low_pct']:>+6.1f}% {r['day_close_pct']:>+6.1f}%")

# === 4. 对比总结 ===
print("\n" + "=" * 70)
print("  捷荣技术 vs 历史地天板 前置特征对比")
print("=" * 70)

# 捷荣技术当前特征
jr_features = {
    "MACD水上金叉": macd_above,
    "MACD红柱": d["macd_hist"] > 0,
    "均线多头": d["ma5"] > d["ma10"] > d["ma20"],
    f"量比={vr:.1f}": vr > 1.5,
    f"近高%={hip:.1f}%": hip >= 85,
    f"RSI6={d['rsi6']:.1f}": d["rsi6"],
    f"涨停={lim20}次": lim20,
    f"阴线={down5}天": down5,
    f"5日涨跌={chg5:+.1f}%": chg5,
}

# 历史地天板平均特征
print(f"\n  {'特征':<20} {'捷荣技术':>12} {'历史地天板均值':>14} {'历史地天板中位数':>14} {'匹配':>6}")
print("  " + "-" * 70)

# MACD水上金叉
hist_macd_above = (events["prev_dif"] > 0) & (events["prev_dea"] > 0) & (events["prev_dif"] > events["prev_dea"])
print(f"  {'MACD水上金叉':<20} {'是' if macd_above else '否':>12} {hist_macd_above.sum():>10}/{len(events)} ({hist_macd_above.sum()/len(events)*100:.0f}%){'':>4} {'✓' if macd_above == (hist_macd_above.sum()/len(events) > 0.5) else '✗':>6}")

# MACD红柱
hist_macd_red = events["prev_macd"] > 0
print(f"  {'MACD红柱':<20} {'是' if d['macd_hist']>0 else '否':>12} {hist_macd_red.sum():>10}/{len(events)} ({hist_macd_red.sum()/len(events)*100:.0f}%){'':>4} {'✓' if d['macd_hist']>0 == (hist_macd_red.sum()/len(events) > 0.5) else '✗':>6}")

# 均线多头
print(f"  {'均线多头':<20} {'是' if d['ma5']>d['ma10']>d['ma20'] else '否':>12} {events['prev_ma_align'].sum():>10}/{len(events)} ({events['prev_ma_align'].sum()/len(events)*100:.0f}%){'':>4} {'✓' if d['ma5']>d['ma10']>d['ma20'] == (events['prev_ma_align'].sum()/len(events) > 0.5) else '✗':>6}")

# 量比
print(f"  {'量比':<20} {vr:>12.1f} {events['prev_vol_ratio'].mean():>14.1f} {events['prev_vol_ratio'].median():>14.1f} {'':>6}")

# 近高%
print(f"  {'近高%':<20} {hip:>12.1f}% {events['prev_hi20_ratio'].mean():>13.1f}% {events['prev_hi20_ratio'].median():>13.1f}% {'':>6}")

# RSI6
print(f"  {'RSI6':<20} {d['rsi6']:>12.1f} {events['prev_rsi6'].mean():>14.1f} {events['prev_rsi6'].median():>14.1f} {'':>6}")

# 涨停
print(f"  {'近20日涨停':<20} {lim20:>12}次 {events['prev_lim_20d'].mean():>13.1f}次 {events['prev_lim_20d'].median():>13.0f}次 {'':>6}")

# 阴线
print(f"  {'近5日阴线':<20} {down5:>12}天 {events['prev_down_5d'].mean():>13.1f}天 {events['prev_down_5d'].median():>13.0f}天 {'':>6}")

# 5日涨跌
print(f"  {'近5日涨跌':<20} {chg5:>+11.1f}% {events['chg5'].mean():>+13.1f}% {events['chg5'].median():>+13.1f}% {'':>6}")

# === 5. 关键判断 ===
print("\n" + "=" * 70)
print("  关键判断")
print("=" * 70)

# 捷荣技术近5日走势
print(f"\n  捷荣技术近5日K线:")
for _, r in jr.tail(5).iterrows():
    vr5 = r["volume"] / r["vol20"] if r["vol20"] > 0 else 0
    body = r["close"] - r["open"]
    body_pct = body / r["open"] * 100 if r["open"] > 0 else 0
    print(f"    {str(r['date'])[:10]}: 开{r['open']:.2f} 高{r['high']:.2f} 低{r['low']:.2f} 收{r['close']:.2f} "
          f"({r['pctChg']:+.1f}%) 量比{vr5:.1f} 实体{body_pct:+.1f}%")

# 今日实时（之前拉到过）
print(f"\n  今日(12-14)实时: 开12.15(-5.89%) 低11.62(-9.99%跌停) 高12.40 现11.70(-9.37%)")
print(f"  换手率8.96% 成交额2.62亿")
print(f"\n  关键问题: 捷荣技术今天最低已触及跌停价11.62")
print(f"  从跌停价到涨停价需涨22.2%——主板单日限制10%")
print(f"  → 今日不可能地天板（物理限制）")
print(f"\n  但如果明天(12-15)继续跌停后反弹:")
print(f"  明天跌停价 = 11.70 * 0.9 = 10.53")
print(f"  从10.53到涨停价 = 10.53 * 1.1 = 11.58")
print(f"  → 从跌停到涨停需涨10%——理论可能但极其困难")

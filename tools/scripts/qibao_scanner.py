# -*- coding: utf-8 -*-
"""起爆器扫描器 — MACD水上起爆 + 连续信号 + 火箭发射特征
条件：
1. MACD水上（DIF>0, DEA>0）金叉状态
2. MACD红柱连续递增（加速信号）
3. 量比>2（倍量拉升）
4. 均线多头排列（MA5>MA10>MA20）
5. 近20日有涨停（资金介入痕迹）
6. 近5日最多跌1天（回调只一天=强势）
7. 股价接近20日新高（>90%）
8. 非ST，非停牌
9. 沪深主板（60xxxx.SH 或 00xxxx.SZ）
"""
import os

import pandas as pd
import numpy as np
from datetime import datetime, timedelta, timezone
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
panel["pctChg"] = pd.to_numeric(panel["pctChg"])
panel = panel[pd.to_numeric(panel["tradestatus"], errors="coerce").fillna(1) == 1]
panel = panel[panel["isST"] == 0]
# 只保留沪深主板
panel = panel[panel["code6"].str.match(r"^(00|60)\d{4}$")]
panel = panel.sort_values(["code6", "date"]).reset_index(drop=True)
# 盘中执行时排除当日未收盘 K 线，避免把半根线当成收盘信号
_bj = datetime.now(timezone(timedelta(hours=8)))
if _bj.hour < 15:
    panel = panel[panel["date"].dt.date < _bj.date()].reset_index(drop=True)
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

# 最近交易日
_env_date = os.environ.get("QB_SCAN_DATE", "").strip()
latest_date = pd.to_datetime(_env_date) if _env_date else panel["date"].max()
print(f"扫描日期: {latest_date.date()}")
print(f"股票池: {panel['code6'].nunique()} 只主板非ST\n")

# 逐只检查
results = []
panel_by_code = {c: grp.sort_values("date").reset_index(drop=True)
                 for c, grp in panel.groupby("code6")}

for code6, sub_full in panel_by_code.items():
    hits = sub_full.index[sub_full["date"] == latest_date]
    if len(hits) == 0:
        continue
    sub = sub_full.iloc[:int(hits[0]) + 1]
    if len(sub) < 30:
        continue
    d = sub.iloc[-1]
    date = d["date"]

    close = d["close"]
    dif = d["dif"]
    dea = d["dea"]
    macd_hist = d["macd_hist"]

    # 条件1: MACD水上金叉
    macd_above = dif > 0 and dea > 0 and dif > dea
    if not macd_above:
        continue

    # 条件2: MACD红柱连续递增（近4日）
    hist_recent = sub["macd_hist"].tail(4).values
    if len(hist_recent) < 4:
        continue
    hist_ascending = all(hist_recent[i] > hist_recent[i-1] for i in range(1, 4))
    if not hist_ascending:
        continue

    # 条件3: 量比>1.5（倍量）
    vol_ratio = d["volume"] / d["vol20"] if d["vol20"] > 0 else 0
    if vol_ratio < 1.5:
        continue

    # 条件4: 均线多头排列
    ma_align = d["ma5"] > d["ma10"] > d["ma20"]
    if not ma_align:
        continue

    # 条件5: 近20日有涨停
    recent20 = sub.tail(20)
    if recent20["is_lim"].sum() == 0:
        continue

    # 条件6: 近5日最多跌1天（强势回调）
    recent5 = sub.tail(5)
    down_days = (recent5["close"] < recent5["open"]).sum()  # 阴线天数
    if down_days > 1:
        continue

    # 条件7: 股价接近20日新高（>85%）
    hi20_val = d["hi20"]
    if hi20_val > 0 and close / hi20_val < 0.85:
        continue

    # 条件8: 当日阳线
    if close <= d["open"]:
        continue

    # 计算指标
    rsi6 = sub["close"].diff().clip(lower=0).tail(6).mean() / \
           (sub["close"].diff().abs().tail(6).mean() + 0.001) * 100
    limit_count_20 = recent20["is_lim"].sum()
    pct_chg = d["pctChg"]
    vol_ratio_val = vol_ratio
    hi20_ratio_val = close / hi20_val * 100 if hi20_val > 0 else 0

    # === 优化1: RSI 极度超买过滤（但MACD柱极强豁免） ===
    # RSI>95 且 MACD柱<2.5 → 过滤（回测显示几乎全跌，除非MACD极强）
    if rsi6 > 95 and macd_hist < 2.5:
        continue

    # === 优化2: 近高=100% + RSI>90 + MACD柱<1.5 = 高位派发，过滤 ===
    if hi20_ratio_val >= 99.9 and rsi6 > 90 and macd_hist < 1.5:
        continue

    # === 优化3: 近20日涨停>=7次 = 高位，过滤（但MACD柱>=2.5豁免） ===
    if limit_count_20 >= 7 and macd_hist < 2.5:
        continue

    results.append({
        "code6": code6,
        "close": close,
        "pctChg": pct_chg,
        "dif": round(dif, 3),
        "dea": round(dea, 3),
        "macd_hist": round(macd_hist, 3),
        "ma5": round(d["ma5"], 2),
        "ma10": round(d["ma10"], 2),
        "ma20": round(d["ma20"], 2),
        "vol_ratio": round(vol_ratio_val, 2),
        "hi20_ratio": round(hi20_ratio_val, 1),
        "limit_count_20d": int(limit_count_20),
        "rsi6": round(rsi6, 1),
        "down_days_5d": int(down_days),
    })

df = pd.DataFrame(results)
df = df.sort_values("macd_hist", ascending=False)

# === 优化4: 重新分级 ===
# 旧逻辑: S = 当日涨幅>=9.8 + 有涨停（等于选已涨停票 = 最危险追高）
# 新逻辑: S = 起爆质量高（MACD柱强 + 量比够 + RSI不超买 + 近高未到顶）
for idx in df.index:
    r = df.loc[idx]
    macd_val = r["macd_hist"]
    rsi_val = r["rsi6"]
    hip_val = r["hi20_ratio"]
    lim_val = r["limit_count_20d"]
    vr_val = r["vol_ratio"]

    # S级: 起爆质量最优（MACD柱极强豁免RSI/近高限制）
    if macd_val >= 2.5:
        df.loc[idx, "rank"] = "S"
    elif macd_val >= 2.0 and vr_val >= 2.0 and rsi_val < 90 and hip_val < 100:
        df.loc[idx, "rank"] = "S"
    # A级: MACD柱强或量比够，但有超买/高位风险
    elif macd_val >= 2.0 or vr_val >= 2.0:
        # 超买降级（MACD>=2.0豁免）
        if rsi_val > 90 and macd_val < 2.0:
            df.loc[idx, "rank"] = "B"
        # 近高=100%降级（MACD>=2.0豁免）
        elif hip_val >= 100 and macd_val < 2.0:
            df.loc[idx, "rank"] = "B"
        # 涨停>=5次降级（MACD>=2.0豁免）
        elif lim_val >= 5 and macd_val < 2.0:
            df.loc[idx, "rank"] = "B"
        else:
            df.loc[idx, "rank"] = "A"
    else:
        df.loc[idx, "rank"] = "B"

# === 优化5: 量比>2.5 + RSI>90 + MACD<2.0 = 出货信号，降B ===
for idx in df.index:
    r = df.loc[idx]
    if r["vol_ratio"] > 2.5 and r["rsi6"] > 90 and r["macd_hist"] < 2.0:
        if r["rank"] == "S":
            df.loc[idx, "rank"] = "A"
        elif r["rank"] == "A":
            df.loc[idx, "rank"] = "B"

print(f"=== 起爆器扫描结果(v2): {len(df)} 只 ===\n")
if len(df) > 0:
    print(f"{'代码':<8} {'评级':>4} {'收盘':>6} {'涨幅':>6} {'DIF':>7} {'DEA':>7} {'MACD柱':>7} "
          f"{'MA5':>6} {'MA10':>6} {'MA20':>6} {'量比':>5} {'近高%':>5} {'涨停':>4} {'RSI6':>5} {'阴线':>4}")
    print("-" * 115)
    for _, r in df.iterrows():
        print(f"{r['code6']:<8} {r.get('rank','?'):>4} {r['close']:>6.2f} {r['pctChg']:>+5.1f}% "
              f"{r['dif']:>7.3f} {r['dea']:>7.3f} {r['macd_hist']:>7.3f} "
              f"{r['ma5']:>6.2f} {r['ma10']:>6.2f} {r['ma20']:>6.2f} "
              f"{r['vol_ratio']:>5.1f} {r['hi20_ratio']:>4.1f}% "
              f"{r['limit_count_20d']:>4} {r['rsi6']:>5.1f} {r['down_days_5d']:>4}")

    # 保存 parquet
    out = ROOT / "results" / "qibao_scanner.parquet"
    df.to_parquet(out, index=False)
    print(f"\nsaved: {out}")

    # 保存 JSON（含股票名称，供 App 拉取）
    import json
    # 从 stock_list.parquet 读取名称映射
    name_map = {}
    stock_list_file = ROOT / "data" / "meta" / "stock_list.parquet"
    if stock_list_file.exists():
        try:
            ndf = pd.read_parquet(stock_list_file)
            name_map = dict(zip(ndf["symbol"], ndf["name"]))
        except Exception:
            pass

    json_records = []
    for _, r in df.iterrows():
        code6 = r["code6"]
        json_records.append({
            "rank": r.get("rank", "B"),
            "code": code6,
            "name": name_map.get(code6, code6),
            "close": round(float(r["close"]), 2),
            "pct": round(float(r["pctChg"]), 1),
            "dif": round(float(r["dif"]), 3),
            "dea": round(float(r["dea"]), 3),
            "macd": round(float(r["macd_hist"]), 3),
            "ma5": round(float(r["ma5"]), 2),
            "ma10": round(float(r["ma10"]), 2),
            "ma20": round(float(r["ma20"]), 2),
            "volR": round(float(r["vol_ratio"]), 1),
            "hiPct": round(float(r["hi20_ratio"]), 1),
            "lim": int(r["limit_count_20d"]),
            "rsi": round(float(r["rsi6"]), 1),
            "down": int(r["down_days_5d"]),
        })

    json_path = ROOT / "results" / "qibao_scanner.json"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump({"date": str(latest_date.date()), "stocks": json_records}, f, ensure_ascii=False, indent=2)
    print(f"saved: {json_path}")
    print(f"  {len(json_records)} stocks with names")
else:
    print("无符合条件的股票")

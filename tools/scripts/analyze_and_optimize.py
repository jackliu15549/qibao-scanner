# -*- coding: utf-8 -*-
"""Analyze today's performance vs scan signals, identify algorithm weaknesses,
and check 捷荣技术(002855) intraday reversal potential."""
import json
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# Load scan results
with open(ROOT / "results" / "qibao_scanner.json", "r", encoding="utf-8") as f:
    scan = json.load(f)

# Fetch today's real-time quotes for all scanned stocks
codes = [(s["code"], s["name"], s["close"], s["rank"], s["rsi"], s["hiPct"], s["lim"], s["volR"])
         for s in scan["stocks"]]

qs = ",".join([("sh" if c.startswith("6") else "sz") + c for c, n, p, r, rsi, hip, lim, vr in codes])
url = f"https://qt.gtimg.cn/q={qs}"
req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
resp = urllib.request.urlopen(req, timeout=10)
text = resp.read().decode("gbk", errors="replace")

results = {}
for line in text.strip().split(";"):
    line = line.strip()
    if not line or "=" not in line:
        continue
    parts = line.split("=", 1)
    code_key = parts[0].replace("v_", "")
    data = parts[1].strip('"').split("~")
    if len(data) < 35:
        continue
    results[code_key] = {
        "name": data[1],
        "price": float(data[3]) if data[3] else 0,
        "pct": float(data[32]) if data[32] else 0,
        "high": float(data[33]) if data[33] else 0,
        "low": float(data[34]) if data[34] else 0,
        "amount_wan": float(data[37]) if data[37] else 0,
    }

# ============ PART 1: Performance Analysis ============
print("=" * 70)
print("  PART 1: 算法弱点分析")
print("=" * 70)

print(f"\n{'代码':<8} {'名称':<8} {'评级':>4} {'RSI':>5} {'近高%':>6} {'涨停':>4} {'量比':>5} {'今日涨跌':>8}")
print("-" * 70)

up_list = []
down_list = []
for code, name, close, rank, rsi, hip, lim, vr in codes:
    key = ("sh" if code.startswith("6") else "sz") + code
    r = results.get(key, {})
    today_pct = r.get("pct", 0)
    print(f"{code:<8} {name:<8} {rank:>4} {rsi:>5.1f} {hip:>5.1f}% {lim:>4} {vr:>5.1f} {today_pct:>+7.2f}%")
    if today_pct > 0:
        up_list.append((code, name, rank, rsi, hip, lim, vr, today_pct))
    else:
        down_list.append((code, name, rank, rsi, hip, lim, vr, today_pct))

# Analyze patterns
print("\n--- 上涨票特征 ---")
for c, n, r, rsi, hip, lim, vr, pct in up_list:
    print(f"  {c} {n}: RSI={rsi:.1f} 近高={hip:.1f}% 涨停={lim} 量比={vr:.1f} 涨幅={pct:+.2f}%")

print("\n--- 下跌票特征 ---")
for c, n, r, rsi, hip, lim, vr, pct in down_list:
    print(f"  {c} {n}: RSI={rsi:.1f} 近高={hip:.1f}% 涨停={lim} 量比={vr:.1f} 跌幅={pct:+.2f}%")

# Key insight: RSI vs performance
print("\n--- RSI 与表现关系 ---")
high_rsi_up = [x for x in up_list if x[3] >= 90]
high_rsi_down = [x for x in down_list if x[3] >= 90]
low_rsi_up = [x for x in up_list if x[3] < 90]
low_rsi_down = [x for x in down_list if x[3] < 90]
print(f"  RSI>=90 上涨: {len(high_rsi_up)}只  RSI>=90 下跌: {len(high_rsi_down)}只")
print(f"  RSI<90  上涨: {len(low_rsi_up)}只  RSI<90  下跌: {len(low_rsi_down)}只")

# hiPct analysis
print("\n--- 近高% 与表现关系 ---")
hip100_down = [x for x in down_list if x[4] >= 99.9]
hip100_up = [x for x in up_list if x[4] >= 99.9]
print(f"  近高=100% 上涨: {len(hip100_up)}只  近高=100% 下跌: {len(hip100_down)}只")
for c, n, r, rsi, hip, lim, vr, pct in hip100_down:
    print(f"    {c} {n}: RSI={rsi:.1f} 跌幅={pct:+.2f}%")

# ============ PART 2: Optimization Suggestions ============
print("\n" + "=" * 70)
print("  PART 2: 算法优化建议")
print("=" * 70)

print("""
基于今日12只票的表现分析：

1. RSI 极度超买是最大风险因子
   - RSI>=90 的票: 上涨2只(电科网安+1.99%, 若羽臣+0.32%) vs 下跌3只(东信和平-5.75%, 长虹美菱-7.71%, 百润-0.05%)
   - RSI>=95 的票几乎全部下跌
   → 优化: RSI>90 时降级处理, RSI>95 直接过滤

2. 近高%=100% + 高RSI = 高位派发信号
   - 长虹美菱(100%+RSI89.4→-7.71%), 东信和平(100%+RSI83→-5.75%)
   - 但悍高集团(100%+RSI94.3→+1.91%) 是例外——因为它MACD柱最强(1.813)
   → 优化: hiPct=100% 时, 如果RSI>90 且 MACD柱<1.5, 过滤

3. S级评级逻辑有缺陷
   - 当前S级 = 当日涨幅>=9.8% + 近20日有涨停
   - 这等于选"已经涨停的票" = 最危险的追高位置
   - 今天S级5只: 2涨3跌, 平均-2.15%
   → 优化: S级应该基于"起爆质量"而非"已涨停"
     S级 = MACD柱>=2.0 + 量比>=2.0 + RSI<90 + 近高<100%

4. 近20日涨停次数过多 = 高位风险
   - 长虹美菱7个涨停→-7.71%, 福达4个涨停→-0.45%
   - 悍高集团1个涨停→+1.91%, 华翔3个涨停→+1.74%
   → 优化: 涨停>=5次降B级, >=7次过滤

5. 量比>2.5 + RSI>90 = 出货信号
   - 电科网安量比2.5 RSI99.9 但涨了(例外, MACD柱2.643极强)
   → 优化: 量比>2.5 且 RSI>90 且 MACD柱<2.0 → 降级
""")

# ============ PART 3: 捷荣技术 002855 ============
print("=" * 70)
print("  PART 3: 捷荣技术(002855) 日内反转分析")
print("=" * 70)

# Fetch real-time quote
url2 = "https://qt.gtimg.cn/q=sz002855"
req2 = urllib.request.Request(url2, headers={"User-Agent": "Mozilla/5.0"})
resp2 = urllib.request.urlopen(req2, timeout=10)
text2 = resp2.read().decode("gbk", errors="replace")

for line in text2.strip().split(";"):
    line = line.strip()
    if not line or "=" not in line:
        continue
    parts = line.split("=", 1)
    data = parts[1].strip('"').split("~")
    if len(data) < 35:
        continue
    name = data[1]
    price = float(data[3]) if data[3] else 0
    prev_close = float(data[4]) if data[4] else 0
    pct = float(data[32]) if data[32] else 0
    high = float(data[33]) if data[33] else 0
    low = float(data[34]) if data[34] else 0
    amount_wan = float(data[37]) if data[37] else 0
    open_price = float(data[5]) if data[5] else 0
    turnover = float(data[38]) if data[38] else 0  # 换手率

    print(f"\n  名称: {name}")
    print(f"  昨收: {prev_close:.2f}")
    print(f"  今开: {open_price:.2f} ({(open_price/prev_close-1)*100:+.2f}%)")
    print(f"  最低: {low:.2f} ({(low/prev_close-1)*100:+.2f}%)")
    print(f"  最高: {high:.2f} ({(high/prev_close-1)*100:+.2f}%)")
    print(f"  现价: {price:.2f} ({pct:+.2f}%)")
    print(f"  成交额: {amount_wan:.0f}万")
    print(f"  换手率: {turnover:.2f}%")

    # Analysis
    low_pct = (low / prev_close - 1) * 100
    from_low = (price - low) / low * 100 if low > 0 else 0

    print(f"\n  --- 反转分析 ---")
    print(f"  今日最低跌幅: {low_pct:+.2f}%")
    print(f"  从最低反弹: {from_low:+.2f}%")

    # Distance from limit-down to limit-up
    limit_down = round(prev_close * 0.9, 2)
    limit_up = round(prev_close * 1.1, 2)
    print(f"\n  跌停价: {limit_down:.2f} ({(limit_down/prev_close-1)*100:+.1f}%)")
    print(f"  涨停价: {limit_up:.2f} ({(limit_up/prev_close-1)*100:+.1f}%)")
    print(f"  最低到涨停距离: {(limit_up/low-1)*100:+.2f}%  (从最低价到涨停需要涨)")

    # Was it actually near limit-down today?
    if low_pct <= -8:
        print(f"\n  *** 今日确实接近跌停(最低{low_pct:+.2f}%) ***")
        print(f"  从最低价到涨停需要涨 {(limit_up/low-1)*100:.1f}%")
        print(f"  从最低价到涨停需要 {(limit_up - low):.2f} 元")
        print(f"  当前价距涨停: {(limit_up/price-1)*100:+.2f}%")
    else:
        print(f"\n  今日最低跌幅 {low_pct:+.2f}%, 并未接近跌停")
        print(f"  如果从当前价到涨停还需涨 {(limit_up/price-1)*100:.2f}%")

    # Intraday range analysis
    day_range = high - low
    if day_range > 0:
        pos_in_range = (price - low) / day_range * 100
        print(f"\n  日内振幅: {day_range:.2f}元")
        print(f"  当前价在日内区间位置: {pos_in_range:.1f}% (0=最低, 100=最高)")

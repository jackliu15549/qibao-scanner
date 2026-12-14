# -*- coding: utf-8 -*-
"""Check today's performance for stocks from last qibao scan."""
import json
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# Load scan results
with open(ROOT / "results" / "qibao_scanner.json", "r", encoding="utf-8") as f:
    scan = json.load(f)

codes = [(s["code"], s["name"], s["close"], s["rank"]) for s in scan["stocks"]]

# Build Tencent quote request
qs = ",".join([("sh" if c.startswith("6") else "sz") + c for c, n, p, r in codes])
url = f"https://qt.gtimg.cn/q={qs}"
req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
resp = urllib.request.urlopen(req, timeout=10)
raw = resp.read()
text = raw.decode("gbk", errors="replace")

# Parse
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
        "prev_close": float(data[4]) if data[4] else 0,
        "pct": float(data[32]) if data[32] else 0,
        "high": float(data[33]) if data[33] else 0,
        "low": float(data[34]) if data[34] else 0,
        "amount_wan": float(data[37]) if data[37] else 0,
    }

# Print comparison
print(f"扫描日期: {scan['date']}  ->  今日实时行情\n")
header = f"{'代码':<8} {'名称':<8} {'评级':>4} {'扫描收盘':>8} {'今日现价':>8} {'今日涨跌':>8} {'最高':>8} {'最低':>8} {'成交额万':>10}"
print(header)
print("-" * 90)

up = down = flat = 0
total_chg = 0
for code, name, close, rank in codes:
    key = ("sh" if code.startswith("6") else "sz") + code
    r = results.get(key, {})
    cur = r.get("price", 0)
    today_pct = r.get("pct", 0)
    chg = cur - close
    chg_pct = chg / close * 100 if close else 0
    total_chg += chg_pct

    if chg > 0:
        up += 1
        arrow = "RED"
    elif chg < 0:
        down += 1
        arrow = "GRN"
    else:
        flat += 1
        arrow = "FLT"

    print(f"{code:<8} {name:<8} {rank:>4} {close:>8.2f} {cur:>8.2f} {today_pct:>+7.2f}% {r.get('high',0):>8.2f} {r.get('low',0):>8.2f} {r.get('amount_wan',0):>10.0f}")

print("-" * 90)
avg = total_chg / len(codes)
print(f"上涨 {up} / 下跌 {down} / 平盘 {flat}  |  平均涨幅 {avg:+.2f}%")

# Also print S-rank stocks separately
s_stocks = [(c, n, p) for c, n, p, r in codes if r == "S"]
if s_stocks:
    print("\nS 级重点票:")
    for code, name, close in s_stocks:
        key = ("sh" if code.startswith("6") else "sz") + code
        r = results.get(key, {})
        cur = r.get("price", 0)
        today_pct = r.get("pct", 0)
        chg_pct = (cur - close) / close * 100 if close else 0
        print(f"  {code} {name}: {close:.2f} -> {cur:.2f} ({today_pct:+.2f}%)  距扫描收盘 {chg_pct:+.2f}%")

# -*- coding: utf-8 -*-
"""信号日历 + 模拟仓复盘数据生成。

规则：
- 每天扫描出的每只股票独立投入 10 万，按下一交易日开盘价整手买入。
- 买入成本：佣金 max(成交额*0.03%, 5元) + 过户费 成交额*0.001%（无印花税）。
- 一直上涨不卖；当最低价跌到买入价的 50%（腰斩）时止损卖出。
- 卖出成本：佣金 max(成交额*0.03%, 5元) + 印花税 成交额*0.05% + 过户费 成交额*0.001%。
- 历史信号按日期追加保存，供页面日历视图展示。
"""
import json
import math
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DAILY = ROOT / "data" / "daily"
RES = ROOT / "results"
CAPITAL = 100000.0
LOT = 100

panel = pd.concat([pd.read_parquet(f) for f in sorted(DAILY.glob("ts_code=*.parquet"))],
                  ignore_index=True)
panel["date"] = pd.to_datetime(panel["date"])
for c in ("open", "high", "low", "close", "preclose"):
    panel[c] = pd.to_numeric(panel[c], errors="coerce")
panel = panel.dropna(subset=["open", "low", "close"])
panel["code6"] = panel["code"].str[-6:]
prices = {c: g.sort_values("date").reset_index(drop=True)
          for c, g in panel.groupby("code6")}

# ---------- 信号历史 ----------
hist_path = RES / "signal_history.json"
history = json.loads(hist_path.read_text(encoding="utf-8")) if hist_path.exists() else {}
today = json.loads((RES / "qibao_scanner.json").read_text(encoding="utf-8"))
if today.get("stocks"):
    history[today["date"]] = [{
        "code": x["code"], "name": x["name"], "rank": x["rank"],
        "close": x["close"], "pct": x["pct"]
    } for x in today["stocks"]]
history = {k: history[k] for k in sorted(history)[-180:]}
hist_path.write_text(json.dumps(history, ensure_ascii=False, indent=1), encoding="utf-8")
print("history dates:", len(history), "signals:", sum(len(v) for v in history.values()))

# ---------- 模拟仓 ----------
def commission(amount):
    return round(max(amount * 0.0003, 5.0), 2)

def transfer(amount):
    return round(amount * 0.00001, 2)

positions = []
for d in sorted(history):
    for sig in history[d]:
        code = sig["code"]
        series = prices.get(code)
        if series is None or len(series) < 2:
            continue
        idx = series.index[series["date"] == pd.Timestamp(d)]
        if len(idx) == 0:
            continue
        pos = int(idx[0]) + 1
        if pos >= len(series):
            continue  # 尚未到下一交易日，不能按开盘价成交
        row = series.iloc[pos]
        op = float(row["open"])
        shares = math.floor(CAPITAL / (op * LOT)) * LOT
        if shares < LOT:
            continue
        amount = round(shares * op, 2)
        fee_buy = round(commission(amount) + transfer(amount), 2)
        cash = round(CAPITAL - amount - fee_buy, 2)
        stop = round(op * 0.5, 2)
        p = {
            "code": code, "name": sig["name"], "rank": sig["rank"],
            "signalDate": d, "buyDate": str(row["date"])[:10], "buyPrice": round(op, 2),
            "shares": shares, "cost": round(amount + fee_buy, 2), "cash": cash,
            "stop": stop, "status": "holding", "sellDate": "", "sellPrice": 0,
            "pnl": 0, "ret": 0,
        }
        sold = False
        for _, r in series.iloc[pos + 1:].iterrows():
            low = float(r["low"])
            if low > stop:
                continue
            open_px = float(r["open"])
            sp = round(min(stop, open_px), 2)
            proceeds_amount = round(shares * sp, 2)
            fee_sell = round(commission(proceeds_amount) +
                             round(proceeds_amount * 0.0005, 2) +
                             transfer(proceeds_amount), 2)
            final = round(proceeds_amount - fee_sell + cash, 2)
            p.update(status="stopped", sellDate=str(r["date"])[:10],
                     sellPrice=sp, pnl=round(final - CAPITAL, 2),
                     ret=round((final / CAPITAL - 1) * 100, 2))
            sold = True
            break
        if not sold:
            last = series.iloc[-1]
            mv = round(shares * float(last["close"]) + cash, 2)
            p.update(lastDate=str(last["date"])[:10], lastPrice=round(float(last["close"]), 2),
                     marketValue=mv, pnl=round(mv - CAPITAL, 2),
                     ret=round((mv / CAPITAL - 1) * 100, 2))
        positions.append(p)

# 按信号日期倒序展示
positions.sort(key=lambda x: (x["signalDate"], x["code"]), reverse=True)
sold = [p for p in positions if p["status"] != "holding"]
wins = len([p for p in positions if p["pnl"] > 0])
summary = {
    "positions": len(positions),
    "holding": len(positions) - len(sold),
    "stopped": len([p for p in positions if p["status"] == "stopped"]),
    "wins": wins,
    "losses": len(positions) - wins,
    "avgRet": round(sum(p["ret"] for p in positions) / len(positions), 2) if positions else 0,
    "totalPnl": round(sum(p["pnl"] for p in positions), 2),
    "capitalPerStock": int(CAPITAL),
}
review = {"history": history, "positions": positions, "summary": summary}
(RES / "review.json").write_text(json.dumps(review, ensure_ascii=False, separators=(",", ":")),
                                 encoding="utf-8")
print("sim positions:", summary)

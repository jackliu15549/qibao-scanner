# -*- coding: utf-8 -*-
"""AI模拟炒股迭代测试 — 100轮智能优化 (向量化加速版)
初始资金100万，止盈止损，T+0，换仓，每轮根据上轮结果优化策略
结束条件：资产<10万 或 >1000万
"""
import csv
import json
import math
import os
import random
import sys
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DAILY = ROOT / "data" / "daily"
OUT = ROOT / "ai炒股模拟迭代测试"
OUT.mkdir(exist_ok=True)

# ========== 加载日线面板 ==========
print("加载日线面板...", flush=True)
panel = pd.concat([pd.read_parquet(f) for f in sorted(DAILY.glob("ts_code=*.parquet"))],
                  ignore_index=True)
panel["date"] = pd.to_datetime(panel["date"])
panel["code6"] = panel["code"].str[-6:]
for c in ("open", "high", "low", "close", "preclose"):
    panel[c] = pd.to_numeric(panel[c])
panel["volume"] = pd.to_numeric(panel["volume"])
panel = panel[pd.to_numeric(panel["tradestatus"], errors="coerce").fillna(1) == 1]
panel = panel.sort_values(["code6", "date"]).reset_index(drop=True)
G = panel.groupby("code6", sort=False)
print(f"面板: {len(panel)} 行, {panel['code6'].nunique()} 只股票", flush=True)

panel_by_code = {c: grp.sort_values("date").reset_index(drop=True)
                 for c, grp in panel.groupby("code6")}
panel_by_date = {d: grp for d, grp in panel.groupby("date")}
all_dates = sorted(panel["date"].unique())
print(f"交易日: {len(all_dates)}", flush=True)

# ========== 技术指标预计算 ==========
def shif(col, n):
    return G[col].shift(n).reset_index(level=0, drop=True)

for w in (5, 10, 20, 30, 60):
    panel[f"ma{w}"] = G["close"].rolling(w, min_periods=max(3, w//2)).mean().reset_index(level=0, drop=True)
panel["vol20"] = G["volume"].rolling(20, min_periods=10).mean().reset_index(level=0, drop=True)
panel["hi20"] = G["high"].rolling(20).max().shift(1).reset_index(level=0, drop=True)

# MACD
ema12 = G["close"].ewm(span=12, adjust=False).mean().reset_index(level=0, drop=True)
ema26 = G["close"].ewm(span=26, adjust=False).mean().reset_index(level=0, drop=True)
panel["dif"] = ema12 - ema26
panel["dea"] = panel.groupby("code6")["dif"].ewm(span=9, adjust=False).mean().reset_index(level=0, drop=True)
panel["macd_gold"] = (panel["dif"] > panel["dea"]) & (shif("dif", 1) <= shif("dea", 1))
panel["dif_pos"] = panel["dif"] > 0

# KDJ
hh9 = G["high"].rolling(9).max().reset_index(level=0, drop=True)
ll9 = G["low"].rolling(9).min().reset_index(level=0, drop=True)
rsv = ((panel["close"] - ll9) / (hh9 - ll9) * 100).fillna(50)
panel["k"] = rsv.groupby(panel["code6"]).rolling(3, min_periods=1).mean().reset_index(level=0, drop=True)
panel["d"] = panel.groupby("code6")["k"].rolling(3, min_periods=1).mean().reset_index(level=0, drop=True)
panel["kdj_gold"] = (panel["k"] > panel["d"]) & (shif("k", 1) <= shif("d", 1))
panel["kdj_oversold"] = panel["k"] < 20

# RSI
delta = panel["close"].diff()
gain = delta.clip(lower=0).groupby(panel["code6"]).rolling(14, min_periods=14).mean().reset_index(level=0, drop=True)
loss = (-delta.clip(upper=0)).groupby(panel["code6"]).rolling(14, min_periods=14).mean().reset_index(level=0, drop=True)
rs = gain / loss.replace(0, np.nan)
panel["rsi"] = (100 - (100 / (1 + rs))).fillna(50)

# BOLL
panel["boll_mid"] = G["close"].rolling(20, min_periods=10).mean().reset_index(level=0, drop=True)
panel["boll_std"] = G["close"].rolling(20, min_periods=10).std().reset_index(level=0, drop=True)
panel["boll_dn"] = panel["boll_mid"] - 2 * panel["boll_std"]

# 涨停
panel["is_lim"] = (panel["close"] >= (panel["preclose"] * 1.1).round(2) - 0.011) & (panel["isST"] == 0)

# ========== 信号预计算 ==========
print("预计算信号...", flush=True)

# 超跌首阳
down4 = (panel["close"] < shif("close", 1)) & (shif("close", 1) < shif("close", 2)) \
        & (shif("close", 2) < shif("close", 3))
panel["down4"] = down4
panel["prev_down4"] = G["down4"].shift(1).reset_index(level=0, drop=True)
sig_oversold = panel["prev_down4"] & (panel["close"] > panel["open"]) \
    & (panel["close"] >= shif("close", 1) * 1.01) & (panel["volume"] >= 1.3 * panel["vol20"])

# 多头排列突破
align = (panel["ma5"] > panel["ma10"]) & (panel["ma10"] > panel["ma20"]) \
    & (panel["ma20"] > panel["ma30"])
rising = (panel["ma5"] > shif("ma5", 1)) & (panel["ma10"] > shif("ma10", 1))
sig_bullish = align & rising & (panel["close"] > panel["hi20"]) \
    & (panel["volume"] >= 1.5 * panel["vol20"])

# 平台破位（向量化：用 rolling 判断连续缩量横盘）
# 简化：5日内有>=4日缩量(<=80%前5日均量)且价格横盘(±12%)，第6日突破5%+
prev5_vol = G["volume"].shift(5).reset_index(level=0, drop=True)
prev5_close = G["close"].shift(5).reset_index(level=0, drop=True)
plat_vol_ok = panel["volume"] <= 0.8 * prev5_vol
plat_price_ok = (panel["low"] >= prev5_close * 0.88) & (panel["high"] <= prev5_close * 1.12)
# 5日滚动窗口内满足天数>=4
plat_pass = plat_vol_ok & plat_price_ok
plat_count = plat_pass.groupby(panel["code6"]).rolling(5, min_periods=4).sum().reset_index(level=0, drop=True)
sig_plat = (plat_count >= 4) & (panel["close"] > prev5_close * 1.05)
print(f"  平台破位信号: {sig_plat.sum()}", flush=True)

# 信号映射：date -> set of code6
def sig_to_map(sig_series):
    m = {}
    sub = panel[sig_series]
    for d, grp in sub.groupby("date"):
        m[d] = set(grp["code6"])
    return m

signal_maps = {
    "macd_gold": sig_to_map(panel["macd_gold"] & panel["dif_pos"]),
    "macd_gold_water": sig_to_map(panel["macd_gold"] & (~panel["dif_pos"])),
    "kdj_oversold": sig_to_map(panel["kdj_gold"] & panel["kdj_oversold"]),
    "rsi_oversold": sig_to_map(panel["rsi"] < 30),
    "boll_lower": sig_to_map(panel["close"] < panel["boll_dn"]),
    "oversold_yang": sig_to_map(sig_oversold),
    "platform_breakout": sig_to_map(sig_plat),
    "bullish_align": sig_to_map(sig_bullish),
}

STRATEGY_NAMES = {
    "macd_gold": "MACD金叉",
    "macd_gold_water": "MACD水下金叉",
    "kdj_oversold": "KDJ超卖金叉",
    "rsi_oversold": "RSI超卖反弹",
    "boll_lower": "布林下轨反弹",
    "oversold_yang": "超跌首阳",
    "platform_breakout": "平台破位",
    "bullish_align": "多头排列突破",
}
print(f"  信号映射完成: {len(signal_maps)} 个策略", flush=True)

# ========== 组合管理器 ==========
class Portfolio:
    __slots__ = ["cash", "positions", "trades", "peak", "day_records", "initial"]

    def __init__(self, capital=1_000_000):
        self.cash = capital
        self.positions = {}
        self.trades = []
        self.peak = capital
        self.day_records = []
        self.initial = capital

    def total_value(self, prices):
        v = self.cash
        for code6, pos in self.positions.items():
            px = prices.get(code6, pos["buy_price"])
            v += pos["shares"] * px
        return v

    def buy(self, code6, date, price, shares, strategy, reason):
        cost = shares * price
        if cost > self.cash * 0.95:
            shares = int(self.cash * 0.95 / price / 100) * 100
            if shares <= 0:
                return False
            cost = shares * price
        self.cash -= cost
        self.positions[code6] = {
            "shares": shares, "buy_price": price, "buy_date": date,
            "strategy": strategy, "reason": reason,
        }
        self.trades.append({
            "date": str(date.date()), "code6": code6, "action": "BUY",
            "price": round(price, 2), "shares": shares,
            "cost": round(cost, 2), "strategy": strategy,
            "reason": reason, "cash_after": round(self.cash, 2),
        })
        return True

    def sell(self, code6, date, price, reason, prices=None):
        pos = self.positions.get(code6)
        if not pos:
            return False
        proceeds = pos["shares"] * price
        profit = proceeds - pos["shares"] * pos["buy_price"]
        self.cash += proceeds
        ret = profit / (pos["shares"] * pos["buy_price"])
        self.trades.append({
            "date": str(date.date()), "code6": code6, "action": "SELL",
            "price": round(price, 2), "shares": pos["shares"],
            "proceeds": round(proceeds, 2), "profit": round(profit, 2),
            "return_pct": round(ret * 100, 2), "strategy": pos["strategy"],
            "reason": reason, "hold_days": (date - pos["buy_date"]).days,
            "cash_after": round(self.cash, 2),
        })
        del self.positions[code6]
        return True

    def check_sells(self, date, prices, tp, sl, mh):
        to_sell = []
        for code6, pos in list(self.positions.items()):
            px = prices.get(code6, pos["buy_price"])
            if px is None:
                continue
            ret = px / pos["buy_price"] - 1
            hold = (date - pos["buy_date"]).days
            if ret >= tp:
                to_sell.append((code6, px, f"止盈{ret*100:.1f}%"))
            elif ret <= sl:
                to_sell.append((code6, px, f"止损{ret*100:.1f}%"))
            elif hold >= mh:
                to_sell.append((code6, px, f"超时{hold}日"))
        for code6, px, reason in to_sell:
            self.sell(code6, date, px, reason, prices)

    def record_day(self, date, prices):
        v = self.total_value(prices)
        self.day_records.append({
            "date": str(date.date()), "cash": round(self.cash, 2),
            "positions": len(self.positions), "total_value": round(v, 2),
            "return_pct": round((v / self.initial - 1) * 100, 2),
        })
        self.peak = max(self.peak, v)
        return v


# ========== 单轮模拟 ==========
def run_round(round_id, strategy_key, params, start_date=None):
    sig_map = signal_maps[strategy_key]
    tp = params.get("take_profit", 0.05)
    sl = params.get("stop_loss", -0.03)
    mh = params.get("max_hold", 5)
    max_pos = params.get("max_positions", 5)
    pos_size = params.get("pos_size", 0.15)
    t0 = params.get("t0", True)

    pf = Portfolio(1_000_000)

    if start_date is None:
        start_idx = random.randint(30, len(all_dates) - 80)
        start_date = all_dates[start_idx]
    else:
        start_idx = all_dates.index(start_date)

    for di in range(start_idx, min(start_idx + 60, len(all_dates))):
        date = all_dates[di]
        day_data = panel_by_date.get(date)
        if day_data is None:
            continue

        prices = dict(zip(day_data["code6"], day_data["close"]))
        pf.check_sells(date, prices, tp, sl, mh)

        if len(pf.positions) < max_pos:
            candidates = list(sig_map.get(date, set()))
            random.shuffle(candidates)
            for code6 in candidates[:max_pos - len(pf.positions)]:
                if code6 in pf.positions:
                    continue
                sub = panel_by_code.get(code6)
                if sub is None:
                    continue
                idx_list = sub.index[sub["date"] == date]
                if len(idx_list) == 0:
                    continue
                pos = idx_list[0]
                buy_price = sub.iloc[pos]["open"]
                if buy_price <= 0:
                    continue
                total_val = pf.total_value(prices)
                target = total_val * pos_size
                shares = int(target / buy_price / 100) * 100
                if shares <= 0:
                    continue
                if pf.buy(code6, date, buy_price, shares, strategy_key, STRATEGY_NAMES[strategy_key]):
                    if t0:
                        sell_px = sub.iloc[pos]["close"]
                        ret = sell_px / buy_price - 1
                        if ret >= tp:
                            pf.sell(code6, date, sell_px, f"T+0止盈{ret*100:.1f}%", prices)
                        elif ret <= sl:
                            pf.sell(code6, date, sell_px, f"T+0止损{ret*100:.1f}%", prices)

        v = pf.record_day(date, prices)

        if v < 100_000:
            pf.trades.append({"date": str(date.date()), "code6": "PORTFOLIO",
                "action": "ROUND_END", "reason": "资产跌破10万", "total_value": round(v, 2)})
            break
        if v >= 10_000_000:
            pf.trades.append({"date": str(date.date()), "code6": "PORTFOLIO",
                "action": "ROUND_END", "reason": "资产达到1000万", "total_value": round(v, 2)})
            break

    last_date = all_dates[min(start_idx + 59, len(all_dates) - 1)]
    final_prices = {}
    for code6 in list(pf.positions.keys()):
        sub = panel_by_code.get(code6)
        if sub is not None:
            idx_list = sub.index[sub["date"] <= last_date]
            if len(idx_list) > 0:
                final_prices[code6] = sub.iloc[idx_list[-1]]["close"]
    for code6 in list(pf.positions.keys()):
        pf.sell(code6, last_date, final_prices.get(code6, 0), "最终清算", final_prices)

    final_value = pf.total_value(final_prices)
    sells = [t for t in pf.trades if t["action"] == "SELL"]
    wins = sum(1 for t in sells if t.get("profit", 0) > 0)
    return {
        "round_id": round_id, "strategy": strategy_key,
        "strategy_name": STRATEGY_NAMES[strategy_key],
        "start_date": str(start_date.date()),
        "end_date": str(last_date.date()),
        "initial": 1_000_000, "final_value": round(final_value, 2),
        "return_pct": round((final_value / 1_000_000 - 1) * 100, 2),
        "peak": round(pf.peak, 2),
        "max_drawdown": round((pf.peak - final_value) / pf.peak * 100, 2) if pf.peak > 0 else 0,
        "n_trades": len(pf.trades),
        "n_buys": sum(1 for t in pf.trades if t["action"] == "BUY"),
        "n_sells": len(sells),
        "win_rate": round(wins / max(1, len(sells)) * 100, 1),
        "trades": pf.trades, "daily": pf.day_records, "params": params,
    }


# ========== 智能优化器 ==========
class Optimizer:
    def __init__(self):
        self.history = []
        self.scores = {}
        self.best_strategy = "macd_gold"
        self.best_return = -999
        self.best_params = {}

    def decide(self, rid):
        if rid == 1:
            strat = random.choice(list(STRATEGY_NAMES.keys()))
            params = {"take_profit": random.choice([0.03, 0.05, 0.08]),
                      "stop_loss": random.choice([-0.02, -0.03, -0.05]),
                      "max_hold": random.choice([3, 5, 7]),
                      "max_positions": random.choice([3, 5, 8]),
                      "pos_size": random.choice([0.10, 0.15, 0.20]),
                      "t0": random.choice([True, False])}
            return strat, params

        for r in self.history:
            self.scores.setdefault(r["strategy"], []).append(r["return_pct"])

        scored = {k: np.mean(v) for k, v in self.scores.items()}
        best_key = max(scored, key=scored.get) if scored else self.best_strategy

        if random.random() < 0.75 and scored:
            strat = best_key
        else:
            unexplored = [k for k in STRATEGY_NAMES if k not in self.scores]
            strat = random.choice(unexplored) if unexplored else best_key

        if random.random() < 0.3:
            params = {"take_profit": random.choice([0.03, 0.05, 0.08, 0.10]),
                      "stop_loss": random.choice([-0.02, -0.03, -0.05, -0.07]),
                      "max_hold": random.choice([3, 5, 7, 10]),
                      "max_positions": random.choice([3, 5, 8]),
                      "pos_size": random.choice([0.10, 0.15, 0.20]),
                      "t0": random.choice([True, False])}
        else:
            best_r = max(self.history, key=lambda r: r["return_pct"])
            params = best_r["params"].copy() if best_r["params"] else {
                "take_profit": 0.05, "stop_loss": -0.03, "max_hold": 5,
                "max_positions": 5, "pos_size": 0.15, "t0": True}
        return strat, params

    def update(self, result):
        self.history.append(result)
        if result["return_pct"] > self.best_return:
            self.best_return = result["return_pct"]
            self.best_strategy = result["strategy"]
            self.best_params = result["params"]


# ========== 主循环 ==========
def main():
    optimizer = Optimizer()
    all_rounds = []

    print(f"开始100轮模拟交易...", flush=True)
    print(f"初始资金: 100万 | 结束条件: <10万 或 >1000万 | 每轮60交易日\n", flush=True)

    for i in range(1, 101):
        strat, params = optimizer.decide(i)
        result = run_round(i, strat, params)
        optimizer.update(result)
        all_rounds.append(result)

        round_dir = OUT / f"round_{i:03d}"
        round_dir.mkdir(exist_ok=True)

        if result["trades"]:
            all_fields = set()
            for t in result["trades"]:
                all_fields.update(t.keys())
            fieldnames = list(all_fields)
            with open(round_dir / "trades.csv", "w", newline="", encoding="utf-8-sig") as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                writer.writeheader()
                writer.writerows(result["trades"])

        if result["daily"]:
            with open(round_dir / "portfolio_daily.csv", "w", newline="", encoding="utf-8-sig") as f:
                writer = csv.DictWriter(f, fieldnames=list(result["daily"][0].keys()))
                writer.writeheader()
                writer.writerows(result["daily"])

        with open(round_dir / "summary.json", "w", encoding="utf-8") as f:
            json.dump({k: v for k, v in result.items() if k not in ("trades", "daily")},
                      f, ensure_ascii=False, indent=2)

        with open(OUT / "all_rounds_summary.csv", "a", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=[
                "round_id", "strategy", "strategy_name", "start_date", "end_date",
                "initial", "final_value", "return_pct", "peak", "max_drawdown",
                "n_trades", "n_buys", "n_sells", "win_rate",
                "take_profit", "stop_loss", "max_hold", "max_positions", "pos_size", "t0"])
            if i == 1:
                writer.writeheader()
            writer.writerow({
                "round_id": i, "strategy": strat, "strategy_name": result["strategy_name"],
                "start_date": result["start_date"], "end_date": result["end_date"],
                "initial": result["initial"], "final_value": result["final_value"],
                "return_pct": result["return_pct"], "peak": result["peak"],
                "max_drawdown": result["max_drawdown"], "n_trades": result["n_trades"],
                "n_buys": result["n_buys"], "n_sells": result["n_sells"],
                "win_rate": result["win_rate"],
                "take_profit": params.get("take_profit", ""),
                "stop_loss": params.get("stop_loss", ""),
                "max_hold": params.get("max_hold", ""),
                "max_positions": params.get("max_positions", ""),
                "pos_size": params.get("pos_size", ""),
                "t0": params.get("t0", ""),
            })

        ret = result["return_pct"]
        flag = "OK" if ret > 0 else "X"
        print(f"  R{i:3d}/100 | {result['strategy_name']:10s} | "
              f"{ret:+7.2f}% | val={result['final_value']:>12,.0f} | "
              f"B={result['n_buys']} S={result['n_sells']} | WR={result['win_rate']:.0f}% | {flag}", flush=True)

    # 汇总
    all_trades = []
    for r in all_rounds:
        for t in r["trades"]:
            t["round_id"] = r["round_id"]
            t["strategy"] = r["strategy_name"]
            all_trades.append(t)
    if all_trades:
        all_fields = set()
        for t in all_trades:
            all_fields.update(t.keys())
        with open(OUT / "all_trades.csv", "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=list(all_fields))
            writer.writeheader()
            writer.writerows(all_trades)

    with open(OUT / "optimization_log.csv", "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=[
            "round_id", "strategy", "strategy_name", "return_pct", "final_value",
            "take_profit", "stop_loss", "max_hold", "max_positions", "pos_size", "t0",
            "best_so_far", "best_return"])
        writer.writeheader()
        for r in all_rounds:
            writer.writerow({
                "round_id": r["round_id"], "strategy": r["strategy"],
                "strategy_name": r["strategy_name"], "return_pct": r["return_pct"],
                "final_value": r["final_value"],
                "take_profit": r["params"].get("take_profit", ""),
                "stop_loss": r["params"].get("stop_loss", ""),
                "max_hold": r["params"].get("max_hold", ""),
                "max_positions": r["params"].get("max_positions", ""),
                "pos_size": r["params"].get("pos_size", ""),
                "t0": r["params"].get("t0", ""),
                "best_so_far": optimizer.best_strategy,
                "best_return": round(optimizer.best_return, 2),
            })

    rets = [r["return_pct"] for r in all_rounds]
    summary = {
        "total_rounds": 100,
        "avg_return": round(float(np.mean(rets)), 2),
        "median_return": round(float(np.median(rets)), 2),
        "best_return": round(max(rets), 2),
        "worst_return": round(min(rets), 2),
        "profitable_rounds": sum(1 for r in rets if r > 0),
        "avg_final_value": round(float(np.mean([r["final_value"] for r in all_rounds])), 0),
        "best_strategy": STRATEGY_NAMES.get(optimizer.best_strategy, optimizer.best_strategy),
        "best_params": {k: v for k, v in optimizer.best_params.items() if isinstance(v, (int, float, bool))},
    }
    for r in all_rounds:
        summary.setdefault("strategy_usage", {})
        summary["strategy_usage"][r["strategy"]] = summary["strategy_usage"].get(r["strategy"], 0) + 1

    with open(OUT / "final_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    dashboard_data = {
        "rounds": [{
            "round_id": r["round_id"], "strategy": r["strategy_name"],
            "return_pct": r["return_pct"], "final_value": r["final_value"],
            "n_buys": r["n_buys"], "n_sells": r["n_sells"],
            "win_rate": r["win_rate"], "start_date": r["start_date"],
            "max_drawdown": r["max_drawdown"],
        } for r in all_rounds],
        "summary": summary,
        "trades_sample": all_trades[:200],
    }
    with open(OUT / "dashboard_data.json", "w", encoding="utf-8") as f:
        json.dump(dashboard_data, f, ensure_ascii=False, default=str)

    print(f"\n{'='*60}", flush=True)
    print(f"100轮模拟完成!", flush=True)
    print(f"  平均收益: {summary['avg_return']:+.2f}%", flush=True)
    print(f"  中位收益: {summary['median_return']:+.2f}%", flush=True)
    print(f"  最佳: {summary['best_return']:+.2f}%", flush=True)
    print(f"  最差: {summary['worst_return']:+.2f}%", flush=True)
    print(f"  盈利轮次: {summary['profitable_rounds']}/100", flush=True)
    print(f"  最佳策略: {summary['best_strategy']}", flush=True)
    print(f"  最佳参数: {summary['best_params']}", flush=True)
    print(f"\n数据保存在: {OUT}", flush=True)


if __name__ == "__main__":
    main()

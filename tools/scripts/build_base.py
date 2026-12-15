# -*- coding: utf-8 -*-
"""生成盘中扫描基准数据 results/base.json。

静态条件（截至最近一个收盘日）在服务端算好，客户端只拉实时行情，
用当日实时价/量判定动态条件，从而做到交易时段内持续扫描。

输出字段（每只股票一个数组，顺序见 FIELDS 注释）：
[code6, name, close, open, dif, dea, h1, h2, h3, h4,
 ma5, ma10, ma20, vol20, hi20, lim20, down5, rsi6, c1..c5]
"""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DAILY = ROOT / "data" / "daily"
META = ROOT / "data" / "meta" / "stock_list.parquet"
OUT = ROOT / "results" / "base.json"


def main() -> None:
    files = sorted(DAILY.glob("ts_code=*.parquet"))
    panel = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
    panel["date"] = pd.to_datetime(panel["date"])
    panel["code6"] = panel["code"].astype(str).str[-6:]
    for c in ("open", "high", "low", "close", "preclose", "volume"):
        panel[c] = pd.to_numeric(panel[c], errors="coerce")
    panel = panel[panel["code6"].str.match(r"^(00|60)\d{4}$")]
    panel = panel[pd.to_numeric(panel["tradestatus"], errors="coerce").fillna(1) == 1]
    panel = panel[pd.to_numeric(panel["isST"], errors="coerce").fillna(0) == 0]
    panel = panel.sort_values(["code6", "date"]).reset_index(drop=True)

    # 盘中构建时剔除当日未收盘的半根 K 线，基准固定为上一交易日收盘
    bj_now = datetime.now(timezone(timedelta(hours=8)))
    if bj_now.hour < 15:
        panel = panel[panel["date"].dt.date < bj_now.date()]

    latest = panel["date"].max()
    meta = pd.read_parquet(META)
    name_map = dict(zip(meta["symbol"].astype(str), meta["name"].astype(str)))

    rows = []
    for code6, sub in panel.groupby("code6", sort=False):
        sub = sub.sort_values("date").reset_index(drop=True)
        if len(sub) < 30 or (latest - sub.iloc[-1]["date"]).days > 10:
            continue
        close = sub["close"]
        ema12 = close.ewm(span=12, adjust=False).mean()
        ema26 = close.ewm(span=26, adjust=False).mean()
        dif = ema12 - ema26
        dea = dif.ewm(span=9, adjust=False).mean()
        hist = (dif - dea) * 2
        h = hist.tail(4).tolist()
        if len(h) < 4:
            continue
        vol20 = sub["volume"].rolling(20, min_periods=10).mean().iloc[-1]
        hi20 = sub["high"].rolling(20).max().iloc[-1]
        lim = int((sub.tail(20)["close"] >=
                   (sub.tail(20)["preclose"] * 1.1).round(2) - 0.011).sum())
        down = int((sub.tail(5)["close"] < sub.tail(5)["open"]).sum())
        diff = close.diff()
        rsi = diff.clip(lower=0).tail(6).mean() / (diff.abs().tail(6).mean() + 0.001) * 100
        d = sub.iloc[-1]
        closes = close.tail(5).tolist()
        rows.append([
            code6, name_map.get(code6, code6),
            round(float(d["close"]), 2), round(float(d["open"]), 2),
            round(float(dif.iloc[-1]), 3), round(float(dea.iloc[-1]), 3),
            *[round(float(x), 3) for x in h],
            round(float(sub["close"].rolling(5).mean().iloc[-1]), 2),
            round(float(sub["close"].rolling(10).mean().iloc[-1]), 2),
            round(float(sub["close"].rolling(20).mean().iloc[-1]), 2),
            round(float(vol20), 0) if pd.notna(vol20) else 0,
            round(float(hi20), 2) if pd.notna(hi20) else 0,
            lim, down, round(float(rsi), 1),
            *[round(float(x), 2) for x in closes],
        ])

    OUT.write_text(json.dumps({"date": str(latest.date()), "stocks": rows},
                              ensure_ascii=False, separators=(",", ":")),
                   encoding="utf-8")
    print("base date:", latest.date(), "stocks:", len(rows),
          "bytes:", OUT.stat().st_size)


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""市场快照 — 为 App 首页/行情页生成指数、涨跌分布、涨幅榜、量比榜、涨停池。

输出: results/market_snapshot.json
"""
import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[2]
DAILY = ROOT / "data" / "daily"
META = ROOT / "data" / "meta" / "stock_list.parquet"
OUT = ROOT / "results" / "market_snapshot.json"

INDEX_LIST = [
    ("sh000001", "上证指数"),
    ("sz399001", "深证成指"),
    ("sz399006", "创业板指"),
    ("sh000300", "沪深300"),
    ("sh000688", "科创50"),
]


def qq_index(code: str) -> dict:
    """腾讯实时行情: v_sh000001="1~上证指数~000001~3629.10~3652.71~..." 字段以 ~ 分隔"""
    r = requests.get("https://qt.gtimg.cn/q=" + code, timeout=8)
    r.encoding = "gbk"
    body = r.text.split('="', 1)[1].rstrip('";\n ')
    f = body.split("~")
    return {
        "code": code,
        "name": f[1],
        "close": float(f[3]),
        "preclose": float(f[4]),
        "open": float(f[5]),
        "amount_wan": float(f[37]) if len(f) > 37 and f[37] else 0.0,
        "time": f[30] if len(f) > 30 else "",
        "chg": float(f[31]) if len(f) > 31 and f[31] else 0.0,
        "pct": float(f[32]) if len(f) > 32 and f[32] else 0.0,
        "high": float(f[33]) if len(f) > 33 and f[33] else 0.0,
        "low": float(f[34]) if len(f) > 34 and f[34] else 0.0,
    }


def index_trend(code: str, n: int = 40) -> list:
    """取近 n 日收盘价做迷你走势图（东财主源，腾讯备用）"""
    try:
        secid = ("1." if code.startswith("sh") else "0.") + code[2:]
        u = ("https://push2his.eastmoney.com/api/qt/stock/kline/get?secid=" + secid +
             "&klt=101&fqt=0&fields1=f1,f2,f3&fields2=f51,f52,f53,f54,f55,f56,f57"
             f"&end=20500101&lmt={n}"
             "&ut=fa5fd1943c7b386f172d6893dbfba10b")
        ks = requests.get(u, timeout=10).json()["data"]["klines"]
        return [float(x.split(",")[2]) for x in ks]
    except Exception:  # noqa: BLE001
        pass
    try:
        u = ("https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=%s,day,,,%d,qfq" % (code, n))
        j = requests.get(u, timeout=10).json()
        d = j["data"][code]
        rows = d.get("qfqday") or d.get("day") or []
        return [float(x[2]) for x in rows]
    except Exception as e:  # noqa: BLE001
        print("  trend fail", code, e)
        return []


def main() -> None:
    t0 = time.time()
    meta = pd.read_parquet(META)
    name_col = next((c for c in ("name", "code_name") if c in meta.columns), None)
    if name_col:
        name_map = dict(zip(meta["symbol"].astype(str), meta[name_col].astype(str)))
    else:
        name_map = {}

    panel = pd.concat(
        [pd.read_parquet(f) for f in sorted(DAILY.glob("ts_code=*.parquet"))],
        ignore_index=True,
    )
    panel["date"] = pd.to_datetime(panel["date"])
    panel["code6"] = panel["code"].astype(str).str[-6:]
    for c in ("open", "high", "low", "close", "preclose", "volume", "amount", "turn", "pctChg"):
        panel[c] = pd.to_numeric(panel[c], errors="coerce")
    panel = panel[pd.to_numeric(panel["tradestatus"], errors="coerce").fillna(1) == 1]
    panel = panel[pd.to_numeric(panel["isST"], errors="coerce").fillna(0) == 0]
    panel = panel[panel["code6"].str.match(r"^(00|60)\d{4}$")]
    panel = panel.sort_values(["code6", "date"]).reset_index(drop=True)
    # 盘中执行时排除当日未收盘 K 线
    bj_now = datetime.now(timezone(timedelta(hours=8)))
    if bj_now.hour < 15:
        panel = panel[panel["date"].dt.date < bj_now.date()]

    latest = panel["date"].max()
    day = panel[panel["date"] == latest].copy()
    day["name"] = day["code6"].map(name_map).fillna(day["code6"])
    print("快照日期:", latest.date(), "股票数:", len(day))

    # ---- 涨跌分布 ----
    pct = day["pctChg"].fillna(0)
    up = int((pct > 0).sum())
    dn = int((pct < 0).sum())
    flat = int((pct == 0).sum())
    limit_up = day[(day["close"] >= (day["preclose"] * 1.1).round(2) - 0.011)]
    limit_dn = day[(day["close"] <= (day["preclose"] * 0.9).round(2) + 0.011)]

    bins = [(-100, -7), (-7, -5), (-5, -3), (-3, -1), (-1, 0), (0, 0.0001),
            (0.0001, 1), (1, 3), (3, 5), (5, 7), (7, 100)]
    bin_labels = ["≤-7", "-7~-5", "-5~-3", "-3~-1", "-1~0", "平", "0~1", "1~3", "3~5", "5~7", "≥7"]
    hist = []
    for (lo, hi), lb in zip(bins, bin_labels):
        if lb == "平":
            cnt = int((pct == 0).sum())
        elif lb == "≤-7":
            cnt = int((pct <= -7).sum())
        elif lb == "≥7":
            cnt = int((pct >= 7).sum())
        else:
            cnt = int(((pct > lo) & (pct <= hi)).sum())
        hist.append({"label": lb, "count": cnt, "side": 0 if lb == "平" else (-1 if lo < 0 else 1)})

    # ---- 连板统计 ----
    panel["is_lim"] = panel["close"] >= (panel["preclose"] * 1.1).round(2) - 0.011
    def streak(code):
        s = panel[panel["code6"] == code]["is_lim"].tolist()
        n = 0
        for v in reversed(s):
            if v:
                n += 1
            else:
                break
        return n

    lim_rows = []
    for _, r in limit_up.iterrows():
        lim_rows.append({
            "code": r["code6"], "name": r["name"], "close": round(float(r["close"]), 2),
            "pct": round(float(r["pctChg"]), 1),
            "turn": round(float(r["turn"] or 0), 2),
            "amount": round(float(r["amount"] or 0) / 1e8, 2),
            "boards": streak(r["code6"]),
        })
    lim_rows.sort(key=lambda x: (-x["boards"], -x["amount"]))

    # ---- 20 日均量（量比榜） ----
    panel["vol20"] = panel.groupby("code6")["volume"].transform(
        lambda s: s.rolling(20, min_periods=10).mean()
    )
    day = panel[panel["date"] == latest].copy()
    day["name"] = day["code6"].map(name_map).fillna(day["code6"])
    day["volR"] = (day["volume"] / day["vol20"]).round(2)

    def pack(df, extra="volR"):
        out = []
        for _, r in df.iterrows():
            out.append({
                "code": r["code6"], "name": r["name"],
                "close": round(float(r["close"]), 2),
                "pct": round(float(r["pctChg"]), 2),
                "turn": round(float(r["turn"] or 0), 2),
                "amount": round(float(r["amount"] or 0) / 1e8, 2),
                "volR": round(float(r.get(extra) or 0), 2),
                "amp": round(float((r["high"] - r["low"]) / r["preclose"] * 100), 2) if r["preclose"] else 0,
            })
        return out

    gainers = pack(day.sort_values("pctChg", ascending=False).head(20))
    volrs = pack(day[day["amount"] > 5e7].sort_values("volR", ascending=False).head(20))

    # ---- 指数 ----
    indices = []
    for code, cn in INDEX_LIST:
        try:
            q = qq_index(code)
            q["label"] = cn
            q["trend"] = index_trend(code, 40)
            indices.append(q)
            print("  指数", cn, q["close"], q["pct"], "trend", len(q["trend"]))
        except Exception as e:  # noqa: BLE001
            print("  指数失败", cn, e)

    snap = {
        "date": str(latest.date()),
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "indices": indices,
        "breadth": {
            "total": int(len(day)), "up": up, "down": dn, "flat": flat,
            "limitUp": int(len(limit_up)), "limitDown": int(len(limit_dn)),
            "avgPct": round(float(pct.mean()), 2),
            "medianPct": round(float(pct.median()), 2),
            "upRatio": round(up / max(len(day), 1) * 100, 1),
            "turnover": round(float(day["amount"].sum() / 1e12), 2),
        },
        "hist": hist,
        "gainers": gainers,
        "volr": volrs,
        "limits": lim_rows[:30],
    }
    OUT.write_text(json.dumps(snap, ensure_ascii=False, indent=1), encoding="utf-8")
    print("已写出:", OUT, "耗时 %.1fs" % (time.time() - t0))


if __name__ == "__main__":
    main()

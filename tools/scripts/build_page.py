# -*- coding: utf-8 -*-
"""把扫描结果 + 市场快照注入页面模板，产出 index.html（公网 + APK assets 各一份）"""
import json
import shutil
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
TPL = ROOT / "tools" / "scripts" / "page_template.html"
SIG = ROOT / "results" / "qibao_scanner.json"
MKT = ROOT / "results" / "market_snapshot.json"
BASE = ROOT / "results" / "base.json"
REVIEW = ROOT / "results" / "review.json"
STOCK_LIST = ROOT / "data" / "meta" / "stock_list.parquet"
OUT_WEB = ROOT / "deploy" / "qibao" / "index.html"
OUT_APK = Path(r"C:\Users\liuni\qibao_app\app\src\main\assets\index.html")


def main():
    html = TPL.read_text(encoding="utf-8")
    sig = json.loads(SIG.read_text(encoding="utf-8"))
    mkt = json.loads(MKT.read_text(encoding="utf-8"))
    base = json.loads(BASE.read_text(encoding="utf-8"))
    html = html.replace("__DATA_JSON__", json.dumps(sig, ensure_ascii=False, separators=(",", ":")))
    html = html.replace("__MARKET_JSON__", json.dumps(mkt, ensure_ascii=False, separators=(",", ":")))
    html = html.replace("__BASE_JSON__", json.dumps(base, ensure_ascii=False, separators=(",", ":")))
    review = json.loads(REVIEW.read_text(encoding="utf-8")) if REVIEW.exists() else {
        "history": {}, "positions": [], "summary": {"positions": 0, "holding": 0,
        "stopped": 0, "wins": 0, "losses": 0, "avgRet": 0, "totalPnl": 0,
        "capitalPerStock": 100000}}
    html = html.replace("__REVIEW_JSON__", json.dumps(review, ensure_ascii=False, separators=(",", ":")))

    universe = []
    if STOCK_LIST.exists():
        df = pd.read_parquet(STOCK_LIST)
        code_col = "symbol" if "symbol" in df.columns else "ts_code"
        name_col = next((c for c in ("name", "code_name") if c in df.columns), None)
        if name_col:
            universe = [[str(c), str(n)] for c, n in zip(df[code_col], df[name_col]) if str(c).isdigit()]
    html = html.replace("__UNIVERSE_JSON__", json.dumps(universe, ensure_ascii=False, separators=(",", ":")))
    if ("__DATA_JSON__" in html or "__MARKET_JSON__" in html or
            "__BASE_JSON__" in html or "__UNIVERSE_JSON__" in html or "__REVIEW_JSON__" in html):
        raise SystemExit("占位符替换失败")

    OUT_WEB.parent.mkdir(parents=True, exist_ok=True)
    OUT_WEB.write_text(html, encoding="utf-8")
    print("公网页面:", OUT_WEB, len(html), "bytes")
    if OUT_APK.parent.exists():
        shutil.copyfile(OUT_WEB, OUT_APK)
        print("APK 资源:", OUT_APK)


if __name__ == "__main__":
    main()

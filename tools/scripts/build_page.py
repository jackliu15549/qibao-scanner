# -*- coding: utf-8 -*-
"""把扫描结果 + 市场快照注入页面模板，产出 index.html（公网 + APK assets 各一份）"""
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TPL = ROOT / "tools" / "scripts" / "page_template.html"
SIG = ROOT / "results" / "qibao_scanner.json"
MKT = ROOT / "results" / "market_snapshot.json"
OUT_WEB = ROOT / "deploy" / "qibao" / "index.html"
OUT_APK = Path(r"C:\Users\liuni\qibao_app\app\src\main\assets\index.html")


def main():
    html = TPL.read_text(encoding="utf-8")
    sig = json.loads(SIG.read_text(encoding="utf-8"))
    mkt = json.loads(MKT.read_text(encoding="utf-8"))
    html = html.replace("__DATA_JSON__", json.dumps(sig, ensure_ascii=False, separators=(",", ":")))
    html = html.replace("__MARKET_JSON__", json.dumps(mkt, ensure_ascii=False, separators=(",", ":")))
    if "__DATA_JSON__" in html or "__MARKET_JSON__" in html:
        raise SystemExit("占位符替换失败")

    OUT_WEB.parent.mkdir(parents=True, exist_ok=True)
    OUT_WEB.write_text(html, encoding="utf-8")
    print("公网页面:", OUT_WEB, len(html), "bytes")
    if OUT_APK.parent.exists():
        shutil.copyfile(OUT_WEB, OUT_APK)
        print("APK 资源:", OUT_APK)


if __name__ == "__main__":
    main()

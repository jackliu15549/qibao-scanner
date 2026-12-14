# -*- coding: utf-8 -*-
"""每日流水线：扫描信号 → 生成市场快照 → 构建页面 → 写入部署目录

用法: python tools/update_and_deploy.py
之后用 sites 工具重新发布 deploy/qibao 目录即可。
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(r"F:\股票量化测试")
DEPLOY = ROOT / "deploy" / "qibao"
PY = sys.executable


def run(title, args):
    print("\n" + "=" * 52)
    print("  " + title)
    print("=" * 52)
    r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = (r.stdout or "").strip()
    print(out[-1200:] if len(out) > 1200 else out)
    if r.returncode != 0:
        print("失败:")
        print((r.stderr or "")[-1500:])
        sys.exit(1)
    return out


run("[1/3] 扫描起爆信号", [PY, str(ROOT / "tools" / "scripts" / "qibao_scanner.py")])
run("[2/3] 生成市场快照（指数/涨跌分布/榜单/涨停池）",
    [PY, str(ROOT / "tools" / "scripts" / "market_snapshot.py")])
run("[3/3] 构建页面（注入数据 → deploy/qibao/index.html + APK assets）",
    [PY, str(ROOT / "tools" / "scripts" / "build_page.py")])

print("\n" + "=" * 52)
print("  完成")
print("  本地预览: python -m http.server 8899 --directory deploy/qibao")
print("  公网地址: https://qibao-scanner.app.workbuddy.host/?sharecode=AUEXNH3RJJ")
print("  发布目录: " + str(DEPLOY))
print("=" * 52)

# -*- coding: utf-8 -*-
"""总控流水线：数据采集完成后一键运行
normalize_daily → build_authoritative_events → leader_filter → fakefall_detect → engine
每步失败即停，输出各步行数供对账。
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PY = ROOT / "tools" / "venv" / "Scripts" / "python.exe"
STEPS = [
    ("normalize_daily", ROOT / "tools" / "scripts" / "normalize_daily.py"),
    ("authoritative_events", ROOT / "tools" / "scripts" / "build_authoritative_events.py"),
    ("leader_filter", ROOT / "backtest" / "leader_filter.py"),
    ("fakefall_detect", ROOT / "tools" / "scripts" / "fakefall_detect.py"),
    ("engine", ROOT / "backtest" / "engine.py"),
]

for name, script in STEPS:
    print(f"\n{'='*20} STEP: {name} {'='*20}", flush=True)
    r = subprocess.run([PY, str(script)], cwd=ROOT)
    if r.returncode != 0:
        print(f"!!! STEP {name} FAILED (exit {r.returncode}), pipeline stopped")
        sys.exit(r.returncode)

print("\n=== PIPELINE DONE ===")

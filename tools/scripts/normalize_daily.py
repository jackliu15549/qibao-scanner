# -*- coding: utf-8 -*-
"""日线 Parquet 类型归一化：baostock 全字符串返回 → 数值类型
在 fetch_daily.py 完成后运行一次：tools/venv/Scripts/python.exe tools/scripts/normalize_daily.py
"""
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DAILY = ROOT / "data" / "daily"

CAST = {
    "open": "float64", "high": "float64", "low": "float64", "close": "float64",
    "preclose": "float64", "amount": "float64",
    "turn": "float64", "pctChg": "float64",
    # 整数列：停牌日 baostock 返回空串 → coerce 后 NaN，用默认值填充再转
    "volume": ("int64", 0), "tradestatus": ("int64", 1),
    "isST": ("int64", 0), "adjustflag": ("int64", 3),
}

INT_DEFAULT = {"volume": 0, "tradestatus": 1, "isST": 0, "adjustflag": 3}

files = sorted(DAILY.glob("ts_code=*.parquet"))
print(f"normalizing {len(files)} files ...")
for i, f in enumerate(files, 1):
    df = pd.read_parquet(f)
    for col, spec in CAST.items():
        if col in df.columns:
            if isinstance(spec, tuple):
                df[col] = pd.to_numeric(df[col], errors="coerce").fillna(INT_DEFAULT[col]).astype(spec[0])
            else:
                df[col] = pd.to_numeric(df[col], errors="coerce").astype(spec)
    df["date"] = pd.to_datetime(df["date"])
    df.to_parquet(f, index=False)
    if i % 200 == 0:
        print(f"  ...{i}/{len(files)}", flush=True)
print(f"=== done: {len(files)} files normalized ===")

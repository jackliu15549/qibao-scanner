# -*- coding: utf-8 -*-
"""Fetch stock list using baostock (no API token needed)."""
import socket
from pathlib import Path

import baostock as bs
import pandas as pd

socket.setdefaulttimeout(90)
ROOT = Path(__file__).resolve().parents[2]

lg = bs.login()
rs = bs.query_stock_basic()
rows = []
while (rs.error_code == "0") and rs.next():
    rows.append(rs.get_row_data())
bs.logout()

df = pd.DataFrame(rows, columns=rs.fields)
# baostock code format: sh.600000 / sz.000001
code = df["code"].astype(str)
suffix = code.str[:3].map({"sh.": ".SH", "sz.": ".SZ"}).fillna("")
df["ts_code"] = code.str[-6:] + suffix
if "code_name" in df.columns and "name" not in df.columns:
    df["name"] = df["code_name"]
df["symbol"] = df["code"].str[-6:]
df["is_main"] = df["code"].str.match(r"^(sh\.60|sz\.00)\d{4}$")

out = ROOT / "data" / "meta" / "stock_list.parquet"
out.parent.mkdir(parents=True, exist_ok=True)
df.to_parquet(out, index=False)
print(f"saved: {out}, total={len(df)}, main={df['is_main'].sum()}")

# -*- coding: utf-8 -*-
"""zzshare 客户端封装：限速、重试、Parquet 落盘工具"""
import time
from pathlib import Path

import pandas as pd
from zzshare.client import DataApi

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"

# 匿名限速 30 次/分 → 2 秒间隔留余量
REQUEST_INTERVAL = 2.0


class ZzClient:
    def __init__(self, token=None):
        self.api = DataApi(token=token)
        self._last_ts = 0.0

    def _throttle(self):
        wait = REQUEST_INTERVAL - (time.time() - self._last_ts)
        if wait > 0:
            time.sleep(wait)
        self._last_ts = time.time()

    def call(self, name, **kwargs):
        """带限速的接口调用，异常向上抛"""
        self._throttle()
        return getattr(self.api, name)(**kwargs)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        self.api.close()

    @staticmethod
    def to_parquet(df, rel_path, dedup_cols=None):
        """DataFrame → Parquet 落盘，可带去重"""
        path = DATA / rel_path
        path.parent.mkdir(parents=True, exist_ok=True)
        if dedup_cols and dedup_cols and len(df) > 0:
            df = df.drop_duplicates(subset=dedup_cols)
        df.to_parquet(path, index=False)
        return path, len(df)

"""Spark-aware processing helpers with pandas fallback."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from backend.common.logger import get_logger
from backend.data_engine.pandas_processor import PandasProcessor

logger = get_logger("spark_processor")


class SparkProcessor:
    def __init__(self, app_name: str = "DataAgentSpark") -> None:
        self.app_name = app_name
        self._spark = None
        self.pandas_processor = PandasProcessor()

    def _get_spark(self):
        if self._spark is not None:
            return self._spark

        try:
            from pyspark.sql import SparkSession
        except Exception:
            logger.warning("PySpark is unavailable; falling back to pandas.")
            return None

        self._spark = SparkSession.builder.appName(self.app_name).getOrCreate()
        return self._spark

    def read_file(self, file_path: str | Path, file_type: str | None = None, **kwargs: Any):
        spark = self._get_spark()
        if spark is None:
            return self.pandas_processor.read_file(file_path, file_type=file_type, **kwargs)

        path = Path(file_path)
        ext = file_type or path.suffix.lower().lstrip(".")
        if ext in {"csv", "tsv"}:
            reader = spark.read.option("header", True).option("inferSchema", True)
            if ext == "tsv":
                reader = reader.option("sep", "\t")
            return reader.csv(str(path)).toPandas()
        if ext == "parquet":
            return spark.read.parquet(str(path)).toPandas()
        if ext == "json":
            return spark.read.json(str(path)).toPandas()
        logger.info("SparkProcessor falling back to pandas for %s", ext)
        return self.pandas_processor.read_file(path, file_type=ext, **kwargs)

    def write_file(self, df, file_path: str | Path, file_type: str | None = None, **kwargs: Any):
        return self.pandas_processor.write_file(df, file_path, file_type=file_type, **kwargs)

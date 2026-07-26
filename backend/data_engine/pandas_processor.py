"""Single-node data processing helpers built on pandas."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterator

import pandas as pd

from backend.common.logger import get_logger
from backend.data_engine.text_serializer import TextSerializer

logger = get_logger("pandas_processor")
DEFAULT_CHUNK_SIZE = 50_000


def _write_text_file(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    logger.info("Written text output to %s (%d chars)", path, len(content))
    return path


class PandasProcessor:
    def __init__(self, chunk_size: int = DEFAULT_CHUNK_SIZE) -> None:
        self.chunk_size = chunk_size

    @staticmethod
    def read_file(file_path: str | Path, file_type: str | None = None, **kwargs: Any) -> pd.DataFrame:
        path = Path(file_path)
        ext = file_type or path.suffix.lower().lstrip(".")

        readers = {
            "csv": pd.read_csv,
            "tsv": lambda f, **kw: pd.read_csv(f, sep="\t", **kw),
            "excel": pd.read_excel,
            "xls": pd.read_excel,
            "xlsx": pd.read_excel,
            "parquet": pd.read_parquet,
            "json": pd.read_json,
        }

        reader = readers.get(ext)
        if reader is None:
            raise ValueError(f"Unsupported file type: {ext}")

        if ext in {"csv", "tsv", "json", "txt"} and "encoding" not in kwargs:
            kwargs["encoding"] = "utf-8"

        logger.info("Reading file %s as %s", path, ext)
        try:
            df = reader(str(path), **kwargs)
        except Exception as exc:
            if isinstance(exc, pd.errors.EmptyDataError) or "No columns to parse" in str(exc):
                logger.warning("Empty file detected: %s, returning empty DataFrame", path)
                return pd.DataFrame()
            raise
        logger.info("Loaded %s rows and %s columns", len(df), len(df.columns))
        return df

    def read_chunks(self, file_path: str | Path, file_type: str | None = None, **kwargs: Any) -> Iterator[pd.DataFrame]:
        path = Path(file_path)
        ext = file_type or path.suffix.lower().lstrip(".")
        chunk_size = kwargs.pop("chunk_size", self.chunk_size)

        if ext in {"csv", "tsv"}:
            sep = "\t" if ext == "tsv" else ","
            yield from pd.read_csv(str(path), sep=sep, chunksize=chunk_size, **kwargs)
            return

        if ext == "parquet":
            import pyarrow.parquet as pq
            pf = pq.ParquetFile(str(path))
            for batch in pf.iter_batches(batch_size=chunk_size):
                yield batch.to_pandas()
            return

        if ext in {"json", "jsonl"}:
            with open(path, "r", encoding=kwargs.get("encoding", "utf-8")) as f:
                buffer: list[dict[str, Any]] = []
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    buffer.append(json.loads(line))
                    if len(buffer) >= chunk_size:
                        yield pd.DataFrame(buffer)
                        buffer = []
                if buffer:
                    yield pd.DataFrame(buffer)
            return

        df = self.read_file(path, ext, **kwargs)
        for offset in range(0, len(df), self.chunk_size):
            yield df.iloc[offset : offset + self.chunk_size]

    @staticmethod
    def drop_duplicates(df: pd.DataFrame, subset: list[str] | None = None, keep: str = "first") -> pd.DataFrame:
        before = len(df)
        result = df.drop_duplicates(subset=subset, keep=keep).reset_index(drop=True)
        logger.info("Drop duplicates: %s -> %s", before, len(result))
        return result

    @staticmethod
    def fill_missing(df: pd.DataFrame, strategy: dict[str, Any] | None = None) -> pd.DataFrame:
        if strategy is None:
            return df

        for col, cfg in strategy.items():
            if col not in df.columns:
                continue
            method = cfg.get("method", "constant")
            if method == "constant":
                df[col] = df[col].fillna(cfg.get("value", ""))
            elif method == "mean":
                df[col] = df[col].fillna(df[col].mean())
            elif method == "median":
                df[col] = df[col].fillna(df[col].median())
            elif method == "mode":
                mode_value = df[col].mode()
                df[col] = df[col].fillna(mode_value.iloc[0] if not mode_value.empty else "")
            elif method == "ffill":
                df[col] = df[col].ffill()
            elif method == "bfill":
                df[col] = df[col].bfill()
        return df
#type_map：目标类型，产物。
    @staticmethod
    def cast_types(df: pd.DataFrame, type_map: dict[str, str]) -> pd.DataFrame:
        for col, dtype in type_map.items():
            if col not in df.columns:
                continue
            try:
                if dtype.startswith("datetime"):
                    df[col] = pd.to_datetime(df[col], errors="coerce")
                else:
                    df[col] = df[col].astype(dtype)
            except (TypeError, ValueError) as exc:
                logger.warning("Failed to cast %s to %s: %s", col, dtype, exc)
        return df

    @staticmethod
    def strip_whitespace(df: pd.DataFrame, columns: list[str] | None = None) -> pd.DataFrame:
        cols = columns or df.select_dtypes(include=["object"]).columns.tolist()
        for col in cols:
            if col in df.columns and df[col].dtype == object:
                df[col] = df[col].str.strip()
        return df

    @staticmethod
    def filter_rows(df: pd.DataFrame, condition: str) -> pd.DataFrame:
        try:
            return df.query(condition).reset_index(drop=True)
        except Exception as exc:
            logger.error("Filter condition failed: %s", exc)
            return df

    @staticmethod
    def profile(df: pd.DataFrame) -> dict[str, Any]:
        profile_data: dict[str, Any] = {
            "row_count": len(df),
            "column_count": len(df.columns),
            "columns": {},
        }
        for col in df.columns:
            col_info: dict[str, Any] = {
                "dtype": str(df[col].dtype),
                "null_count": int(df[col].isnull().sum()),
                "null_ratio": round(df[col].isnull().mean(), 4),
                "unique_count": int(df[col].astype(str).nunique(dropna=False)),
            }
            if pd.api.types.is_numeric_dtype(df[col]) and not df[col].isnull().all():
                col_info["mean"] = float(df[col].mean())
                col_info["std"] = float(df[col].std())
                col_info["min"] = float(df[col].min())
                col_info["max"] = float(df[col].max())
            profile_data["columns"][col] = col_info
        return profile_data

    @staticmethod
    def write_file(df: pd.DataFrame, file_path: str | Path, file_type: str | None = None, **kwargs: Any) -> Path:
        path = Path(file_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        ext = file_type or path.suffix.lower().lstrip(".")

        # Default to utf-8-sig for CSV/TXT so Excel displays Chinese correctly on Windows
        if ext in {"csv", "txt"} and "encoding" not in kwargs:
            kwargs["encoding"] = "utf-8-sig"
        elif ext == "json" and "encoding" not in kwargs:
            kwargs["encoding"] = "utf-8"

        writers = {
            "csv": lambda: df.to_csv(str(path), index=False, **kwargs),
            "parquet": lambda: df.to_parquet(str(path), index=False, **kwargs),
            "excel": lambda: df.to_excel(str(path), index=False, **kwargs),
            "xlsx": lambda: df.to_excel(str(path), index=False, **kwargs),
            "xls": lambda: df.to_excel(str(path), index=False, **kwargs),
            "json": lambda: df.to_json(str(path), orient="records", force_ascii=False, **kwargs),
            "txt": lambda: _write_text_file(
                path,
                TextSerializer.to_records_text(
                    df,
                    dataset_id=kwargs.pop("dataset_id", None),
                    task_id=kwargs.pop("task_id", None),
                    quality_report=kwargs.pop("quality_report", None),
                    column_metadata=kwargs.pop("column_metadata", None),
                ),
            ),
            "md": lambda: _write_text_file(
                path,
                TextSerializer.to_markdown(
                    df,
                    dataset_id=kwargs.pop("dataset_id", None),
                    task_id=kwargs.pop("task_id", None),
                    quality_report=kwargs.pop("quality_report", None),
                    column_metadata=kwargs.pop("column_metadata", None),
                    max_rows=kwargs.pop("max_kb_rows", None),
                ),
            ),
        }

        writer = writers.get(ext)
        if writer is None:
            raise ValueError(f"Unsupported output type: {ext}")

        writer()
        logger.info("Written %s rows to %s", len(df), path)
        return path

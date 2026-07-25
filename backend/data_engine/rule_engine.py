"""YAML-driven Python rule engine for deterministic data cleaning."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import pandas as pd
import yaml

from backend.common.logger import get_logger

logger = get_logger("rule_engine")
PROJECT_ROOT = Path(__file__).resolve().parents[2]
COMMON_DATE_INPUT_FORMATS = (
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%m/%d/%Y",
    "%Y年%m月%d日",
    "%Y.%m.%d",
    "%Y%m%d",
)


def parse_datetime_series(
    values: pd.Series,
    input_formats: list[str] | tuple[str, ...] | None = None,
) -> pd.Series:
    series = values.astype("string").str.strip()
    series = series.mask(series.isin(["", "nan", "NaN", "None", "NaT", "<NA>"]), pd.NA)
    parsed = pd.Series(pd.NaT, index=values.index, dtype="datetime64[ns]")

    formats: list[str] = []
    for fmt in [*(input_formats or []), *COMMON_DATE_INPUT_FORMATS]:
        if fmt not in formats:
            formats.append(fmt)

    for fmt in formats:
        remaining = series.notna() & parsed.isna()
        if not bool(remaining.any()):
            break
        parsed.loc[remaining] = pd.to_datetime(series[remaining], format=fmt, errors="coerce")

    return parsed


@dataclass
class RuleResult:
    name: str
    action: str
    status: str
    affected_rows: int = 0
    details: dict[str, Any] = field(default_factory=dict)
    error: str | None = None


@dataclass
class RuleExecutionResult:
    dataframe: pd.DataFrame
    results: list[RuleResult]

    @property
    def has_errors(self) -> bool:
        return any(result.status == "error" for result in self.results)


class RuleEngine:
    """Apply deterministic cleaning and validation rules to a pandas DataFrame."""

    def __init__(self, rules_dir: str | Path = "config/rules") -> None:
        candidate = Path(rules_dir)
        self.rules_dir = candidate if candidate.is_absolute() else (PROJECT_ROOT / candidate).resolve()
        self._actions: dict[str, Callable[[pd.DataFrame, dict[str, Any]], tuple[pd.DataFrame, int, dict[str, Any]]]] = {
            "trim_whitespace": self._trim_whitespace,
            "remove_duplicates": self._remove_duplicates,
            "fill_null": self._fill_null,
            "standardize_date": self._standardize_date,
            "validate_regex": self._validate_regex,
            "normalize_phone": self._normalize_phone,
            "mask_pii": self._mask_pii,
            "cast_type": self._cast_type,
            "drop_rows": self._drop_rows,
        }

    def load_rules(self, workflow: str | None = None) -> list[dict[str, Any]]:
        if not self.rules_dir.exists():
            logger.warning("Rules directory does not exist: %s", self.rules_dir)
            return []

        rules: list[dict[str, Any]] = []
        for path in sorted(self.rules_dir.glob("*.yaml")):
            with path.open("r", encoding="utf-8") as file:
                payload = yaml.safe_load(file) or {}

            file_rules = payload.get("rules", [])
            for rule in file_rules:
                rule.setdefault("source_file", str(path))

            if workflow:
                file_rules = [
                    rule for rule in file_rules if not rule.get("workflows") or workflow in rule.get("workflows", [])
                ]
            rules.extend(file_rules)

        return sorted(rules, key=lambda item: item.get("priority", 100))

    def execute(
        self,
        dataframe: pd.DataFrame,
        rules: list[dict[str, Any]] | None = None,
        workflow: str | None = None,
        copy: bool = True,
    ) -> RuleExecutionResult:
        df = dataframe.copy(deep=True) if copy else dataframe
        loaded_rules = rules if rules is not None else self.load_rules(workflow=workflow)
        results: list[RuleResult] = []

        for rule in loaded_rules:
            name = rule.get("name", "unnamed_rule")
            enabled = rule.get("enabled", True)
            action = rule.get("action")
            params = rule.get("params", {})

            if not enabled:
                results.append(RuleResult(name=name, action=str(action), status="skipped"))
                continue

            handler = self._actions.get(str(action))
            if handler is None:
                results.append(
                    RuleResult(name=name, action=str(action), status="error", error=f"Unsupported action: {action}")
                )
                continue

            try:
                df, affected_rows, details = handler(df, params)
                results.append(
                    RuleResult(
                        name=name,
                        action=str(action),
                        status="success",
                        affected_rows=affected_rows,
                        details=details,
                    )
                )
            except Exception as exc:
                logger.exception("Rule %s failed", name)
                results.append(RuleResult(name=name, action=str(action), status="error", error=str(exc)))

        return RuleExecutionResult(dataframe=df, results=results)

    def register_action(
        self,
        name: str,
        handler: Callable[[pd.DataFrame, dict[str, Any]], tuple[pd.DataFrame, int, dict[str, Any]]],
    ) -> None:
        self._actions[name] = handler

    @staticmethod
    def _columns(df: pd.DataFrame, params: dict[str, Any]) -> list[str]:
        columns = params.get("columns")
        if columns is None:
            return df.columns.tolist()
        if isinstance(columns, str):
            return [columns]
        return [col for col in columns if col in df.columns]

    def _trim_whitespace(self, df: pd.DataFrame, params: dict[str, Any]) -> tuple[pd.DataFrame, int, dict[str, Any]]:
        affected = 0
        for col in self._columns(df, params):
            if not pd.api.types.is_string_dtype(df[col]) and df[col].dtype != object:
                continue
            before = df[col].astype("string")
            df[col] = before.str.strip()
            affected += int((before != df[col].astype("string")).fillna(False).sum())
        return df, affected, {"columns": self._columns(df, params)}

    def _remove_duplicates(self, df: pd.DataFrame, params: dict[str, Any]) -> tuple[pd.DataFrame, int, dict[str, Any]]:
        subset = params.get("subset")
        keep = params.get("keep", "first")
        method = params.get("method", "exact")
        missing_columns: list[str] = []

        if isinstance(subset, str):
            subset = [subset]
        if isinstance(subset, list):
            missing_columns = [col for col in subset if col not in df.columns]
            subset = [col for col in subset if col in df.columns]
            if not subset:
                return df, 0, {
                    "subset": [],
                    "keep": keep,
                    "method": method,
                    "missing_columns": missing_columns,
                    "skipped": True,
                }

        if method == "exact" or not subset:
            before = len(df)
            df = df.drop_duplicates(subset=subset, keep=keep).reset_index(drop=True)
            return df, before - len(df), {
                "subset": subset,
                "keep": keep,
                "method": "exact",
                "missing_columns": missing_columns,
            }

        threshold = float(params.get("threshold", 0.9))
        from difflib import SequenceMatcher

        composite = df[subset].fillna("").astype(str).agg(" | ".join, axis=1).tolist()
        n = len(composite)

        buckets: dict[str, list[int]] = {}
        for i, key in enumerate(composite):
            bucket_key = key[:3].lower()
            buckets.setdefault(bucket_key, []).append(i)

        keep_mask = [True] * n
        for bucket_indices in buckets.values():
            for i in range(len(bucket_indices)):
                if not keep_mask[bucket_indices[i]]:
                    continue
                for j in range(i + 1, len(bucket_indices)):
                    if not keep_mask[bucket_indices[j]]:
                        continue
                    similarity = SequenceMatcher(
                        None,
                        composite[bucket_indices[i]].lower(),
                        composite[bucket_indices[j]].lower(),
                    ).ratio()
                    if similarity >= threshold:
                        keep_mask[bucket_indices[j]] = False

        before = len(df)
        df = df[keep_mask].reset_index(drop=True)
        removed = before - len(df)
        return df, removed, {
            "subset": subset,
            "keep": keep,
            "method": "fuzzy",
            "threshold": threshold,
            "missing_columns": missing_columns,
        }

    def _fill_null(self, df: pd.DataFrame, params: dict[str, Any]) -> tuple[pd.DataFrame, int, dict[str, Any]]:
        columns = self._columns(df, params)
        value = params.get("value", "")
        affected = 0
        for col in columns:
            missing = int(df[col].isna().sum())
            df[col] = df[col].fillna(value)
            affected += missing
        return df, affected, {"columns": columns, "value": value}

    def _standardize_date(self, df: pd.DataFrame, params: dict[str, Any]) -> tuple[pd.DataFrame, int, dict[str, Any]]:
        columns = self._columns(df, params)
        output_format = params.get("format", "%Y-%m-%d")
        input_formats = params.get("input_formats", [])
        if isinstance(input_formats, str):
            input_formats = [input_formats]
        affected = 0
        for col in columns:
            before = df[col].astype("string")
            parsed = parse_datetime_series(df[col], input_formats=input_formats)
            formatted = parsed.dt.strftime(output_format).where(parsed.notna(), pd.NA)
            df[col] = formatted
            affected += int((before != df[col].astype("string")).fillna(False).sum())
        return df, affected, {"columns": columns, "format": output_format, "input_formats": input_formats}

    def _validate_regex(self, df: pd.DataFrame, params: dict[str, Any]) -> tuple[pd.DataFrame, int, dict[str, Any]]:
        column = params["column"]
        pattern = params["pattern"]
        invalid_column = params.get("invalid_column", f"{column}_invalid")
        if column not in df.columns:
            return df, 0, {"column": column, "invalid_column": invalid_column, "skipped": True}
        regex = re.compile(pattern)
        valid = df[column].fillna("").astype(str).map(lambda value: bool(regex.fullmatch(value)))
        df[invalid_column] = ~valid
        return df, int((~valid).sum()), {"column": column, "invalid_column": invalid_column}

    def _normalize_phone(self, df: pd.DataFrame, params: dict[str, Any]) -> tuple[pd.DataFrame, int, dict[str, Any]]:
        column = params["column"]
        country_code = str(params.get("country_code", "+86"))
        if column not in df.columns:
            return df, 0, {"column": column, "country_code": country_code, "skipped": True}
        before = df[column].copy()

        def normalize(value: Any) -> str | None:
            if pd.isna(value):
                return None
            digits = re.sub(r"\D+", "", str(value))
            if len(digits) == 11 and digits.startswith("1"):
                return f"{country_code}{digits}"
            if len(digits) == 13 and digits.startswith("86"):
                return f"+{digits}"
            return digits or None

        df[column] = df[column].map(normalize)
        affected = int((before.astype(str) != df[column].astype(str)).fillna(False).sum())
        return df, affected, {"column": column, "country_code": country_code}

    def _mask_pii(self, df: pd.DataFrame, params: dict[str, Any]) -> tuple[pd.DataFrame, int, dict[str, Any]]:
        columns = self._columns(df, params)
        method = params.get("method", "hash")
        affected = 0

        def mask(value: Any) -> Any:
            if pd.isna(value):
                return value
            text = str(value)
            if method == "last4":
                return "*" * max(len(text) - 4, 0) + text[-4:]
            return hashlib.sha256(text.encode("utf-8")).hexdigest()

        for col in columns:
            before = df[col].copy()
            df[col] = df[col].map(mask)
            affected += int((before.astype(str) != df[col].astype(str)).fillna(False).sum())
        return df, affected, {"columns": columns, "method": method}

    def _cast_type(self, df: pd.DataFrame, params: dict[str, Any]) -> tuple[pd.DataFrame, int, dict[str, Any]]:
        column = params["column"]
        dtype = params["dtype"]
        before = df[column].copy()
        if str(dtype).startswith("datetime"):
            df[column] = pd.to_datetime(df[column], errors="coerce")
        else:
            df[column] = df[column].astype(dtype)
        affected = int((before.astype(str) != df[column].astype(str)).fillna(False).sum())
        return df, affected, {"column": column, "dtype": dtype}

    def _drop_rows(self, df: pd.DataFrame, params: dict[str, Any]) -> tuple[pd.DataFrame, int, dict[str, Any]]:
        condition = params["condition"]
        before = len(df)
        drop_index = df.query(condition).index
        df = df.drop(index=drop_index).reset_index(drop=True)
        return df, before - len(df), {"condition": condition}

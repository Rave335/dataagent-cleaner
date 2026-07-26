"""将清洗后的 DataFrame 序列化为适合 RAG 嵌入的语义文本格式。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd


class TextSerializer:
    """生成含元数据和列描述的 Markdown / 结构化文本。"""

    @staticmethod
    def to_markdown(
        df: pd.DataFrame,
        *,
        dataset_id: str | None = None,
        task_id: str | None = None,
        quality_report: dict[str, Any] | None = None,
        column_metadata: dict[str, dict[str, Any]] | None = None,
        max_rows: int | None = None,
    ) -> str:
        sections: list[str] = []
        df_subset = df.head(max_rows) if max_rows else df

        sections.append("---")
        sections.append(f'dataset_id: "{dataset_id or "unknown"}"')
        sections.append(f'task_id: "{task_id or "unknown"}"')
        sections.append(f"rows: {len(df)}")
        sections.append(f"columns: {len(df.columns)}")
        if quality_report:
            for key in (
                "overall_score", "completeness_score", "consistency_score",
                "accuracy_score", "stability_score", "compliance_score",
            ):
                value = quality_report.get(key)
                if value is not None:
                    sections.append(f"{key}: {value}")
        sections.append("---")
        sections.append("")

        sections.append("## 列描述")
        sections.append("")
        for col in df.columns:
            meta = (column_metadata or {}).get(col, {})
            semantic = meta.get("semantic_type", "text")
            dtype = meta.get("dtype", str(df[col].dtype))
            null_ratio = meta.get("null_ratio")
            extra = f", 缺失率: {null_ratio:.1%}" if null_ratio is not None else ""
            sections.append(f"- **{col}** (类型: {semantic}, 存储: {dtype}{extra})")
        sections.append("")

        sections.append("## 数据记录")
        sections.append("")
        try:
            sections.append(df_subset.to_markdown(index=False))
        except ImportError:
            sections.append(df_subset.to_csv(index=False))
        sections.append("")

        if max_rows and len(df) > max_rows:
            sections.append(
                f"> 注意：仅展示前 {max_rows} 行，共 {len(df)} 行。"
                f"完整数据集路径见元数据。"
            )
        return "\n".join(sections)

    @staticmethod
    def to_records_text(
        df: pd.DataFrame,
        *,
        dataset_id: str | None = None,
        task_id: str | None = None,
        quality_report: dict[str, Any] | None = None,
        column_metadata: dict[str, dict[str, Any]] | None = None,
        max_rows: int | None = None,
    ) -> str:
        df_subset = df.head(max_rows) if max_rows else df
        records: list[str] = []

        records.append(f"# 数据集: {dataset_id or 'unknown'}")
        records.append(f"# 任务: {task_id or 'unknown'}")
        records.append(f"# 总行数: {len(df)}")
        if quality_report:
            records.append(f"# 质量评分: {quality_report.get('overall_score', 'N/A')}")
        records.append("")

        col_descs: list[str] = []
        for col in df.columns:
            meta = (column_metadata or {}).get(col, {})
            semantic = meta.get("semantic_type", "text")
            col_descs.append(f"{col}({semantic})")
        records.append(f"# 列: {', '.join(col_descs)}")
        records.append("")

        for idx, (_, row) in enumerate(df_subset.iterrows()):
            parts = [f"{col}: {row[col]}" for col in df.columns if pd.notna(row[col])]
            records.append(f"[行 {idx + 1}] {' | '.join(parts)}")

        if max_rows and len(df) > max_rows:
            records.append(f"# ... 共 {len(df)} 行，仅展示前 {max_rows} 行")

        return "\n".join(records)

    @staticmethod
    def write_file(path: Path, content: str, encoding: str = "utf-8") -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding=encoding)
        return path

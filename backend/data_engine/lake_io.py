"""Iceberg lakehouse read/write helpers."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from backend.common.logger import get_logger

logger = get_logger("lake_io")


class LakeIO:
    def __init__(self, warehouse_path: str = "./data/warehouse", catalog_name: str = "dataagent", **_: Any) -> None:
        self.warehouse_path = Path(warehouse_path)
        self.catalog_name = catalog_name
        self._catalog = None

    def _ensure_catalog(self) -> None:
        if self._catalog is not None:
            return
        try:
            from pyiceberg.catalog import load_catalog

            self.warehouse_path.mkdir(parents=True, exist_ok=True)
            self._catalog = load_catalog(
                self.catalog_name,
                **{
                    "type": "sql",
                    "uri": f"sqlite:///{self.warehouse_path / 'catalog.db'}",
                    "warehouse": str(self.warehouse_path),
                },
            )
            logger.info("Iceberg catalog initialized at %s", self.warehouse_path)
        except ImportError:
            logger.warning("pyiceberg not installed, LakeIO operations are disabled.")
        except Exception as exc:
            logger.error("Failed to initialize Iceberg catalog: %s", exc)

    def write(
        self,
        table_name: str,
        data: Any,
        namespace: str = "default",
        mode: str = "append",
        properties: dict[str, str] | None = None,
    ) -> str | None:
        self._ensure_catalog()
        if self._catalog is None:
            return None

        full_name = f"{namespace}.{table_name}"
        try:
            import pyarrow as pa

            if hasattr(data, "to_arrow"):
                arrow_table = data.to_arrow()
            elif isinstance(data, pa.Table):
                arrow_table = data
            else:
                arrow_table = pa.Table.from_pandas(data)

            if not self._catalog.namespace_exists(namespace):
                self._catalog.create_namespace(namespace)

            if not self._catalog.table_exists(full_name):
                self._catalog.create_table(full_name, schema=arrow_table.schema, properties=properties or {})

            table = self._catalog.load_table(full_name)
            if mode == "overwrite":
                table.overwrite(arrow_table)
            else:
                table.append(arrow_table)

            snapshot = table.current_snapshot()
            snapshot_id = str(snapshot.snapshot_id) if snapshot else None
            logger.info("Written to %s with snapshot %s", full_name, snapshot_id)
            return snapshot_id
        except Exception as exc:
            logger.error("Failed to write to %s: %s", full_name, exc)
            raise

    def read(
        self,
        table_name: str,
        namespace: str = "default",
        snapshot_id: str | None = None,
        as_of_timestamp: int | None = None,
        row_filter: Any = None,
        selected_columns: list[str] | None = None,
    ) -> Any:
        self._ensure_catalog()
        if self._catalog is None:
            return None

        full_name = f"{namespace}.{table_name}"
        table = self._catalog.load_table(full_name)
        scan = table.scan(row_filter=row_filter, selected_fields=selected_columns)

        if snapshot_id:
            scan = scan.use_snapshot(int(snapshot_id))
        elif as_of_timestamp:
            scan = scan.as_of_time(as_of_timestamp)

        result = scan.to_arrow()
        logger.info("Read %s rows from %s", len(result), full_name)
        return result

    def list_snapshots(self, table_name: str, namespace: str = "default") -> list[dict[str, Any]]:
        self._ensure_catalog()
        if self._catalog is None:
            return []

        full_name = f"{namespace}.{table_name}"
        table = self._catalog.load_table(full_name)
        return [
            {
                "snapshot_id": str(snapshot.snapshot_id),
                "timestamp_ms": snapshot.timestamp_ms,
                "summary": snapshot.summary,
            }
            for snapshot in table.snapshots()
        ]

    def rollback(self, table_name: str, namespace: str = "default", snapshot_id: str | None = None) -> bool:
        self._ensure_catalog()
        if self._catalog is None:
            return False

        full_name = f"{namespace}.{table_name}"
        try:
            table = self._catalog.load_table(full_name)
            if snapshot_id is None:
                snapshots = table.snapshots()
                if len(snapshots) < 2:
                    logger.warning("No previous snapshot available for rollback.")
                    return False
                snapshot_id = str(snapshots[-2].snapshot_id)

            table.rollback_to(int(snapshot_id))
            logger.info("Rolled back %s to snapshot %s", full_name, snapshot_id)
            return True
        except Exception as exc:
            logger.error("Rollback failed for %s: %s", full_name, exc)
            return False

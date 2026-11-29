"""内存数据仓库：给每个业务模块准备一份可筛选、可流转的示例数据。

真实项目里这里会换成数据库访问层；当前实现只依赖标准库，保证克隆下来就能起。
"""
from __future__ import annotations

from typing import Any

from app.seed import SEED_ROWS

# 人工采样、正式样本、站点回执和复核任务属于跨模块工作流，
# 不计入 18 个登记类业务模块，单独放在辅助表里，避免污染模块清单与概览统计。
AUX_TABLES = (
    "manual_commission",
    "sample_result",
    "station_receipt",
    "recheck_task",
    "sampling_event",
)


class Store:
    def __init__(self) -> None:
        self._tables: dict[str, list[dict[str, Any]]] = {
            name: [dict(row) for row in rows] for name, rows in SEED_ROWS.items()
        }
        self._aux: dict[str, list[dict[str, Any]]] = {name: [] for name in AUX_TABLES}

    def module_names(self) -> list[str]:
        return sorted(self._tables)

    def rows(self, module: str) -> list[dict[str, Any]]:
        return self._tables.setdefault(module, [])

    def aux_rows(self, table: str) -> list[dict[str, Any]]:
        """辅助工作流表：人工委托、样本结果、回执、复核任务与审计事件。"""
        return self._aux.setdefault(table, [])

    def aux_find(self, table: str, entry_id: int) -> dict[str, Any] | None:
        for row in self.aux_rows(table):
            if int(row.get("id", 0)) == entry_id:
                return row
        return None

    def find(self, module: str, entry_id: int) -> dict[str, Any] | None:
        for row in self.rows(module):
            if int(row.get("id", 0)) == entry_id:
                return row
        return None

    def overview(self) -> dict[str, object]:
        modules: list[dict[str, object]] = []
        for name in self.module_names():
            rows = self.rows(name)
            modules.append({
                "name": name,
                "created": len(rows),
                "pending": sum(1 for row in rows if row.get("pending")),
                "abnormal": sum(1 for row in rows if row.get("abnormal")),
            })
        cards = [
            {"label": "业务模块", "value": len(modules)},
            {"label": "今日新增", "value": sum(int(item["created"]) for item in modules)},
            {"label": "待处理", "value": sum(int(item["pending"]) for item in modules)},
            {"label": "异常量", "value": sum(int(item["abnormal"]) for item in modules)},
        ]
        return {"cards": cards, "modules": modules}


store = Store()

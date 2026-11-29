"""监测站点领域服务：登记之外，额外提供按河段判断空态的能力。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.manual_sampling import station_availability


class MonitorStnService(BaseModuleService):
    MODULE = "monitor_stn"
    ENTITY = "站点设备"
    OPERATION_TERM = "登记站点"
    LIST_FIELDS = ["站点名称", "设备型号", "安装日期", "运维周期", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["站点名称", "设备型号", "安装日期"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"登记站点": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = []

    def segment_state(self, segment: str) -> dict[str, Any]:
        """站点模块层面的空态：设备掉线不能当作没有站点。"""
        return station_availability(segment)

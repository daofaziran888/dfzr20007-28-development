"""人工采样工作流：站点空态、人工委托、样本收样、正式来源与复核交接。

这一层不是第 19 个登记模块，而是监测站点、水质检测和实验室之间的跨模块流程。
状态流转全部收敛在本文件里，路由层只负责转参数和返回结果。
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from app.store import store

# 委托状态：登记后等待检测员接单，接单后才记录真正的开始时间。
COMMISSION_OPEN = ("待接单", "已接单", "已送检")
COMMISSION_DONE = ("已完成", "已取消")
RESULT_PENDING = "待定"
RESULT_FORMAL = "正式"
RESULT_REFERENCE = "参考"


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _next_id(rows: list[dict[str, Any]]) -> int:
    return max((int(row.get("id", 0)) for row in rows), default=0) + 1


def _number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _qualified(values: dict[str, Any]) -> bool:
    """现场值是否构成一份可收样的合格结果：三个必测指标都必须是数字。"""
    return all(_number(values.get(field)) is not None for field in ("pH值", "溶解氧", "氨氮浓度"))


def _coverage(station: dict[str, Any]) -> list[str]:
    raw = str(station.get("覆盖河段") or station.get("站点名称") or "")
    return [part.strip() for part in re.split(r"[、,，;；/\s]+", raw) if part.strip()]


def _covers(station: dict[str, Any], segment: str) -> bool:
    return segment in _coverage(station)


def _event(kind: str, segment: str, period: str, detail: str, *, at: str | None = None,
           actor: str = "system", ref: int | None = None) -> dict[str, Any]:
    rows = store.aux_rows("sampling_event")
    event = {
        "id": _next_id(rows),
        "类型": kind,
        "河段": segment,
        "时段": period,
        "时刻": at or _now(),
        "说明": detail,
        "操作人": actor,
        "关联id": ref,
    }
    rows.append(event)
    return event


def _commission_in_period(segment: str, period: str) -> dict[str, Any] | None:
    matches = [
        row for row in store.aux_rows("manual_commission")
        if row.get("河段") == segment and row.get("时段") == period
    ]
    return max(matches, key=lambda row: int(row.get("id", 0))) if matches else None


def _results_in_period(segment: str, period: str) -> list[dict[str, Any]]:
    return [
        row for row in store.aux_rows("sample_result")
        if row.get("河段") == segment and row.get("时段") == period
    ]


def _formal_result(segment: str, period: str) -> dict[str, Any] | None:
    for row in _results_in_period(segment, period):
        if row.get("采用") == RESULT_FORMAL:
            return row
    return None


def _recheck_for_period(segment: str, period: str) -> dict[str, Any] | None:
    tasks = [
        row for row in store.aux_rows("recheck_task")
        if row.get("河段") == segment and row.get("时段") == period
    ]
    return max(tasks, key=lambda row: int(row.get("id", 0))) if tasks else None


def _spare_bottle(commission_id: int | None) -> dict[str, Any] | None:
    if commission_id is None:
        return None
    spares = [
        row for row in store.aux_rows("sample_result")
        if row.get("委托id") == commission_id and row.get("瓶类型") == "备用瓶"
    ]
    return max(spares, key=lambda row: int(row.get("id", 0))) if spares else None


def _short(result: dict[str, Any] | None) -> dict[str, Any] | None:
    """保留最初读数用的稳定快照，后续状态变化不影响这份记录。"""
    if result is None:
        return None
    return {
        "结果id": result.get("id"),
        "来源": result.get("来源"),
        "送达时间": result.get("送达时间"),
        "采样时间": result.get("采样时间"),
        "pH值": result.get("pH值"),
        "溶解氧": result.get("溶解氧"),
        "氨氮浓度": result.get("氨氮浓度"),
        "采用": result.get("采用"),
        "瓶号": result.get("瓶号"),
        "瓶类型": result.get("瓶类型"),
        "保管人": result.get("保管人"),
        "合格": result.get("合格"),
    }


# ============================================================
# 站点可用性与空态
# ============================================================


def station_availability(segment: str) -> dict[str, Any]:
    """判断当前河段是否还有可用设备。

    只看覆盖河段包含当前河段的站点；覆盖范围外的在线设备不能把当前河段
    从“无站点”状态里拉出来。掉线与无站点必须给出不同的空态原因。
    """
    stations = [
        row for row in store.rows("monitor_stn")
        if row.get("status") != "已撤回" and _covers(row, segment)
    ]
    usable = [row for row in stations if row.get("设备状态", "在线") == "在线"]
    outside_online = [
        row for row in store.rows("monitor_stn")
        if row.get("status") != "已撤回"
        and not _covers(row, segment)
        and row.get("设备状态", "在线") == "在线"
    ]

    if usable:
        state = "可用"
        reason = ""
        can_register = False
    elif stations:
        state = "设备掉线"
        reason = f"{segment}的监测设备全部掉线，当前没有可用设备"
        can_register = True
    else:
        state = "无站点"
        reason = f"{segment}没有覆盖该河段的监测站点"
        can_register = True

    return {
        "河段": segment,
        "状态": state,
        "空态": state != "可用",
        "可以登记人工采样": can_register,
        "空态原因": reason,
        "覆盖站点": [
            {
                "id": row.get("id"),
                "站点名称": row.get("站点名称"),
                "设备型号": row.get("设备型号"),
                "设备状态": row.get("设备状态", "在线"),
                "最近上报": row.get("最近上报", ""),
                "恢复时间": row.get("恢复时间", ""),
            }
            for row in stations
        ],
        "覆盖范围外在线设备": [
            {"id": row.get("id"), "站点名称": row.get("站点名称")}
            for row in outside_online
        ],
        "覆盖范围外设备计入": False,
    }


# ============================================================
# 人工委托
# ============================================================


def register_commission(
    segment: str,
    site_person: str,
    period: str,
    *,
    registered_at: str | None = None,
    note: str = "",
) -> tuple[dict[str, Any] | None, str]:
    if not segment.strip() or not site_person.strip():
        return None, "河段和现场人不能为空"
    availability = station_availability(segment)
    if not availability["空态"]:
        return None, f"{segment}仍有可用监测设备，无需登记人工采样"

    existing = _commission_in_period(segment, period)
    if existing and existing.get("状态") in COMMISSION_OPEN:
        return None, f"{segment}{period}已有进行中的人工委托（{existing.get('委托编号')}）"

    rows = store.aux_rows("manual_commission")
    commission_id = _next_id(rows)
    commission = {
        "id": commission_id,
        "状态": "待接单",
        "pending": True,
        "abnormal": False,
        "委托编号": f"MANU-{commission_id:04d}",
        "河段": segment,
        "时段": period,
        "登记时间": registered_at or _now(),
        "开始时间": "",
        "现场人": site_person.strip(),
        "空态原因": availability["状态"],
        "空态说明": availability["空态原因"],
        "站点名称": next(
            (item["站点名称"] for item in availability["覆盖站点"]), ""),
        "站点恢复时点": "",
        "送检时间": "",
        "备注说明": note,
    }
    rows.append(commission)
    _event("登记人工委托", segment, period,
           f"{site_person}领取人工采样委托，空态原因：{availability['状态']}",
           at=commission["登记时间"], actor=site_person, ref=commission_id)
    return commission, f"人工采样委托{commission['委托编号']}已登记"


def accept_commission(
    commission_id: int,
    *,
    accepted_at: str | None = None,
    site_person: str | None = None,
) -> tuple[dict[str, Any] | None, str]:
    commission = store.aux_find("manual_commission", commission_id)
    if commission is None:
        return None, f"人工委托{commission_id}不存在"
    if commission.get("状态") != "待接单":
        return None, f"人工委托当前状态为{commission.get('状态')}，不能重复接单"

    started = accepted_at or _now()
    commission["状态"] = "已接单"
    commission["开始时间"] = started
    if site_person:
        commission["现场人"] = site_person
    _event("人工队接单", commission["河段"], commission["时段"],
           f"{commission['现场人']}已接单，开始采样", at=started,
           actor=str(commission["现场人"]), ref=commission_id)
    return commission, f"人工委托{commission.get('委托编号')}已接单"


def deliver_manual_result(
    commission_id: int,
    values: dict[str, Any],
    *,
    delivered_at: str | None = None,
    sample_time: str | None = None,
    bottle_no: str = "",
    bottle_type: str = "首瓶",
    custodian: str | None = None,
    note: str = "",
) -> tuple[dict[str, Any] | None, str]:
    commission = store.aux_find("manual_commission", commission_id)
    if commission is None:
        return None, f"人工委托{commission_id}不存在"
    if commission.get("状态") not in ("已接单", "已送检"):
        return None, f"人工委托当前状态为{commission.get('状态')}，不能送检"

    if not _qualified(values):
        return None, "现场值不完整，pH值、溶解氧、氨氮浓度都必须有数值"

    rows = store.aux_rows("sample_result")
    result_id = _next_id(rows)
    delivered = delivered_at or _now()
    result = {
        "id": result_id,
        "状态": "已收样",
        "pending": True,
        "abnormal": False,
        "结果编号": f"RSLT-{result_id:04d}",
        "来源": "人工",
        "河段": commission["河段"],
        "时段": commission["时段"],
        "委托id": commission_id,
        "站点id": None,
        "采样时间": sample_time or commission.get("开始时间") or delivered,
        "送达时间": delivered,
        "pH值": str(values.get("pH值", "")),
        "溶解氧": str(values.get("溶解氧", "")),
        "氨氮浓度": str(values.get("氨氮浓度", "")),
        "合格": True,
        "采用": RESULT_PENDING,
        "瓶号": bottle_no or f"B-{result_id:04d}",
        "瓶类型": bottle_type,
        "保管人": custodian or commission.get("现场人", ""),
        "受理说明": f"{commission.get('空态原因')}，由人工采样替代",
        "备注说明": note,
    }
    rows.append(result)

    commission["状态"] = "已送检"
    commission["送检时间"] = delivered
    _event("人工送检", commission["河段"], commission["时段"],
           f"{bottle_type}{result['瓶号']}送抵实验室", at=delivered,
           actor=str(result["保管人"]), ref=result_id)
    return result, f"{bottle_type}{result['瓶号']}已收样"


def consume_commission(
    commission_id: int,
    *,
    received_at: str | None = None,
) -> tuple[dict[str, Any] | None, str, dict[str, Any]]:
    """水质检测消费人工委托：把现场值写进检测记录，并提示是否需要确认来源。"""
    commission = store.aux_find("manual_commission", commission_id)
    if commission is None:
        return None, f"人工委托{commission_id}不存在", {}
    results = [
        row for row in store.aux_rows("sample_result")
        if row.get("委托id") == commission_id and row.get("来源") == "人工"
    ]
    if not results:
        return None, "人工委托还没有送检结果，实验室无法接收现场值", {}

    first = next((row for row in results if row.get("瓶类型") == "首瓶"), results[0])
    rows = store.rows("water_quality")
    # 同一份委托只消费一次，避免实验室重复点“接收现场值”灌出多条检测记录。
    entry = next(
        (row for row in rows
         if row.get("_source_manual_commission_id") == commission_id),
        None,
    )
    if entry is None:
        entry_id = _next_id(rows)
        period_date = str(commission.get("时段", ""))[:10] or _now()[:10]
        entry = {
            "id": entry_id,
            "status": "已确认",
            "pending": False,
            "abnormal": False,
            "采样日期": period_date,
            "pH值": first.get("pH值", ""),
            "溶解氧": first.get("溶解氧", ""),
            "氨氮浓度": first.get("氨氮浓度", ""),
            "所属水域": commission["河段"],
            "登记编号": f"WATE-{entry_id:04d}",
            "负责人": commission.get("现场人", ""),
            "生效版本": "v1",
            "备注说明": (
                f"消费人工委托{commission.get('委托编号')}，现场人{commission.get('现场人')}；"
                f"采样时站点状态：{commission.get('空态原因')}"
            ),
            "_source_manual_commission_id": commission_id,
            "_source_sample_result_id": first.get("id"),
            "_station_state_at_sampling": commission.get("空态原因", ""),
            "_station_recovered_at": commission.get("站点恢复时点", ""),
        }
        rows.append(entry)
        _event("实验室接收现场值", commission["河段"], commission["时段"],
               f"人工委托{commission.get('委托编号')}的现场值写入检测记录{entry['登记编号']}",
               at=received_at or _now(), actor="实验室", ref=entry_id)

    formal = _formal_result(commission["河段"], commission["时段"])
    qualified = [row for row in _results_in_period(commission["河段"], commission["时段"])
                 if row.get("合格")]
    needs_confirmation = formal is None and len(qualified) > 1
    context = {
        "河段": commission["河段"],
        "时段": commission["时段"],
        "待确认来源": needs_confirmation,
        "合格结果数": len(qualified),
        "正式来源": _short(formal),
        "可以确认来源": len(qualified) > 1 and formal is None,
        "候选来源": [
            {"结果id": row.get("id"), "来源": row.get("来源"), "采用": row.get("采用")}
            for row in qualified
        ],
    }
    return entry, "人工采样现场值已写入水质检测记录", context


# ============================================================
# 站点上报、正式来源与参考留存
# ============================================================


def submit_station_result(
    station_id: int,
    segment: str,
    period: str,
    values: dict[str, Any],
    *,
    delivered_at: str | None = None,
    sample_time: str | None = None,
) -> tuple[dict[str, Any] | None, str, dict[str, Any] | None]:
    station = store.find("monitor_stn", station_id)
    if station is None:
        return None, f"监测站点{station_id}不存在", None

    receipts = store.aux_rows("station_receipt")
    receipt_id = _next_id(receipts)
    receipt = {
        "id": receipt_id,
        "回执编号": f"RCPT-{receipt_id:04d}",
        "站点id": station_id,
        "站点名称": station.get("站点名称", ""),
        "河段": segment,
        "时段": period,
        "回执状态": "待回执",
        "原因分类": "设备在线",
        "原因说明": "",
        "设备状态": station.get("设备状态", "在线"),
        "覆盖范围": _covers(station, segment),
        "创建时间": delivered_at or _now(),
        "退回时间": "",
        "退回原因": "",
    }

    if not _covers(station, segment):
        has_covered_station = any(
            row.get("status") != "已撤回" and _covers(row, segment)
            for row in store.rows("monitor_stn")
        )
        if has_covered_station:
            receipt["原因分类"] = "覆盖范围外"
            receipt["原因说明"] = "设备不在该河段覆盖范围内，不能代表本河段上报"
            message = "该设备不在当前河段覆盖范围内，不能作为本河段站点上报"
        else:
            receipt["原因分类"] = "无站点"
            receipt["原因说明"] = "该河段没有登记监测站点，当前为无站点状态"
            message = "该河段没有监测站点，不能生成站点上报"
        receipt["回执状态"] = "已退回"
        receipts.append(receipt)
        return None, message, receipt

    if station.get("设备状态", "在线") != "在线":
        receipt["回执状态"] = "已退回"
        receipt["原因分类"] = "设备掉线"
        receipt["原因说明"] = "设备掉线，未取得有效站点读数"
        receipts.append(receipt)
        return None, "设备掉线，不能生成站点上报；当前河段仍按无可用设备处理", receipt

    if not _qualified(values):
        receipt["回执状态"] = "已退回"
        receipt["原因分类"] = "数据不完整"
        receipt["原因说明"] = "站点读数缺少必测指标"
        receipts.append(receipt)
        return None, "站点读数缺少必测指标", receipt

    receipts.append(receipt)
    rows = store.aux_rows("sample_result")
    result_id = _next_id(rows)
    result = {
        "id": result_id,
        "状态": "已收样",
        "pending": True,
        "abnormal": False,
        "结果编号": f"RSLT-{result_id:04d}",
        "来源": "站点",
        "河段": segment,
        "时段": period,
        "委托id": None,
        "站点id": station_id,
        "采样时间": sample_time or delivered_at or _now(),
        "送达时间": delivered_at or _now(),
        "pH值": str(values.get("pH值", "")),
        "溶解氧": str(values.get("溶解氧", "")),
        "氨氮浓度": str(values.get("氨氮浓度", "")),
        "合格": True,
        "采用": RESULT_PENDING,
        "瓶号": "",
        "瓶类型": "设备读数",
        "保管人": "站点设备",
        "受理说明": "站点恢复在线后的自动上报",
        "回执id": receipt_id,
        "备注说明": "",
    }
    rows.append(result)

    station["最近上报"] = result["送达时间"]
    receipt["结果id"] = result_id
    _event("站点上报", segment, period,
           f"{station.get('站点名称')}上报读数", at=result["送达时间"],
           actor=str(station.get("负责人", "站点")), ref=result_id)
    return result, f"站点{station.get('站点名称')}读数已收样", receipt


def adopt_result(
    result_id: int,
    *,
    adopted_at: str | None = None,
    note: str = "",
) -> tuple[dict[str, Any] | None, str, list[dict[str, Any]]]:
    """同一河段同一时段只能有一份正式结果，其余合格结果独立留作参考。"""
    result = store.aux_find("sample_result", result_id)
    if result is None:
        return None, f"样本结果{result_id}不存在", []
    if not result.get("合格"):
        return None, "不合格结果不能作为本时段正式来源", []

    segment, period = result["河段"], result["时段"]
    formal = _formal_result(segment, period)
    if formal is not None and formal.get("id") != result_id:
        return None, (
            f"{segment}{period}已采用{formal.get('来源')}结果"
            f"{formal.get('结果编号')}为正式来源，不能再改采另一份"
        ), []

    group = _results_in_period(segment, period)
    result["采用"] = RESULT_FORMAL
    result["状态"] = "已确认"
    result["pending"] = False
    result["采用时间"] = adopted_at or _now()
    result["采用备注"] = note
    references: list[dict[str, Any]] = []
    for other in group:
        if other.get("id") == result_id:
            continue
        if other.get("合格") and other.get("采用") != RESULT_FORMAL:
            other["采用"] = RESULT_REFERENCE
            other["留存方式"] = "独立参考"
            other["状态"] = "已留存"
            other["pending"] = False
            references.append(other)

    if result.get("来源") == "人工" and result.get("委托id"):
        commission = store.aux_find("manual_commission", int(result["委托id"]))
        if commission:
            commission["状态"] = "已完成"
            commission["pending"] = False
            commission["完成时间"] = adopted_at or _now()

    _event("确认正式来源", segment, period,
           f"采用{result.get('来源')}结果{result.get('结果编号')}作为本时段正式来源",
           at=adopted_at or _now(), actor="实验室", ref=result_id)
    return result, f"已采用{result.get('来源')}结果{result.get('结果编号')}作为正式来源", references


# ============================================================
# 复核出船与备用瓶
# ============================================================


def create_recheck(
    result_id: int,
    *,
    created_at: str | None = None,
    assignee: str | None = None,
    note: str = "",
) -> tuple[dict[str, Any] | None, str]:
    result = store.aux_find("sample_result", result_id)
    if result is None:
        return None, f"样本结果{result_id}不存在"
    if result.get("采用") != RESULT_FORMAL:
        return None, "只能按本时段正式来源发起复核，请先确认正式来源"

    segment, period = result["河段"], result["时段"]
    existing = _recheck_for_period(segment, period)
    if existing is not None:
        return None, f"{segment}{period}已有复核任务{existing.get('复核编号')}"

    commission = None
    if result.get("委托id"):
        commission = store.aux_find("manual_commission", int(result["委托id"]))
    if commission is None:
        commission = _commission_in_period(segment, period)

    follows_manual = commission is not None
    spare = _spare_bottle(int(commission["id"])) if commission else None
    custodian = (
        spare.get("保管人") if spare else (commission.get("现场人", "") if commission else "")
    )

    rows = store.aux_rows("recheck_task")
    task_id = _next_id(rows)
    task = {
        "id": task_id,
        "复核编号": f"RECH-{task_id:04d}",
        "河段": segment,
        "时段": period,
        "正式结果id": result_id,
        "正式来源": result.get("来源"),
        "委托id": commission.get("id") if commission else None,
        "沿人工委托出船": follows_manual,
        "出船说明": (
            f"沿人工委托{commission.get('委托编号')}的断面复核，需再出船一次"
            if follows_manual else "无人工委托，按独立复核出船"
        ),
        "备用瓶瓶号": spare.get("瓶号", "") if spare else "",
        "备用瓶保管人": custodian,
        "备用瓶去向": (
            f"{custodian}保管，等待复核出船" if custodian and spare else
            "未登记备用瓶，出船时按人工断面重新留样" if custodian else "无备用瓶"
        ),
        "接手人": assignee or "",
        "状态": "已派工" if assignee else "待执行",
        "pending": True,
        "abnormal": False,
        "创建时间": created_at or _now(),
        "备注说明": note,
    }
    rows.append(task)

    if assignee and spare is not None:
        # 派工即移交备用瓶，保管人随任务一起落到接班人身上。
        spare["保管人"] = assignee
        spare["去向"] = f"随复核任务{task['复核编号']}移交{assignee}"
        task["备用瓶保管人"] = assignee
        task["备用瓶去向"] = spare["去向"]

    _event("发起复核", segment, period,
           f"按{result.get('来源')}正式结果发起复核，"
           f"{'沿人工委托出船' if follows_manual else '独立出船'}",
           at=task["创建时间"], actor="实验室", ref=task_id)
    return task, f"复核任务{task['复核编号']}已创建"


def assign_recheck(
    task_id: int,
    assignee: str,
    *,
    assigned_at: str | None = None,
) -> tuple[dict[str, Any] | None, str]:
    task = store.aux_find("recheck_task", task_id)
    if task is None:
        return None, f"复核任务{task_id}不存在"
    if not assignee.strip():
        return None, "接手人不能为空"

    task["接手人"] = assignee.strip()
    task["状态"] = "已派工"
    task["派工时间"] = assigned_at or _now()

    commission = (
        store.aux_find("manual_commission", int(task["委托id"]))
        if task.get("委托id") else None
    )
    spare = _spare_bottle(int(commission["id"])) if commission else None
    if spare is not None:
        spare["保管人"] = assignee.strip()
        spare["去向"] = f"随复核任务{task.get('复核编号')}移交{assignee.strip()}"
        task["备用瓶保管人"] = assignee.strip()
        task["备用瓶去向"] = spare["去向"]

    _event("派工续测", task["河段"], task["时段"],
           f"复核任务{task.get('复核编号')}由{assignee.strip()}接手",
           at=task["派工时间"], actor="实验室", ref=task_id)
    return task, f"复核任务{task.get('复核编号')}已派给{assignee.strip()}"


# ============================================================
# 站点状态切换
# ============================================================


def set_station_status(
    station_id: int,
    status: str,
    *,
    at: str | None = None,
    reason: str = "",
) -> tuple[dict[str, Any] | None, str, list[dict[str, Any]]]:
    station = store.find("monitor_stn", station_id)
    if station is None:
        return None, f"监测站点{station_id}不存在", []
    if status not in ("在线", "掉线"):
        return None, "设备状态只能是在线或掉线", []

    moment = at or _now()
    segments = _coverage(station)
    affected: list[dict[str, Any]] = []
    station["设备状态"] = status
    if status == "掉线":
        station["掉线时间"] = moment
        detail = reason or "设备掉线，河段进入无可用设备空态"
        for segment in segments:
            _event("设备掉线", segment, "", detail, at=moment,
                   actor=str(station.get("负责人", "站点")), ref=station_id)
    else:
        station["恢复时间"] = moment
        station.pop("掉线时间", None)
        detail = reason or "设备恢复在线"
        for segment in segments:
            _event("站点恢复", segment, "", detail, at=moment,
                   actor=str(station.get("负责人", "站点")), ref=station_id)
            # 人工队已经接单的委托不回滚，只把恢复时点补进原记录。
            for commission in store.aux_rows("manual_commission"):
                if commission.get("河段") == segment and commission.get("状态") in COMMISSION_OPEN:
                    commission["站点恢复时点"] = moment
                    affected.append(commission)
    return station, f"{station.get('站点名称')}设备已{status}", affected


# ============================================================
# 回执退回与交接
# ============================================================


def return_station_receipt(
    receipt_id: int,
    *,
    reason: str,
    returned_at: str | None = None,
    successor: str | None = None,
) -> tuple[dict[str, Any] | None, str, dict[str, Any]]:
    receipt = store.aux_find("station_receipt", receipt_id)
    if receipt is None:
        return None, f"站点回执{receipt_id}不存在", {}
    if receipt.get("回执状态") == "已退回":
        return None, "该回执已经退回，无需重复操作", {}

    segment, period = receipt["河段"], receipt["时段"]
    receipt["回执状态"] = "已退回"
    receipt["退回时间"] = returned_at or _now()
    receipt["退回原因"] = reason

    official = _formal_result(segment, period)
    commission = (
        store.aux_find("manual_commission", int(official["委托id"]))
        if official and official.get("委托id") else _commission_in_period(segment, period)
    )
    recheck = _recheck_for_period(segment, period)

    if successor and recheck is not None:
        assign_recheck(int(recheck["id"]), successor, assigned_at=returned_at)
    successor_name = (recheck or {}).get("接手人", "") or (
        commission.get("现场人", "") if commission else ""
    )

    spare = _spare_bottle(int(commission["id"])) if commission else None
    if spare is not None:
        spare_custodian = spare.get("保管人", "")
        spare_destination = spare.get("去向") or f"{spare_custodian}保管"
    elif commission is not None:
        spare_custodian = commission.get("现场人", "")
        spare_destination = f"{spare_custodian}保管（备用瓶未送检）"
    else:
        spare_custodian = ""
        spare_destination = "无备用瓶"
    if recheck and recheck.get("备用瓶保管人"):
        spare_destination = recheck.get("备用瓶去向") or spare_destination

    results = _results_in_period(segment, period)
    succession = {
        "河段": segment,
        "时段": period,
        "回执": receipt,
        "正式来源": _short(official),
        "原人工委托": {
            "id": commission.get("id") if commission else None,
            "委托编号": commission.get("委托编号") if commission else "",
            "状态": commission.get("状态") if commission else "",
            "登记时间": commission.get("登记时间") if commission else "",
            "开始时间": commission.get("开始时间") if commission else "",
            "现场人": commission.get("现场人") if commission else "",
            "站点恢复时点": commission.get("站点恢复时点") if commission else "",
        },
        "复核任务": {
            "id": recheck.get("id") if recheck else None,
            "复核编号": recheck.get("复核编号") if recheck else "",
            "状态": recheck.get("状态") if recheck else "",
            "沿人工委托出船": recheck.get("沿人工委托出船") if recheck else False,
            "接手人": recheck.get("接手人") if recheck else "",
        },
        "备用瓶": {
            "瓶号": spare.get("瓶号") if spare else "",
            "保管人": spare_custodian,
            "去向": spare_destination,
        },
        "续测工作接手人": successor_name,
        "后续实测责任": (
            f"由{successor_name}沿复核任务{recheck.get('复核编号')}继续实测"
            if recheck and successor_name else "尚未派工，沿原人工委托记录继续安排实测"
        ),
        "最初读数": [_short(row) for row in results],
        "读数数量": len(results),
    }
    _event("站点校验退回", segment, period,
           f"站点回执{receipt.get('回执编号')}退回：{reason}",
           at=receipt["退回时间"], actor="实验室", ref=receipt_id)
    return receipt, f"站点回执{receipt.get('回执编号')}已退回", succession


# ============================================================
# 事后追溯
# ============================================================


def trace(segment: str, period: str) -> dict[str, Any]:
    """事后查询：人工委托开始时间、现场人、站点恢复时点都从原始记录里取。"""
    commission = _commission_in_period(segment, period)
    stations = [
        row for row in store.rows("monitor_stn")
        if _covers(row, segment) and row.get("status") != "已撤回"
    ]
    recovery_events = [
        row for row in store.aux_rows("sampling_event")
        if row.get("河段") == segment and row.get("类型") == "站点恢复"
        and (not period or row.get("时段") in ("", period))
    ]
    recovery_time = (
        commission.get("站点恢复时点") if commission and commission.get("站点恢复时点")
        else (recovery_events[-1]["时刻"] if recovery_events else "")
    )
    recheck = _recheck_for_period(segment, period)
    return {
        "河段": segment,
        "时段": period,
        "人工委托": {
            "id": commission.get("id") if commission else None,
            "委托编号": commission.get("委托编号") if commission else "",
            "状态": commission.get("状态") if commission else "",
            "登记时间": commission.get("登记时间") if commission else "",
            "开始时间": commission.get("开始时间") if commission else "",
            "现场人": commission.get("现场人") if commission else "",
            "空态原因": commission.get("空态原因") if commission else "",
            "送检时间": commission.get("送检时间") if commission else "",
        },
        "站点恢复时点": recovery_time,
        "站点": [
            {
                "id": row.get("id"),
                "站点名称": row.get("站点名称"),
                "设备状态": row.get("设备状态", "在线"),
                "掉线时间": row.get("掉线时间", ""),
                "恢复时间": row.get("恢复时间", ""),
            }
            for row in stations
        ],
        "样本结果": [_short(row) for row in _results_in_period(segment, period)],
        "正式来源": _short(_formal_result(segment, period)),
        "复核任务": {
            "复核编号": recheck.get("复核编号") if recheck else "",
            "沿人工委托出船": recheck.get("沿人工委托出船") if recheck else False,
            "备用瓶保管人": recheck.get("备用瓶保管人") if recheck else "",
            "备用瓶去向": recheck.get("备用瓶去向") if recheck else "",
            "接手人": recheck.get("接手人") if recheck else "",
            "状态": recheck.get("状态") if recheck else "",
        },
        "事件": [
            row for row in store.aux_rows("sampling_event")
            if row.get("河段") == segment and (not period or row.get("时段") in ("", period))
        ],
    }


# ============================================================
# 列表
# ============================================================


def list_commissions(segment: str | None = None, period: str | None = None) -> list[dict[str, Any]]:
    rows = store.aux_rows("manual_commission")
    return [
        row for row in rows
        if (not segment or row.get("河段") == segment)
        and (not period or row.get("时段") == period)
    ]


def list_results(segment: str | None = None, period: str | None = None) -> list[dict[str, Any]]:
    rows = store.aux_rows("sample_result")
    return [
        row for row in rows
        if (not segment or row.get("河段") == segment)
        and (not period or row.get("时段") == period)
    ]


def list_rechecks(segment: str | None = None, period: str | None = None) -> list[dict[str, Any]]:
    rows = store.aux_rows("recheck_task")
    return [
        row for row in rows
        if (not segment or row.get("河段") == segment)
        and (not period or row.get("时段") == period)
    ]


def list_receipts(segment: str | None = None, period: str | None = None) -> list[dict[str, Any]]:
    rows = store.aux_rows("station_receipt")
    return [
        row for row in rows
        if (not segment or row.get("河段") == segment)
        and (not period or row.get("时段") == period)
    ]


manual_sampling = {
    "station_availability": station_availability,
    "register_commission": register_commission,
    "accept_commission": accept_commission,
    "deliver_manual_result": deliver_manual_result,
    "consume_commission": consume_commission,
    "submit_station_result": submit_station_result,
    "adopt_result": adopt_result,
    "create_recheck": create_recheck,
    "assign_recheck": assign_recheck,
    "set_station_status": set_station_status,
    "return_station_receipt": return_station_receipt,
    "trace": trace,
}

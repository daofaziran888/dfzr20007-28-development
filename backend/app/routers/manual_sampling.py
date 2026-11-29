"""人工采样工作流 API：站点空态、人工委托、收样、正式来源、复核与回执交接。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, HTTPException, Query

from app.services import manual_sampling as flow
from app.store import store

router = APIRouter(prefix="/api/biz/manual-sampling", tags=["人工采样"])


def _pick(payload: dict[str, Any], *keys: str) -> Any:
    """接口同时接受英文键和业务中文字段，方便前端与联调脚本各用各的。"""
    for key in keys:
        if key in payload and payload[key] not in (None, ""):
            return payload[key]
    return None


def _segment_period(payload: dict[str, Any]) -> tuple[str, str]:
    segment = _pick(payload, "segment", "河段", "水域") or ""
    period = _pick(payload, "period", "时段") or ""
    return str(segment).strip(), str(period).strip()


def _fail(message: str, **extra: Any) -> dict[str, Any]:
    return {"ok": False, "message": message, **extra}


# ============================================================
# 空态
# ============================================================


@router.get("/station-availability")
def station_availability(segment: str = Query(alias="segment")) -> dict[str, Any]:
    """查询河段当前是否还有可用设备；掉线与无站点返回不同空态原因。"""
    return flow.station_availability(segment)


# ============================================================
# 人工委托
# ============================================================


@router.post("/commissions")
def register_commission(payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    """空态下登记人工采样委托。"""
    segment, period = _segment_period(payload)
    site_person = _pick(payload, "site_person", "现场人", "采样人") or ""
    commission, message = flow.register_commission(
        segment, str(site_person), period,
        registered_at=_pick(payload, "registered_at", "登记时间"),
        note=str(_pick(payload, "note", "备注说明") or ""),
    )
    if commission is None:
        return _fail(message)
    return {"ok": True, "message": message, "commission": commission}


@router.get("/commissions")
def list_commissions(
    segment: str | None = Query(default=None),
    period: str | None = Query(default=None),
) -> dict[str, Any]:
    items = flow.list_commissions(segment, period)
    return {"items": items, "total": len(items)}


@router.get("/commissions/{commission_id}")
def get_commission(commission_id: int) -> dict[str, Any]:
    commission = store.aux_find("manual_commission", commission_id)
    if commission is None:
        raise HTTPException(status_code=404, detail=f"人工委托{commission_id}不存在")
    return commission


@router.post("/commissions/{commission_id}/accept")
def accept_commission(
    commission_id: int,
    payload: dict[str, Any] = Body(default_factory=dict),
) -> dict[str, Any]:
    """检测员接单，记录人工委托真正的开始时间。"""
    commission, message = flow.accept_commission(
        commission_id,
        accepted_at=_pick(payload, "accepted_at", "开始时间", "接单时间"),
        site_person=_pick(payload, "site_person", "现场人"),
    )
    if commission is None:
        return _fail(message)
    return {"ok": True, "message": message, "commission": commission}


@router.post("/commissions/{commission_id}/deliver")
def deliver_manual_result(
    commission_id: int,
    payload: dict[str, Any] = Body(default_factory=dict),
) -> dict[str, Any]:
    """人工采样瓶送抵实验室，收下现场值。"""
    values = payload.get("values") if isinstance(payload.get("values"), dict) else payload
    result, message = flow.deliver_manual_result(
        commission_id,
        values,
        delivered_at=_pick(payload, "delivered_at", "送达时间"),
        sample_time=_pick(payload, "sample_time", "采样时间"),
        bottle_no=str(_pick(payload, "bottle_no", "瓶号") or ""),
        bottle_type=str(_pick(payload, "bottle_type", "瓶类型") or "首瓶"),
        custodian=_pick(payload, "custodian", "保管人"),
        note=str(_pick(payload, "note", "备注说明") or ""),
    )
    if result is None:
        return _fail(message)
    return {"ok": True, "message": message, "result": result}


@router.post("/commissions/{commission_id}/consume")
def consume_commission(
    commission_id: int,
    payload: dict[str, Any] = Body(default_factory=dict),
) -> dict[str, Any]:
    """水质检测消费人工委托：写入现场值，并提示是否需要确认本时段来源。"""
    entry, message, context = flow.consume_commission(
        commission_id,
        received_at=_pick(payload, "received_at", "接收时间"),
    )
    if entry is None:
        return _fail(message)
    return {"ok": True, "message": message, "entry": entry, "source_confirmation": context}


# ============================================================
# 站点上报与正式来源
# ============================================================


@router.post("/station-results")
def submit_station_result(payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    """站点恢复后上报读数；回执区分设备掉线、覆盖范围外和无站点读数。"""
    values = payload.get("values") if isinstance(payload.get("values"), dict) else payload
    station_id = _pick(payload, "station_id", "站点id")
    if station_id is None:
        return _fail("站点id不能为空")
    segment, period = _segment_period(payload)
    result, message, receipt = flow.submit_station_result(
        int(station_id), segment, period, values,
        delivered_at=_pick(payload, "delivered_at", "送达时间", "上报时间"),
        sample_time=_pick(payload, "sample_time", "采样时间"),
    )
    if result is None:
        return _fail(message, receipt=receipt)
    return {"ok": True, "message": message, "result": result, "receipt": receipt}


@router.post("/results/{result_id}/adopt")
def adopt_result(
    result_id: int,
    payload: dict[str, Any] = Body(default_factory=dict),
) -> dict[str, Any]:
    """确认本时段正式来源；另一份合格结果自动转为独立参考。"""
    result, message, references = flow.adopt_result(
        result_id,
        adopted_at=_pick(payload, "adopted_at", "确认时间"),
        note=str(_pick(payload, "note", "备注说明") or ""),
    )
    if result is None:
        return _fail(message)
    return {
        "ok": True,
        "message": message,
        "result": result,
        "references": references,
    }


@router.get("/results")
def list_results(
    segment: str | None = Query(default=None),
    period: str | None = Query(default=None),
) -> dict[str, Any]:
    items = flow.list_results(segment, period)
    return {"items": items, "total": len(items)}


# ============================================================
# 复核出船
# ============================================================


@router.post("/results/{result_id}/recheck")
def create_recheck(
    result_id: int,
    payload: dict[str, Any] = Body(default_factory=dict),
) -> dict[str, Any]:
    """按本时段正式来源发起复核，沿原人工委托出船并核对备用瓶保管人。"""
    task, message = flow.create_recheck(
        result_id,
        created_at=_pick(payload, "created_at", "创建时间"),
        assignee=_pick(payload, "assignee", "接手人"),
        note=str(_pick(payload, "note", "备注说明") or ""),
    )
    if task is None:
        return _fail(message)
    return {"ok": True, "message": message, "recheck": task}


@router.get("/rechecks")
def list_rechecks(
    segment: str | None = Query(default=None),
    period: str | None = Query(default=None),
) -> dict[str, Any]:
    items = flow.list_rechecks(segment, period)
    return {"items": items, "total": len(items)}


@router.post("/rechecks/{task_id}/assign")
def assign_recheck(
    task_id: int,
    payload: dict[str, Any] = Body(default_factory=dict),
) -> dict[str, Any]:
    """把续测工作交给接班人，备用瓶一并移交。"""
    assignee = _pick(payload, "assignee", "接手人", "接班人") or ""
    task, message = flow.assign_recheck(
        task_id, str(assignee),
        assigned_at=_pick(payload, "assigned_at", "派工时间"),
    )
    if task is None:
        return _fail(message)
    return {"ok": True, "message": message, "recheck": task}


# ============================================================
# 站点状态与回执
# ============================================================


@router.post("/stations/{station_id}/status")
def set_station_status(
    station_id: int,
    payload: dict[str, Any] = Body(default_factory=dict),
) -> dict[str, Any]:
    """模拟设备掉线或恢复；恢复时把时点补进已接单的人工委托。"""
    status = str(_pick(payload, "status", "设备状态") or "")
    station, message, affected = flow.set_station_status(
        station_id, status,
        at=_pick(payload, "at", "时刻"),
        reason=str(_pick(payload, "reason", "原因") or ""),
    )
    if station is None:
        return _fail(message)
    return {
        "ok": True,
        "message": message,
        "station": station,
        "affected_commissions": affected,
    }


@router.get("/receipts")
def list_receipts(
    segment: str | None = Query(default=None),
    period: str | None = Query(default=None),
) -> dict[str, Any]:
    items = flow.list_receipts(segment, period)
    return {"items": items, "total": len(items)}


@router.post("/receipts/{receipt_id}/return")
def return_station_receipt(
    receipt_id: int,
    payload: dict[str, Any] = Body(default_factory=dict),
) -> dict[str, Any]:
    """退回站点校验回执：保留原人工委托与最初读数，并给出续测责任。"""
    reason = str(_pick(payload, "reason", "退回原因") or "站点校验未通过")
    receipt, message, succession = flow.return_station_receipt(
        receipt_id, reason=reason,
        returned_at=_pick(payload, "returned_at", "退回时间"),
        successor=_pick(payload, "successor", "接班人", "接手人"),
    )
    if receipt is None:
        return _fail(message)
    return {
        "ok": True,
        "message": message,
        "receipt": receipt,
        "succession": succession,
    }


# ============================================================
# 事后追溯
# ============================================================


@router.get("/trace")
def trace(
    segment: str = Query(alias="segment"),
    period: str = Query(default=""),
) -> dict[str, Any]:
    """事后查询人工委托开始时间、现场人、站点恢复时点和全部原始读数。"""
    return flow.trace(segment, period)

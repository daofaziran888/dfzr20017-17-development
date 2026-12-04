"""巡演签派清册专用接口。

在通用资源路由（/api/{module}）之外，提供行程文件导入预览/入库、
场次分组与搭建决定、逐场送签、同场二选一办结、时间更正，
以及合作协议领用清册场次的入口。路由在通用资源路由之前注册，
避免 /api/tour_dispatch/{id} 这类路径被 int 路径参数抢先匹配。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.services import service_for
from app.services.cooperation import CooperationService
from app.services.tour_dispatch import TourDispatchService

router = APIRouter(prefix="/api", tags=["巡演签派清册"])

TOUR_KEY = "tour_dispatch"


def tour_service() -> TourDispatchService:
    service = service_for(TOUR_KEY)
    assert isinstance(service, TourDispatchService)
    return service


class ImportRequest(BaseModel):
    file_name: str | None = Field(default=None, description="行程文件名，用于保留出处")
    filename: str | None = None
    file: str | None = None
    content: str | None = Field(default=None, description="CSV/JSON 行程文件文本")
    text: str | None = None
    csv: str | None = None
    data: str | None = None
    file_content: str | None = None
    content_text: str | None = None
    itinerary: str | None = None
    csv_text: str | None = None
    rows: list[dict[str, Any]] | None = Field(default=None, description="结构化行程行")
    lines: list[dict[str, Any]] | None = None
    records: list[dict[str, Any]] | None = None
    items: list[dict[str, Any]] | None = None
    contract_start: str | None = None
    contract_end: str | None = None


def _import_kwargs(payload: ImportRequest) -> dict[str, Any]:
    return {
        "file_name": payload.file_name or payload.filename or payload.file,
        "content": (payload.content or payload.text or payload.csv or payload.data
                    or payload.file_content or payload.content_text or payload.itinerary
                    or payload.csv_text),
        "rows": payload.rows or payload.lines or payload.records or payload.items,
        "contract_start": payload.contract_start,
        "contract_end": payload.contract_end,
    }


class ResolveRequest(BaseModel):
    resolution: str | None = Field(default=None, description="original=原地办结；rescheduled=改期办结")
    choice: str | None = None
    mode: str | None = None
    remark: str | None = None
    receiver: str | None = None


class CorrectTimeRequest(BaseModel):
    time: str | None = None
    new_time: str | None = None
    举办时间: str | None = None


class RequisitionRequest(BaseModel):
    tour_dispatch_id: int | str | None = None
    ref: str | None = None
    清册场次ID: int | str | None = None
    巡演签派清册: int | str | None = None
    签派清册场次: int | str | None = None


@router.post("/tour_dispatch/import/preview")
@router.post("/tour_dispatch/preview")
@router.post("/tour_dispatch/import-preview")
@router.post("/tour_roster/import/preview")
@router.post("/tour_roster/preview")
def preview_tour_import(payload: ImportRequest) -> dict[str, Any]:
    """导入预览：文件行号、举办时间、重复场次、非法时间行号与原申请匹配。"""
    return tour_service().preview_import(**_import_kwargs(payload))


@router.post("/tour_dispatch/import")
@router.post("/tour_dispatch/import/commit")
@router.post("/tour_roster/import")
@router.post("/tour_roster/import/commit")
def commit_tour_import(payload: ImportRequest) -> dict[str, Any]:
    """确认导入：解析入库并识别原申请；非法行保留原行号，合法行可送签。"""
    return tour_service().commit_import(**_import_kwargs(payload))


@router.get("/tour_dispatch/session-groups")
@router.get("/tour_dispatch/sessions")
@router.get("/tour_dispatch/groups")
@router.get("/tour_dispatch/conflicts")
@router.get("/tour_roster/session-groups")
@router.get("/tour_roster/sessions")
def tour_session_groups() -> dict[str, Any]:
    """按巡演场次分组，返回二选一结论与统筹是否继续原场地搭建的决定。"""
    groups = tour_service().list_session_groups()
    return {"ok": True, "total": len(groups), "groups": groups, "items": groups}


@router.get("/tour_dispatch/valid-sessions")
@router.get("/tour_dispatch/legal-sessions")
@router.get("/tour_dispatch/requisition-options")
@router.get("/tour_dispatch/available-sessions")
@router.get("/tour_dispatch/available")
@router.get("/tour_roster/valid-sessions")
def tour_valid_sessions() -> dict[str, Any]:
    """合作交流签订协议时可领用的合法场次清单。"""
    items = tour_service().list_valid_sessions()
    return {"ok": True, "total": len(items), "items": items}


@router.post("/tour_dispatch/{entry_id}/dispatch")
@router.post("/tour_roster/{entry_id}/dispatch")
def dispatch_tour_row(entry_id: int, payload: ResolveRequest | None = None) -> dict[str, Any]:
    """送签：把一条合法场次交给合作方签派（可带接收方）。"""
    receiver = payload.receiver if payload else None
    entry, message = tour_service().dispatch_entry(entry_id, receiver=receiver)
    return {"ok": entry is not None, "message": message, "entry": entry}


@router.post("/tour_dispatch/{entry_id}/accept")
@router.post("/tour_dispatch/{entry_id}/resolve")
@router.post("/tour_dispatch/{entry_id}/confirm")
@router.post("/tour_roster/{entry_id}/accept")
def accept_tour_row(entry_id: int, payload: ResolveRequest | None = None) -> dict[str, Any]:
    """合作方确认承接并办理二选一办结：原地办结或改期办结，同场另一行转未签。"""
    resolution = (payload.resolution or payload.choice or payload.mode or "") if payload else ""
    remark = payload.remark if payload else None
    entry, message = tour_service().resolve_entry(entry_id, resolution, remark=remark)
    return {"ok": entry is not None, "message": message, "entry": entry,
            "session_groups": tour_service().list_session_groups() if entry is not None else []}


@router.post("/tour_dispatch/{entry_id}/correct-time")
@router.post("/tour_roster/{entry_id}/correct-time")
def correct_tour_time(entry_id: int, payload: CorrectTimeRequest) -> dict[str, Any]:
    """更正非法举办时间；原文件行号与出处保留。"""
    new_time = payload.time or payload.new_time or payload.举办时间 or ""
    entry, message = tour_service().correct_time(entry_id, new_time)
    return {"ok": entry is not None, "message": message, "entry": entry}


@router.post("/cooperation/{coop_id}/requisition")
def requisition_cooperation_session(coop_id: int, payload: RequisitionRequest) -> dict[str, Any]:
    """合作交流为合作协议领用巡演签派清册的一条合法场次。"""
    ref = (payload.tour_dispatch_id or payload.ref or payload.清册场次ID
           or payload.巡演签派清册 or payload.签派清册场次 or "")
    coop, message = CooperationService().attach_requisition(coop_id, str(ref))
    return {"ok": coop is not None, "message": message, "entry": coop}

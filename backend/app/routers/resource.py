"""统一资源接口：查询、导出、登记和动作按模块 key 分派到领域服务。

跨模块增强端点：
  GET /api/cross/chain/{module}/{entry_id}  — 全链路追溯
  GET /api/cross/summary/{module}           — 模块数据汇总
  GET /api/borehole/{bh_id}/chain           — 钻孔完整数据链路
  GET /api/report/{report_id}/completeness  — 报告完备度
  GET /api/equipment/readiness              — 设备就绪状态
  GET /api/quality/audit                    — 质量审计

断链检索与补正回执：
  GET  /api/cross/broken-links              — 断链检索（按断开的实际层级筛选）
  POST /api/cross/broken-links/repair       — 办理补正回执（同一孔同一层只受理一次）
  GET  /api/cross/repairs                   — 回执列表（回查受理）
  GET  /api/cross/repairs/{id}              — 回执详情（原断链与补正证据）
  POST /api/cross/repairs/{id}/materials    — 提交补正材料
  POST /api/cross/repairs/{id}/transfer     — 沿原转交继续 / 转回归属组
  POST /api/cross/repairs/{id}/sign         — 归属签署（唯一一次）
  POST /api/cross/repairs/{id}/confirm      — 资料员确认实际修复
  GET  /api/cross/project/{id}/boreholes    — 项目实际钻孔清单（结题校验共用）
"""
from __future__ import annotations

import csv
import io
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from app.schemas import (
    ActionPayload,
    ActionResult,
    EntryPayload,
    PageResult,
    RepairConfirmPayload,
    RepairMaterialPayload,
    RepairOpenPayload,
    RepairSignPayload,
    RepairTransferPayload,
)
from app.services import service_for
from app.services.borehole_record import BoreholeRecordService
from app.services.survey_report import SurveyReportService
from app.services.equipment_calib import EquipmentCalibService
from app.services.quality_check import QualityCheckService
from app.services.chain_repair import ChainRepairService

router = APIRouter(prefix="/api", tags=["业务资源"])


def require_service(module: str):
    service = service_for(module)
    if service is None:
        raise HTTPException(status_code=404, detail=f"未知业务模块：{module}")
    return service


# ---- 断链检索与补正回执 ----
# 注意：/api/cross/... 具体路径必须声明在 /api/{module}/{entry_id} 之前，
# 否则 "cross" 会被当作模块名抢走匹配。

@router.get("/cross/broken-links")
def broken_links(
    level: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=200),
) -> dict[str, Any]:
    """断链检索：按断开的实际层级集中定位断链。"""
    return ChainRepairService().search_broken_links(level=level, page=page, size=size)


@router.post("/cross/broken-links/repair")
def open_repair(payload: RepairOpenPayload) -> dict[str, Any]:
    """办理补正回执：同一孔同一层只受理一次，重复提交回查原回执。"""
    receipt, message = ChainRepairService().open_repair(
        payload.module,
        payload.entry_id,
        payload.level,
        受理岗位=payload.受理岗位,
        办理人=payload.办理人,
        说明=payload.说明,
        补正引用值=payload.补正引用值,
    )
    return {
        "ok": receipt is not None,
        "message": message,
        "receipt": receipt,
        "restored": bool(receipt and receipt.get("status") == "已恢复"),
    }


@router.get("/cross/repairs")
def list_repairs(
    status: str | None = Query(default=None),
    对象编号: str | None = Query(default=None),
) -> dict[str, Any]:
    """回执列表：按状态或对象编号回查受理。"""
    items = ChainRepairService().list_receipts(status=status, 对象编号=对象编号)
    return {"items": items, "total": len(items)}


@router.get("/cross/repairs/{receipt_id}")
def repair_detail(receipt_id: int) -> dict[str, Any]:
    """回执详情：原断链、谁提供实际补正的材料证据、转交与签署记录。"""
    detail = ChainRepairService().receipt_detail(receipt_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"补正回执 {receipt_id} 不存在")
    return detail


@router.post("/cross/repairs/{receipt_id}/materials")
def add_repair_material(receipt_id: int, payload: RepairMaterialPayload) -> dict[str, Any]:
    """提交补正材料，核真后挂到回执。"""
    receipt, message = ChainRepairService().add_material(
        receipt_id,
        材料名称=payload.材料名称,
        材料类型=payload.材料类型,
        项目编号=payload.项目编号,
        提供人=payload.提供人,
    )
    return {"ok": receipt is not None, "message": message, "receipt": receipt}


@router.post("/cross/repairs/{receipt_id}/transfer")
def transfer_repair(receipt_id: int, payload: RepairTransferPayload) -> dict[str, Any]:
    """沿原转交继续；转回归属组时回执进入复核中并列出待核责任及材料。"""
    result, message = ChainRepairService().transfer(
        receipt_id, 目标岗位=payload.目标岗位, 说明=payload.说明
    )
    return {"ok": result is not None, "message": message, **(result or {})}


@router.post("/cross/repairs/{receipt_id}/sign")
def sign_repair(receipt_id: int, payload: RepairSignPayload) -> dict[str, Any]:
    """归属签署：唯一一次；存在两份材料时须说明其余材料仅证明材料流转。"""
    receipt, message = ChainRepairService().sign(
        receipt_id,
        签署人=payload.签署人,
        归属项目编号=payload.归属项目编号,
        处理理由=payload.处理理由,
    )
    return {
        "ok": receipt is not None,
        "message": message,
        "receipt": receipt,
        "restored": bool(receipt and receipt.get("status") == "已恢复"),
    }


@router.post("/cross/repairs/{receipt_id}/confirm")
def confirm_repair(receipt_id: int, payload: RepairConfirmPayload) -> dict[str, Any]:
    """资料员从原钻孔链路确认实际修复（非归属类断链）。"""
    receipt, message = ChainRepairService().confirm(receipt_id, 确认人=payload.确认人)
    return {
        "ok": receipt is not None,
        "message": message,
        "receipt": receipt,
        "restored": bool(receipt and receipt.get("status") == "已恢复"),
    }


@router.get("/cross/project/{project_id}/boreholes")
def project_boreholes(project_id: int) -> dict[str, Any]:
    """项目实际钻孔清单：归属未签认的钻孔不计入结题材料。"""
    return ChainRepairService().project_boreholes(project_id)


# ---- 跨模块增强端点 ----
# 同样须声明在 /api/{module}/{entry_id} 之前，否则固定段会被动态段抢走。

@router.get("/cross/chain/{module}/{entry_id}")
def cross_chain(module: str, entry_id: int) -> dict[str, Any]:
    """全链路追溯：从指定记录追溯到顶级的完整体链路。"""
    service = require_service(module)
    entry = service.get_entry(entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"{service.ENTITY} {entry_id} 不存在")
    return service.validate_full_chain(entry)


@router.get("/cross/summary/{module}")
def cross_summary(
    module: str,
    entry_id: int | None = Query(default=None),
) -> dict[str, Any]:
    """模块跨模块数据汇总。"""
    service = require_service(module)
    return service.cross_chain_summary(entry_id)


@router.get("/borehole/{borehole_id}/chain")
def borehole_chain(borehole_id: str) -> dict[str, Any]:
    """钻孔完整数据链路查询。"""
    service = BoreholeRecordService()
    return service.query_borehole_with_chain(borehole_id)


@router.get("/report/{report_id}/completeness")
def report_completeness(report_id: int) -> dict[str, Any]:
    """报告完备度评估。"""
    service = SurveyReportService()
    return service.generate_report_summary(report_id)


@router.get("/equipment/readiness")
def equipment_readiness() -> dict[str, Any]:
    """设备就绪状态。"""
    service = EquipmentCalibService()
    return service.check_equipment_readiness()


@router.get("/quality/audit")
def quality_audit() -> dict[str, Any]:
    """全模块质量审计。"""
    service = QualityCheckService()
    return service.audit_all_modules()


# ---- 基础CRUD ----

@router.get("/{module}", response_model=PageResult[dict])
def list_entries(
    module: str,
    request: Request,
    keyword: str | None = Query(default=None),
    status: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=200),
) -> PageResult[dict]:
    service = require_service(module)
    filters = {
        key: value.strip()
        for key, value in request.query_params.items()
        if key in service.LIST_FIELDS and value.strip()
    }
    items, total = service.list_entries(
        filters=filters, keyword=keyword, status=status, page=page, size=size)
    return PageResult(items=items, total=total, page=page, size=size)


@router.get("/{module}/export")
def export_entries(
    module: str,
    request: Request,
    keyword: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> StreamingResponse:
    service = require_service(module)
    filters = {
        key: value.strip()
        for key, value in request.query_params.items()
        if key in service.LIST_FIELDS and value.strip()
    }
    items, _ = service.list_entries(
        filters=filters, keyword=keyword, status=status, page=1, size=1_000_000)
    output = io.StringIO()
    output.write("\ufeff")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["id", *service.LIST_FIELDS, "status"])
    for item in items:
        values = [item.get("id"), *(item.get(field, "") for field in service.LIST_FIELDS),
                  item.get("status", "")]
        writer.writerow([
            "'" + str(value) if str(value or "").startswith(("=", "+", "-", "@")) else value
            for value in values
        ])
    return StreamingResponse(
        iter([output.getvalue()]), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{module}.csv"'},
    )


@router.get("/{module}/{entry_id}", response_model=dict)
def get_entry(module: str, entry_id: int) -> dict[str, Any]:
    service = require_service(module)
    entry = service.get_entry(entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"{service.ENTITY} {entry_id} 不存在或已归档")
    return entry


@router.post("/{module}", response_model=ActionResult)
def create_entry(module: str, payload: EntryPayload) -> ActionResult:
    service = require_service(module)
    entry, missing = service.create_entry(payload.values)
    if missing:
        return ActionResult(ok=False, message=f"缺少必填字段：{'、'.join(missing)}")
    return ActionResult(ok=True, message=f"{service.ENTITY}已登记", entry=entry)


@router.post("/{module}/{entry_id}/actions", response_model=ActionResult)
def run_action(module: str, entry_id: int, payload: ActionPayload) -> ActionResult:
    service = require_service(module)
    entry, message = service.run_action(entry_id, payload.action.strip())
    return ActionResult(ok=entry is not None, message=message, entry=entry)
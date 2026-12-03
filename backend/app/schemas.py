"""通用接口契约；模块字段由领域服务持有，不再为每个模块复制一份模型类。"""
from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class PageResult(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int = 1
    size: int = 20


class ActionResult(BaseModel):
    ok: bool
    message: str
    entry: dict[str, Any] | None = None


class EntryPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    remark: str | None = None


class ActionPayload(BaseModel):
    action: str
    remark: str | None = None


# ---- 断链检索与补正回执 ----

class RepairOpenPayload(BaseModel):
    """办理补正回执：定位到同一孔同一层的原缺失。"""

    module: str
    entry_id: int
    level: str
    受理岗位: str | None = None
    办理人: str | None = None
    说明: str | None = None
    补正引用值: str | None = None


class RepairMaterialPayload(BaseModel):
    """提交补正材料（派工签认 / 收料单等）。"""

    材料名称: str
    材料类型: str | None = None
    项目编号: str
    提供人: str | None = None


class RepairTransferPayload(BaseModel):
    """沿原转交继续，或转回归属组复核。"""

    目标岗位: str
    说明: str | None = None


class RepairSignPayload(BaseModel):
    """归属签署：存在两份材料时须说明其余材料仅证明材料流转。"""

    签署人: str
    归属项目编号: str
    处理理由: str | None = None


class RepairConfirmPayload(BaseModel):
    """资料员从原钻孔链路确认实际修复。"""

    确认人: str | None = None

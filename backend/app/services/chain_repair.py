"""断链检索与补正回执领域服务。

集中定位跨模块断链：资料员按断开的实际层级筛选（缺项目 / 缺钻孔 / 缺地层 /
地下材料缺失 …），再在钻孔链路上办理补正回执（待补 → 复核中 → 已恢复）。

业务规则：
- 缺项目层级只统计项目引用本身断裂（未填写 / 无匹配 / 同名多候选）的孔；
  已有唯一项目但地下材料缺失的孔归入“地下材料缺失”，不混入缺项目列表。
- 同一孔同一层的原缺失只生成一份回执：翻页、重复提交均回查原回执，不产生两份改正结果。
- 只填入一个同名项目不能直接结掉原待办，归属类断链须经归属签署结案。
- 存在两份及以上材料时不按名称自动分配归属，须显式选择归属项目，
  并说明其余材料仅证明材料流转的理由。
- 归属签认前，断链孔不计入任一项目的结题材料；签认后只进入归属项目的实际钻孔清单。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import CROSS_REF_MAP, BaseModuleService, match_parent_rows
from app.store import store


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


# 断链层级标签：层级取父模块 key，另加钻孔地下材料缺失这一特殊层级。
LEVEL_LABELS: dict[str, str] = {
    "project_register": "缺项目",
    "borehole_record": "缺钻孔",
    "stratum_layer": "缺地层",
    "soil_sample": "缺土样",
    "in_situ_test": "缺原位测试",
    "survey_report": "缺报告",
    "profile_section": "缺剖面",
    "equipment_calib": "缺仪器",
    "borehole_material": "地下材料缺失",
}

MODULE_LABELS: dict[str, str] = {
    "project_register": "项目登记",
    "borehole_record": "钻孔记录",
    "stratum_layer": "地层划分",
    "soil_sample": "土样采集",
    "lab_test": "室内试验",
    "in_situ_test": "原位测试",
    "rock_sample": "岩样鉴定",
    "groundwater_obs": "水文观测",
    "drilling_log": "钻探日志",
    "survey_point": "测绘布点",
    "profile_section": "剖面图编绘",
    "bearing_capacity": "承载力分析",
    "seismic_survey": "物探测试",
    "parameter_stat": "参数统计",
    "survey_report": "勘察报告",
    "quality_check": "质量审查",
    "equipment_calib": "仪器标定",
    "data_archive": "数据归档",
    "chain_repair": "断链补正",
}

# 钻孔地下材料：缺任一即算地下材料缺失。
BOREHOLE_MATERIAL_CHILDREN: list[tuple[str, str, str]] = [
    ("stratum_layer", "所属钻孔", "地层划分"),
    ("soil_sample", "取样钻孔", "土样采集"),
    ("drilling_log", "钻孔编号", "钻探日志"),
]

# 归属类断链（缺项目）只能经归属签署结案，不能直接确认修复。
ATTRIBUTION_LEVEL = "project_register"
# 转交到该岗位时回执进入复核中。
ATTRIBUTION_GROUP = "归属组"


class ChainRepairService(BaseModuleService):
    MODULE = "chain_repair"
    ENTITY = "补正回执"
    OPERATION_TERM = "办理补正"
    ACTION_HOLD = None
    LIST_FIELDS = ["回执编号", "对象编号", "断链层级标签", "受理岗位", "归属项目编号", "归属签署人", "创建时间", "恢复时间"]
    REQUIRED_FIELDS = ["回执编号", "对象编号"]
    STATUS_ORDER = ["待补", "复核中", "已恢复"]
    ACTION_RULES: dict[str, str] = {}
    NEGATIVE_ACTIONS: list[str] = []

    # ------------------------------------------------------------------
    # 断链检索
    # ------------------------------------------------------------------

    def detect_broken_links(self) -> list[dict[str, Any]]:
        """实时检测全部断链，按断开的实际层级归类。"""
        items: list[dict[str, Any]] = []
        for module, ref in CROSS_REF_MAP.items():
            parent = ref.get("parent")
            parent_label = ref.get("parent_label")
            if not parent or not parent_label:
                continue
            for row in store.rows(module):
                value = str(row.get(parent_label, "") or "").strip()
                if not value:
                    items.append(self._broken_item(
                        module, row, parent, "parent_ref_empty",
                        f"{parent_label}未填写", [],
                    ))
                    continue
                matched = match_parent_rows(parent, ref, value)
                if not matched:
                    items.append(self._broken_item(
                        module, row, parent, "parent_ref_not_found",
                        f"{parent_label}={value} 在{MODULE_LABELS.get(parent, parent)}中无匹配", [],
                    ))
                elif len(matched) > 1:
                    items.append(self._broken_item(
                        module, row, parent, "parent_ref_ambiguous",
                        f"{parent_label}={value} 匹配到{len(matched)}条{MODULE_LABELS.get(parent, parent)}记录，归属未定",
                        matched,
                    ))
        items.extend(self._detect_borehole_material_gaps())
        return items

    def _detect_borehole_material_gaps(self) -> list[dict[str, Any]]:
        """地下材料缺失：仅统计项目归属已唯一确认的钻孔，不与缺项目混排。"""
        items: list[dict[str, Any]] = []
        for bh in store.rows("borehole_record"):
            value = str(bh.get("所属项目", "") or "").strip()
            if not value or len(self._project_matches(value)) != 1:
                continue
            bh_id = str(bh.get("钻孔编号", ""))
            missing = [
                label
                for mod, field, label in BOREHOLE_MATERIAL_CHILDREN
                if not any(
                    str(r.get(field, "")) == bh_id for r in store.rows(mod)
                )
            ]
            if not missing:
                continue
            items.append({
                "key": f"borehole_record:{bh['id']}:borehole_material",
                "module": "borehole_record",
                "module_label": MODULE_LABELS["borehole_record"],
                "entry_id": bh["id"],
                "对象编号": bh_id,
                "原引用值": bh.get("所属项目"),
                "level": "borehole_material",
                "level_label": LEVEL_LABELS["borehole_material"],
                "reason": "borehole_material_missing",
                "detail": f"钻孔 {bh_id} 项目归属正常，缺少地下材料：{'、'.join(missing)}",
                "candidates": [],
                "missing_materials": missing,
                "repair": self._repair_brief_for("borehole_record", bh["id"], "borehole_material"),
            })
        return items

    def _broken_item(
        self,
        module: str,
        row: dict[str, Any],
        level: str,
        reason: str,
        detail: str,
        matched: list[dict[str, Any]],
    ) -> dict[str, Any]:
        ref = CROSS_REF_MAP[module]
        return {
            "key": f"{module}:{row['id']}:{level}",
            "module": module,
            "module_label": MODULE_LABELS.get(module, module),
            "entry_id": row["id"],
            "对象编号": str(row.get(ref["child_key"], "")),
            "原引用值": str(row.get(ref["parent_label"], "") or ""),
            "level": level,
            "level_label": LEVEL_LABELS.get(level, level),
            "reason": reason,
            "detail": detail,
            "candidates": [self._candidate_brief(m) for m in matched],
            "repair": self._repair_brief_for(module, row["id"], level),
        }

    @staticmethod
    def _candidate_brief(row: dict[str, Any]) -> dict[str, Any]:
        brief: dict[str, Any] = {"id": row.get("id")}
        for field in ("项目编号", "项目名称", "钻孔编号", "层序编号", "样品编号", "报告编号"):
            if field in row:
                brief[field] = row[field]
        return brief

    def search_broken_links(
        self, *, level: str | None = None, page: int = 1, size: int = 20
    ) -> dict[str, Any]:
        """断链检索入口：按断开的实际层级筛选，分页返回。"""
        items = self.detect_broken_links()
        counts: dict[str, int] = {}
        for item in items:
            counts[item["level"]] = counts.get(item["level"], 0) + 1
        levels = [
            {"level": lv, "label": LEVEL_LABELS.get(lv, lv), "count": counts[lv]}
            for lv in sorted(counts)
        ]
        if level:
            items = [item for item in items if item["level"] == level]
        total = len(items)
        start = (page - 1) * size
        return {
            "items": items[start:start + size],
            "total": total,
            "page": page,
            "size": size,
            "levels": levels,
        }

    # ------------------------------------------------------------------
    # 补正回执办理
    # ------------------------------------------------------------------

    def open_repair(
        self,
        module: str,
        entry_id: int,
        level: str,
        *,
        受理岗位: str | None = None,
        办理人: str | None = None,
        说明: str | None = None,
        补正引用值: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        """办理补正回执。

        同一孔同一层的原缺失只受理一次：翻页或重复提交回查原回执，不产生两份改正结果。
        只填入补正引用值（如同名项目）不会结掉原待办，回执仍待补。
        """
        existing = self._find_receipt(module, entry_id, level)
        if existing is not None:
            return existing, "该断链已受理，回查原回执，不重复登记"

        broken = self._find_broken(module, entry_id, level)
        if broken is None:
            return None, "未检测到该断链，可能已修复"

        now = _now()
        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            receipt = {
                "id": max((int(r.get("id", 0)) for r in rows), default=0) + 1,
                "status": "待补",
                "pending": True,
                "abnormal": False,
                "回执编号": f"CR-{broken['对象编号']}-{level}",
                "所属模块": module,
                "记录ID": entry_id,
                "对象编号": broken["对象编号"],
                "断链层级": level,
                "断链层级标签": broken["level_label"],
                "原断链": broken["detail"],
                "原引用值": broken.get("原引用值", ""),
                "候选项目": list(broken.get("candidates", [])),
                "受理岗位": 受理岗位 or "项目登记岗",
                "办理人": 办理人 or "",
                "说明": 说明 or "",
                "材料清单": [],
                "转交记录": [],
                "归属项目编号": "",
                "归属签署人": "",
                "处理理由": "",
                "确认人": "",
                "签署时间": "",
                "创建时间": now,
                "恢复时间": "",
            }
            rows.append(receipt)

        message = "补正回执已受理，待补正材料与归属签认"
        if 补正引用值 and level != "borehole_material":
            self._apply_reference_fix(module, entry_id, 补正引用值)
            message = "已填入补正引用值，但归属签认未完成，原待办不结"
        return receipt, message

    def add_material(
        self,
        receipt_id: int,
        *,
        材料名称: str,
        材料类型: str | None = None,
        项目编号: str,
        提供人: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        """提交补正材料（派工签认 / 收料单等），核真后挂到回执，可回查本次受理。"""
        with store.edit(self.MODULE):
            receipt = store.find(self.MODULE, receipt_id)
            if receipt is None:
                return None, f"补正回执 {receipt_id} 不存在"
            if receipt.get("status") == "已恢复":
                return None, "回执已恢复，材料不再受理"
            verified = any(
                str(p.get("项目编号", "")) == str(项目编号)
                for p in store.rows("project_register")
            )
            material = {
                "材料名称": 材料名称,
                "材料类型": 材料类型 or "",
                "项目编号": 项目编号,
                "提供人": 提供人 or "",
                "核真结果": "核真通过" if verified else "核真失败",
                "提交时间": _now(),
            }
            receipt.setdefault("材料清单", []).append(material)
            saved = dict(receipt)
        return saved, f"材料已受理（{material['核真结果']}），可回查本次受理"

    def transfer(
        self, receipt_id: int, *, 目标岗位: str, 说明: str | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        """沿原转交继续：记录转交轨迹；转回归属组时回执进入复核中并列出待核责任及材料。"""
        with store.edit(self.MODULE):
            receipt = store.find(self.MODULE, receipt_id)
            if receipt is None:
                return None, f"补正回执 {receipt_id} 不存在"
            if receipt.get("status") == "已恢复":
                return None, "回执已恢复，不再转交"
            old_post = receipt.get("受理岗位", "")
            receipt.setdefault("转交记录", []).append({
                "从": old_post,
                "到": 目标岗位,
                "说明": 说明 or "",
                "时间": _now(),
            })
            receipt["受理岗位"] = 目标岗位
            if 目标岗位 == ATTRIBUTION_GROUP:
                receipt["status"] = "复核中"
            saved = dict(receipt)
        result: dict[str, Any] = {"receipt": saved}
        if saved.get("status") == "复核中":
            result["待核责任"] = self._pending_duties(saved)
        return result, f"回执已转交{目标岗位}"

    def sign(
        self,
        receipt_id: int,
        *,
        签署人: str,
        归属项目编号: str,
        处理理由: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        """签署归属：唯一一次签署使回执恢复，并把原记录引用落到归属项目编号。

        存在两份材料时不按名称自动分配：必须显式指定归属项目编号，
        且说明其余材料仅证明材料流转的理由。
        """
        with store.edit(self.MODULE):
            receipt = store.find(self.MODULE, receipt_id)
            if receipt is None:
                return None, f"补正回执 {receipt_id} 不存在"
            if receipt.get("status") == "已恢复":
                return None, "该回执已签署恢复，不能重复签署"
            materials = receipt.get("材料清单") or []
            if not materials:
                return None, "尚未提交补正材料，不能签署归属"
            verified_codes = {
                str(m.get("项目编号", ""))
                for m in materials
                if m.get("核真结果") == "核真通过"
            }
            if str(归属项目编号) not in verified_codes:
                return None, "归属项目须出自已核真的补正材料"
            candidate_codes = {
                str(c.get("项目编号", "")) for c in receipt.get("候选项目") or []
            }
            if candidate_codes and str(归属项目编号) not in candidate_codes:
                return None, "归属项目不属于原断链候选项目"
            distinct_codes = {str(m.get("项目编号", "")) for m in materials}
            if len(distinct_codes) >= 2 and not (处理理由 or "").strip():
                return None, "存在两份材料，须说明其余材料仅证明材料流转的理由"
            now = _now()
            receipt["status"] = "已恢复"
            receipt["pending"] = False
            receipt["归属项目编号"] = 归属项目编号
            receipt["归属签署人"] = 签署人
            receipt["处理理由"] = (处理理由 or "").strip()
            receipt["签署时间"] = now
            receipt["恢复时间"] = now
            module = receipt["所属模块"]
            entry_id = receipt["记录ID"]
        # 签署完成后再落原记录引用：顺序事务，避免嵌套写锁。
        self._apply_reference_fix(module, entry_id, 归属项目编号)
        return store.find(self.MODULE, receipt_id), "归属已签署，断链已恢复"

    def confirm(
        self, receipt_id: int, *, 确认人: str | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        """资料员从原钻孔链路确认实际修复（非归属类断链）。"""
        with store.edit(self.MODULE):
            receipt = store.find(self.MODULE, receipt_id)
            if receipt is None:
                return None, f"补正回执 {receipt_id} 不存在"
            if receipt.get("status") == "已恢复":
                return None, "该回执已恢复，无需重复确认"
            if receipt.get("断链层级") == ATTRIBUTION_LEVEL:
                return None, "归属类断链须签署归属结案，不能直接确认修复"
            if self._find_broken(receipt["所属模块"], receipt["记录ID"], receipt["断链层级"]):
                return None, "断链仍存在，不能确认修复"
            receipt["status"] = "已恢复"
            receipt["pending"] = False
            receipt["确认人"] = 确认人 or ""
            receipt["恢复时间"] = _now()
            saved = dict(receipt)
        return saved, "已确认实际修复，回执恢复"

    # ------------------------------------------------------------------
    # 回执查询
    # ------------------------------------------------------------------

    def list_receipts(
        self, *, status: str | None = None, 对象编号: str | None = None
    ) -> list[dict[str, Any]]:
        rows = list(store.rows(self.MODULE))
        if status:
            rows = [r for r in rows if r.get("status") == status]
        if 对象编号:
            rows = [r for r in rows if str(r.get("对象编号", "")) == str(对象编号)]
        return rows

    def receipt_detail(self, receipt_id: int) -> dict[str, Any] | None:
        receipt = store.find(self.MODULE, receipt_id)
        if receipt is None:
            return None
        detail = dict(receipt)
        if receipt.get("status") == "复核中":
            detail["待核责任"] = self._pending_duties(receipt)
        detail["断链是否仍存在"] = bool(
            self._find_broken(receipt["所属模块"], receipt["记录ID"], receipt["断链层级"])
        )
        return detail

    def receipts_for(self, module: str, entry_id: int) -> list[dict[str, Any]]:
        return [
            r for r in store.rows(self.MODULE)
            if r.get("所属模块") == module and int(r.get("记录ID", 0)) == int(entry_id)
        ]

    # ------------------------------------------------------------------
    # 项目实际钻孔清单（结题校验共用）
    # ------------------------------------------------------------------

    def project_boreholes(self, project_id: int) -> dict[str, Any]:
        """项目实际钻孔清单：归属未签认的钻孔不计入结题材料。"""
        project = store.find("project_register", project_id)
        if project is None:
            return {"error": f"项目 {project_id} 不存在"}
        name = str(project.get("项目名称", ""))
        code = str(project.get("项目编号", ""))
        rows = [
            r for r in store.rows("borehole_record")
            if str(r.get("所属项目", "")) in (name, code)
        ]
        receipts = store.rows(self.MODULE)
        items: list[dict[str, Any]] = []
        blocked: list[str] = []
        for bh in rows:
            bh_id = str(bh.get("钻孔编号", ""))
            bh_receipts = [
                r for r in receipts
                if r.get("所属模块") == "borehole_record" and str(r.get("对象编号", "")) == bh_id
            ]
            unresolved = [r for r in bh_receipts if r.get("status") != "已恢复"]
            matched = self._project_matches(str(bh.get("所属项目", "")))
            owned = len(matched) == 1 and int(matched[0].get("id", 0)) == int(project_id)
            if unresolved:
                attribution = "待签认"
            elif not owned:
                attribution = "归属未定"
            else:
                attribution = "已确认"
            if attribution != "已确认":
                blocked.append(bh_id)
            items.append({
                "钻孔编号": bh_id,
                "所属项目": bh.get("所属项目"),
                "status": bh.get("status"),
                "归属状态": attribution,
                "回执": [self._receipt_brief(r) for r in bh_receipts] or None,
            })
        return {
            "project": project,
            "boreholes": items,
            "total": len(items),
            "closing_allowed": not blocked,
            "blocked_by": blocked,
        }

    def resolve_project_link(self, borehole: dict[str, Any]) -> dict[str, Any]:
        """钻孔详情里的实际关联项目：唯一匹配才算归属确认。"""
        value = str(borehole.get("所属项目", "") or "").strip()
        if not value:
            return {"status": "未填写", "project": None, "candidates": []}
        matched = self._project_matches(value)
        if len(matched) == 1:
            return {"status": "已确认", "project": matched[0], "candidates": matched}
        if len(matched) > 1:
            return {"status": "归属未定", "project": None, "candidates": matched}
        return {"status": "无匹配", "project": None, "candidates": []}

    # ------------------------------------------------------------------
    # 内部工具
    # ------------------------------------------------------------------

    def _project_matches(self, value: str) -> list[dict[str, Any]]:
        if not value:
            return []
        return [
            r for r in store.rows("project_register")
            if value in (str(r.get("项目名称", "")), str(r.get("项目编号", "")))
        ]

    def _find_broken(
        self, module: str, entry_id: int, level: str
    ) -> dict[str, Any] | None:
        key = f"{module}:{entry_id}:{level}"
        return next(
            (item for item in self.detect_broken_links() if item["key"] == key),
            None,
        )

    def _find_receipt(
        self, module: str, entry_id: int, level: str
    ) -> dict[str, Any] | None:
        return next(
            (
                r for r in store.rows(self.MODULE)
                if r.get("所属模块") == module
                and int(r.get("记录ID", 0)) == int(entry_id)
                and r.get("断链层级") == level
            ),
            None,
        )

    def _repair_brief_for(
        self, module: str, entry_id: int, level: str
    ) -> dict[str, Any] | None:
        receipt = self._find_receipt(module, entry_id, level)
        return self._receipt_brief(receipt) if receipt else None

    @staticmethod
    def _receipt_brief(receipt: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": receipt.get("id"),
            "回执编号": receipt.get("回执编号"),
            "status": receipt.get("status"),
            "受理岗位": receipt.get("受理岗位"),
        }

    @staticmethod
    def _pending_duties(receipt: dict[str, Any]) -> dict[str, Any]:
        return {
            "待核责任方": [
                f"{c.get('项目名称', '')}（{c.get('项目编号', '')}）"
                for c in receipt.get("候选项目") or []
            ],
            "待核材料": [m.get("材料名称", "") for m in receipt.get("材料清单") or []],
            "要求": "两项目核对现场领用原件，签认后再确定归属；签认前不计入任一项目",
        }

    @staticmethod
    def _apply_reference_fix(module: str, entry_id: int, value: str) -> None:
        ref = CROSS_REF_MAP.get(module) or {}
        label = ref.get("parent_label")
        if not label:
            return
        with store.edit(module):
            row = store.find(module, entry_id)
            if row is not None:
                row[label] = value

"""合作交流领域服务：签订合作协议，关联文创产品，并可领用巡演签派清册场次。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


# 协议上记录的清册场次引用字段（兼容多种命名）
REQUISITION_REF_KEYS = [
    "清册场次ID", "巡演签派清册", "签派清册场次", "巡演签派场次", "清册场次",
    "签派场次", "领用清册场次", "清册行ID", "tour_dispatch_id", "dispatch_id",
    "tour_session_id",
]


class CooperationService(BaseModuleService):
    MODULE = "cooperation"
    ENTITY = "合作协议"
    OPERATION_TERM = "签订协议"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "合作方", "合作内容", "签署日期", "协议期限", "清册场次ID", "领用清册场次",
        "登记编号", "负责人", "生效版本", "备注说明",
    ]
    REQUIRED_FIELDS = ["合作方", "合作内容", "签署日期"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"签订协议": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    @staticmethod
    def _ref_from(values: dict[str, Any] | None, params: dict[str, Any] | None = None) -> str | None:
        """从协议字段或动作参数中取出清册场次引用。"""
        source = dict(values or {})
        if isinstance(params, dict):
            for key in REQUISITION_REF_KEYS:
                if params.get(key) not in (None, ""):
                    return str(params[key]).strip()
        for key in REQUISITION_REF_KEYS:
            value = source.get(key)
            if value not in (None, ""):
                return str(value).strip()
        return None

    def _tour_service(self):
        # 懒导入避免服务注册表初始化时的循环导入
        from app.services.tour_dispatch import TourDispatchService
        return TourDispatchService()

    def _requisition_label(self, tour_row: dict[str, Any]) -> str:
        return (f"{tour_row.get('出处')}｜{tour_row.get('举办时间')}"
                f"｜{tour_row.get('场次编号', '')}")

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        values = dict(values)
        ref = self._ref_from(values)

        # 签订/登记时若指定了清册场次，先校验并把规范引用落到协议字段
        if ref:
            tour = self._tour_service().find_requisitionable(ref)
            if tour is not None:
                values["清册场次ID"] = tour["id"]
                values["领用清册场次"] = self._requisition_label(tour)
            else:
                values["清册场次ID"] = ref
                values["备注说明"] = (
                    str(values.get("备注说明", "")) +
                    f"[提醒：领用的巡演签派清册场次「{ref}」未找到合法场次，请在签订协议前更正或重新选择]"
                ).strip()

        # 检查是否关联了已确认的文创产品
        content = values.get("合作内容", "")
        products = [r for r in store.rows("product_dev")
                    if r.get("status") == "已确认"]
        matched = [p.get("产品名称", "") for p in products
                   if p.get("产品名称", "") in content]
        if not matched and products:
            values["备注说明"] = (values.get("备注说明", "") +
                                   "[提醒：合作内容未关联已确认的文创产品]").strip()
        return super()._create_entry(values)

    def attach_requisition(self, coop_id: int, ref: str) -> tuple[dict[str, Any] | None, str]:
        """为已登记的合作协议领用一条巡演签派清册合法场次（签订前可调整）。"""
        tour = self._tour_service().find_requisitionable(ref)
        if tour is None:
            return None, f"未在巡演签派清册中找到可领用的合法场次：{ref}"
        with store.edit(self.MODULE):
            coop = store.find(self.MODULE, coop_id)
            if coop is None:
                return None, f"{self.ENTITY} {coop_id} 不存在或已归档"
            if coop.get("status") == "已确认":
                return None, f"合作协议 {coop_id} 已签订，不能再领用清册场次"
            coop["清册场次ID"] = tour["id"]
            coop["领用清册场次"] = self._requisition_label(tour)
            return coop, (f"合作协议 {coop_id} 已领用清册场次：{tour.get('出处')}，"
                          f"举办时间 {tour.get('举办时间')}（{tour.get('场次编号')}）")

    def run_action(self, entry_id: int, action: str, remark: str | None = None,
                   params: dict[str, Any] | None = None) -> tuple[dict[str, Any] | None, str]:
        """签订协议时必须领用巡演签派清册的一条合法场次（若协议带了清册引用）。

        不带清册引用的普通合作协议保持原有流程，保证既有模块行为不变。
        """
        if action == "签订协议":
            coop = store.find(self.MODULE, entry_id)
            if coop is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            ref = self._ref_from(coop, params)
            if not ref and remark and str(remark).strip().isdigit():
                ref = str(remark).strip()
            if ref:
                tour = self._tour_service().find_requisitionable(ref, exclude_coop_id=entry_id)
                if tour is None or not self._tour_service().is_legal_session(tour):
                    return None, (f"签订协议前须领用巡演签派清册的一条合法场次（引用：{ref}）；"
                                  f"请确认场次时间合法、在合同范围内且未被其他协议领用")
                if tour.get("领用协议ID") and tour.get("领用协议ID") != entry_id:
                    return None, (f"该清册场次（第{tour.get('文件行号')}行）已被协议 "
                                  f"{tour.get('领用协议编号') or tour.get('领用协议ID')} 领用，"
                                  f"同一条场次不能重复领用")
                result, message = super().run_action(entry_id, action)
                if result is not None:
                    self._tour_service().mark_requisitioned(int(tour["id"]), result)
                    result["领用清册场次"] = self._requisition_label(tour)
                    message = (f"{message}；已领用巡演签派清册第{tour.get('文件行号')}行"
                               f"（{tour.get('场次编号')}，{tour.get('举办时间')}，出处 {tour.get('出处')}）")
                return result, message
        return super().run_action(entry_id, action, remark=remark, params=params)

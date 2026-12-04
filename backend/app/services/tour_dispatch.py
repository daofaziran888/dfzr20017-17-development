"""巡演签派清册领域服务。

业务主线：
1. 巡演统筹把合作方的行程文件（CSV / JSON / 行列表）导入「巡演签派清册」；
   导入预览逐行给出文件行号、举办时间、重复场次与时间合法性，非法时间保留原行号
   等待更正，合法行可以继续送签。
2. 同一文件、同一场次再次导入时识别原申请；已经签派的安排保留原时间与接收方。
3. 同一巡演场次的原批准行与改期行都在合同日期范围内时，两行都保留出处；
   合作交流逐场确认承接，同场活动只能在一个日期签派——办结一行后，另一行转为
   「未签」并记录实际原因与原行号，同时给出是否继续原场地搭建的决定。
4. 合作交流签订合作协议时，从清册领用一条合法场次，清册行回写领用协议。
"""
from __future__ import annotations

import csv
import io
import json
import re
from datetime import date, datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store

# ---- 清册行状态 ----
ST_CORRECT = "时间待更正"        # 时间非法，保留原行号等待更正
ST_WAIT_DISPATCH = "待送签"      # 合法行已入库，尚未送合作方签派
ST_DISPATCHED = "已送签"         # 已交合作方签派 / 待承接确认
ST_ORIGINAL_DONE = "原地办结"    # 采纳原批准行：现场按原场搭建
ST_RESCHEDULED_DONE = "改期办结"  # 采纳改期行：合作方按新场次安排运输
ST_UNSIGNED = "未签"             # 同场另一行未获签派，保留原因与原行号

STATUS_ORDER = [
    ST_CORRECT,
    ST_WAIT_DISPATCH,
    ST_DISPATCHED,
    ST_ORIGINAL_DONE,
    ST_RESCHEDULED_DONE,
    ST_UNSIGNED,
]
RESOLVED_STATUSES = {ST_ORIGINAL_DONE, ST_RESCHEDULED_DONE}
TERMINAL_STATUSES = RESOLVED_STATUSES | {ST_UNSIGNED}
# 已经进入签派/办结流程的行，再次导入时时间与接收方受保护
PROTECTED_STATUSES = {ST_DISPATCHED, *TERMINAL_STATUSES}

RESOLUTION_ORIGINAL = "original"
RESOLUTION_RESCHEDULED = "rescheduled"
RESOLUTION_ALIASES = {
    "original": RESOLUTION_ORIGINAL,
    "origin": RESOLUTION_ORIGINAL,
    "原场": RESOLUTION_ORIGINAL,
    "原地": RESOLUTION_ORIGINAL,
    "原地办结": RESOLUTION_ORIGINAL,
    "原批准": RESOLUTION_ORIGINAL,
    "old": RESOLUTION_ORIGINAL,
    "rescheduled": RESOLUTION_RESCHEDULED,
    "reschedule": RESOLUTION_RESCHEDULED,
    "changed": RESOLUTION_RESCHEDULED,
    "改期": RESOLUTION_RESCHEDULED,
    "改期办结": RESOLUTION_RESCHEDULED,
    "延期": RESOLUTION_RESCHEDULED,
    "新场次": RESOLUTION_RESCHEDULED,
}

# 合同约定的巡演日期范围（导入请求可临时覆盖）
DEFAULT_CONTRACT_START = "2026-09-01"
DEFAULT_CONTRACT_END = "2026-12-31"

# 行程文件表头别名 → 清册字段
COLUMN_ALIASES: dict[str, list[str]] = {
    "文件行号": ["文件行号", "行号", "原行号", "line_no", "lineno", "line"],
    "场次编号": ["巡演场次", "场次编号", "场次号", "场次id", "场次", "巡演场次编号",
                "session_id", "session", "tour_session", "schedule_id"],
    "巡演名称": ["巡演名称", "活动名称", "巡演项目", "巡演活动", "项目名称", "活动", "巡演",
                "tour_name", "activity"],
    "举办时间": ["举办时间", "演出时间", "场次时间", "演出日期", "举办日期", "时间安排",
                "时间", "日期", "start_time", "show_time", "time", "date"],
    "举办场地": ["举办场地", "演出场地", "场地名称", "场馆", "剧场", "地点", "演出地点",
                "场地", "venue", "location"],
    "合作方": ["合作方", "接收方", "承接方", "合作单位", "对方单位", "对方", "签派接收方",
               "partner", "receiver", "counterparty"],
    "行程类型": ["行程类型", "场次类型", "安排类型", "行类型", "行程类别", "类型", "版本",
                "row_type", "kind"],
    "行程状态": ["行程状态", "安排状态", "行状态", "签派状态", "审批状态", "批准状态",
                "dispatch_status", "status"],
    "搭建情况": ["搭建情况", "搭建状态", "搭建进度", "搭建安排", "场地搭建", "搭建",
                "setup_status", "build_status"],
    "备注说明": ["备注说明", "备注", "说明", "附注", "remark", "notes", "memo"],
}

# 无表头时按位置兜底映射
POSITIONAL_COLUMNS = [
    "场次编号", "巡演名称", "举办时间", "举办场地", "合作方", "行程类型", "搭建情况", "备注说明",
]

_TIME_DATE_RE = re.compile(r"(\d{4})\s*[-/.年]\s*(\d{1,2})\s*[-/.月]\s*(\d{1,2})\s*日?")
_TIME_CLOCK_RE = re.compile(r"(?:[T\s]|日\s*)(\d{1,2})\s*[:：时]\s*(\d{1,2})\s*(?:分)?")


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def parse_hold_time(raw: Any) -> tuple[str | None, str | None]:
    """把各种写法的举办时间归一化为 'YYYY-MM-DD' 或 'YYYY-MM-DD HH:MM'。

    非法时返回 (None, 原因)，原始文本由调用方保留在行上。
    """
    if raw is None:
        return None, "举办时间为空"
    text = str(raw).strip()
    if not text:
        return None, "举办时间为空"
    match = _TIME_DATE_RE.search(text)
    if not match:
        return None, f"无法识别的时间格式：{text}"
    year, month, day = (int(match.group(i)) for i in range(1, 4))
    try:
        parsed_date = date(year, month, day)
    except ValueError as exc:
        return None, f"非法日期（{text}）：{exc}"
    # 时刻在整段文本中查找（日期正则尾部的空白可能已吃掉日期与时间之间的分隔空格）
    clock = _TIME_CLOCK_RE.search(text)
    if clock:
        hour, minute = int(clock.group(1)), int(clock.group(2))
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            return None, f"非法时刻（{text}）"
        return f"{parsed_date.isoformat()} {hour:02d}:{minute:02d}", None
    return parsed_date.isoformat(), None


def parse_date_bound(value: str | None, default: str) -> date:
    text = (value or "").strip() or default
    normalized, _ = parse_hold_time(text)
    if normalized:
        return date.fromisoformat(normalized[:10])
    return date.fromisoformat(default)


def check_contract_range(normalized_time: str | None,
                         start: str | None = None,
                         end: str | None = None) -> tuple[bool, str]:
    """校验举办时间是否落在合同巡演日期范围内。"""
    if not normalized_time:
        return False, "时间非法，未进行合同范围校验"
    start_date = parse_date_bound(start, DEFAULT_CONTRACT_START)
    end_date = parse_date_bound(end, DEFAULT_CONTRACT_END)
    day = date.fromisoformat(normalized_time[:10])
    if start_date <= day <= end_date:
        return True, f"在合同巡演日期范围 {start_date.isoformat()} 至 {end_date.isoformat()} 内"
    return False, f"举办时间 {day.isoformat()} 超出合同巡演日期范围 {start_date.isoformat()} 至 {end_date.isoformat()}"


def _map_header_cell(cell: str) -> str | None:
    header = str(cell or "").strip()
    if not header:
        return None
    lowered = header.casefold()
    for canonical, aliases in COLUMN_ALIASES.items():
        for alias in aliases:
            if header == alias or lowered == alias.casefold():
                return canonical
    # 宽松包含匹配（如“巡演场次编号（合同号）”）
    for canonical, aliases in COLUMN_ALIASES.items():
        for alias in aliases:
            if len(alias) >= 2 and (alias in header or header in alias):
                return canonical
    return None


def _coerce_rows_payload(payload: dict[str, Any]) -> list[dict[str, Any]] | None:
    """从请求体中取出结构化行列表（rows/lines/records/items）。"""
    for key in ("rows", "lines", "records", "items", "data"):
        value = payload.get(key)
        if isinstance(value, list):
            return [item for item in value if isinstance(item, dict)]
    return None


def parse_itinerary(
    *,
    file_name: str | None = None,
    content: str | None = None,
    rows: list[dict[str, Any]] | None = None,
    contract_start: str | None = None,
    contract_end: str | None = None,
) -> list[dict[str, Any]]:
    """把行程文件内容或结构化行解析成带文件行号的预览行（不写库）。"""
    raw_records: list[tuple[int, dict[str, Any]]] = []

    if rows:
        for index, item in enumerate(rows, start=1):
            line_no = item.get("文件行号") or item.get("行号") or item.get("line_no") or item.get("line") or index
            try:
                line_no = int(line_no)
            except (TypeError, ValueError):
                line_no = index
            mapped: dict[str, Any] = {}
            for key, value in item.items():
                canonical = _map_header_cell(str(key))
                if canonical and canonical != "文件行号":
                    mapped.setdefault(canonical, value)
                elif key in ("文件行号", "行号", "line_no", "line"):
                    continue
            raw_records.append((line_no, mapped))
    elif content is not None and str(content).strip():
        text = str(content)
        stripped = text.strip()
        if stripped.startswith(("[", "{")):
            try:
                parsed = json.loads(stripped)
                if isinstance(parsed, list):
                    json_rows = [item for item in parsed if isinstance(item, dict)]
                elif isinstance(parsed, dict):
                    json_rows = _coerce_rows_payload(parsed) or []
                else:
                    json_rows = []
                return parse_itinerary(
                    file_name=file_name, rows=json_rows,
                    contract_start=contract_start, contract_end=contract_end,
                )
            except json.JSONDecodeError:
                pass
        reader = csv.reader(io.StringIO(text))
        table = [record for record in reader]
        # csv.reader 的 line_num 可在遍历时取；这里表小，直接按物理行重算行号
        non_empty = [(idx + 1, record) for idx, record in enumerate(table)
                     if any(str(cell or "").strip() for cell in record)]
        if not non_empty:
            return []
        first_line_no, first_record = non_empty[0]
        header_map = [_map_header_cell(cell) for cell in first_record]
        is_header = any(mapped in ("场次编号", "举办时间", "巡演名称") for mapped in header_map)
        if is_header:
            for line_no, record in non_empty[1:]:
                mapped = {}
                for cell, canonical in zip(record, header_map):
                    if canonical:
                        mapped.setdefault(canonical, cell)
                raw_records.append((line_no, mapped))
        else:
            # 无表头：首行即数据，按位置映射
            for line_no, record in non_empty:
                mapped = {}
                for idx, cell in enumerate(record):
                    canonical = POSITIONAL_COLUMNS[idx] if idx < len(POSITIONAL_COLUMNS) else None
                    if canonical:
                        mapped[canonical] = cell
                raw_records.append((line_no, mapped))
    else:
        return []

    lines: list[dict[str, Any]] = []
    for line_no, raw in raw_records:
        lines.append(build_preview_line(
            line_no=line_no,
            raw=raw,
            file_name=file_name or "",
            contract_start=contract_start,
            contract_end=contract_end,
        ))

    # 批内重复场次标记：同一场次编号出现多行（原批准 / 改期两行正是这种情况）
    session_counts: dict[str, int] = {}
    for line in lines:
        session_counts[line["场次编号"]] = session_counts.get(line["场次编号"], 0) + 1
    for line in lines:
        count = session_counts[line["场次编号"]]
        line["重复场次"] = count > 1
        line["duplicate_session"] = count > 1
        if count > 1:
            others = [str(item["文件行号"]) for item in lines
                      if item["场次编号"] == line["场次编号"] and item["文件行号"] != line["文件行号"]]
            line["重复场次提示"] = f"同一场次另有导入行：第 {'、'.join(others)} 行"
        else:
            line["重复场次提示"] = ""
    return lines


def _detect_reschedule(raw: dict[str, Any], trip_type: str, trip_status: str,
                      build_status: str, remark: str) -> bool:
    haystack = " ".join(str(v or "") for v in (trip_type, trip_status, build_status, remark))
    return any(token in haystack for token in ("改期", "延期", "顺延", "调整至", "新场次", "新时间"))


def build_preview_line(
    *,
    line_no: int,
    raw: dict[str, Any],
    file_name: str,
    contract_start: str | None = None,
    contract_end: str | None = None,
) -> dict[str, Any]:
    """把一行原始映射整理成清册预览行（中文键为主，附英文别名方便接口消费）。"""
    time_raw = str(raw.get("举办时间") or "").strip()
    normalized, time_error = parse_hold_time(time_raw)
    time_valid = normalized is not None
    in_range, range_message = check_contract_range(normalized, contract_start, contract_end)

    session = str(raw.get("场次编号") or "").strip()
    tour_name = str(raw.get("巡演名称") or "").strip()
    if not session:
        session = tour_name or f"未命名场次-行{line_no}"

    venue = str(raw.get("举办场地") or "").strip()
    partner = str(raw.get("合作方") or "").strip()
    trip_type_raw = str(raw.get("行程类型") or "").strip()
    trip_status = str(raw.get("行程状态") or "").strip()
    build_status = str(raw.get("搭建情况") or "").strip()
    remark = str(raw.get("备注说明") or "").strip()

    is_rescheduled = _detect_reschedule(raw, trip_type_raw, trip_status, build_status, remark)
    if is_rescheduled:
        trip_type = "改期行"
    elif "原" in trip_type_raw or "原场" in trip_status or "原定" in trip_type_raw:
        trip_type = "原批准行"
    else:
        trip_type = trip_type_raw or ("改期行" if is_rescheduled else "行程行")

    build_started = any(token in build_status for token in ("已开始", "已经开始", "已进场", "搭建中", "开始搭建"))
    provenance = f"{file_name or '行程文件'}：第{line_no}行"

    line: dict[str, Any] = {
        # 出处与行号
        "来源文件": file_name or "行程文件",
        "文件行号": line_no,
        "line_no": line_no,
        "出处": provenance,
        "provenance": provenance,
        # 场次标识
        "场次编号": session,
        "session_key": session,
        "巡演名称": tour_name,
        # 时间
        "举办时间": normalized if time_valid else time_raw,
        "time": normalized if time_valid else time_raw,
        "时间原文": time_raw,
        "时间合法": time_valid,
        "time_valid": time_valid,
        "时间错误": time_error or "",
        # 合作范围
        "符合合作范围": bool(time_valid and in_range),
        "in_scope": bool(time_valid and in_range),
        "范围说明": range_message,
        # 安排信息
        "举办场地": venue,
        "venue": venue,
        "合作方": partner,
        "接收方": partner,
        "receiver": partner,
        "行程类型": trip_type,
        "改期行": is_rescheduled,
        "行程状态原文": trip_status,
        "搭建情况": build_status,
        "搭建已开始": build_started,
        "备注说明": remark,
        # 预览期占位
        "重复场次": False,
        "duplicate_session": False,
        "重复场次提示": "",
    }
    return line


class TourDispatchService(BaseModuleService):
    """巡演签派清册：导入预览、识别原申请、送签与同场二选一办结。"""

    MODULE = "tour_dispatch"
    ENTITY = "巡演签派清册"
    OPERATION_TERM = "导入行程"
    LIST_FIELDS = [
        "来源文件", "文件行号", "场次编号", "巡演名称", "举办时间", "时间原文",
        "时间合法", "符合合作范围", "范围说明", "举办场地", "合作方", "接收方",
        "行程类型", "改期行", "搭建情况", "搭建已开始", "出处", "重复场次",
        "状态结论", "承接结论", "未签原因", "搭建指引", "继续原场地搭建",
        "运输安排", "签派日期", "领用状态", "领用协议编号", "登记编号",
        "负责人", "生效版本", "备注说明",
    ]
    REQUIRED_FIELDS = ["场次编号", "举办时间"]
    STATUS_ORDER = STATUS_ORDER
    ACTION_RULES = {
        "送签": ST_DISPATCHED,
        "原地办结": ST_ORIGINAL_DONE,
        "改期办结": ST_RESCHEDULED_DONE,
        "更正时间": ST_CORRECT,
    }
    NEGATIVE_ACTIONS: list[str] = []

    # ---------- 导入预览 / 入库 ----------

    def preview_import(self, *, file_name: str | None = None, content: str | None = None,
                       rows: list[dict[str, Any]] | None = None,
                       contract_start: str | None = None,
                       contract_end: str | None = None) -> dict[str, Any]:
        """只解析不写库：返回逐行预览（行号、时间、重复场次、原申请匹配）。"""
        lines = parse_itinerary(
            file_name=file_name, content=content, rows=rows,
            contract_start=contract_start, contract_end=contract_end,
        )
        existing = store.rows(self.MODULE)
        for line in lines:
            match, match_kind = self._match_existing(existing, line)
            if match is not None:
                line["已存在原申请"] = True
                line["原申请ID"] = match.get("id")
                line["原申请状态"] = match.get("status")
                line["匹配方式"] = match_kind
            else:
                line["已存在原申请"] = False
                line["原申请ID"] = None
                line["原申请状态"] = ""
                line["匹配方式"] = ""
        return self._import_summary(lines, file_name or "行程文件", persisted=False)

    def commit_import(self, *, file_name: str | None = None, content: str | None = None,
                      rows: list[dict[str, Any]] | None = None,
                      contract_start: str | None = None,
                      contract_end: str | None = None) -> dict[str, Any]:
        """解析并 upsert：同文件同行号 / 同文件同场次时间识别原申请，不重复建单。"""
        lines = parse_itinerary(
            file_name=file_name, content=content, rows=rows,
            contract_start=contract_start, contract_end=contract_end,
        )
        file_label = file_name or "行程文件"
        created = recognized = updated = protected = corrected = 0
        result_lines: list[dict[str, Any]] = []
        with store.edit(self.MODULE):
            records = store.rows(self.MODULE)
            next_id = max((int(row.get("id", 0)) for row in records), default=0)
            for line in lines:
                match, match_kind = self._match_existing(records, line)
                if match is None:
                    next_id += 1
                    entry = self._build_entry(next_id, line)
                    records.append(entry)
                    created += 1
                    view = dict(line)
                    view.update(self._row_view(entry))
                    view["导入结果"] = "新增"
                    result_lines.append(view)
                    continue

                recognized += 1
                entry = match
                entry["重新导入次数"] = int(entry.get("重新导入次数", 0)) + 1
                entry["最近导入时间"] = now_text()
                if entry.get("status") in PROTECTED_STATUSES:
                    # 已经签派/办结的安排：原时间与接收方保留，不被文件覆盖
                    protected += 1
                    line["举办时间"] = entry.get("举办时间", line["举办时间"])
                    line["time"] = entry.get("举办时间", line["time"])
                    view = dict(line)
                    view.update(self._row_view(entry))
                    view["导入结果"] = "识别原申请-保留签派安排"
                    view["保留原时间"] = entry.get("举办时间")
                    view["保留接收方"] = entry.get("接收方")
                    result_lines.append(view)
                    continue

                # 尚未签派：允许用文件内容补全/更正
                was_invalid = not entry.get("时间合法", True)
                if line["时间合法"]:
                    entry["举办时间"] = line["举办时间"]
                    entry["time"] = line["举办时间"]
                    entry["时间原文"] = line["时间原文"]
                    entry["时间合法"] = True
                    entry["time_valid"] = True
                    entry["时间错误"] = ""
                    entry["符合合作范围"] = line["符合合作范围"]
                    entry["in_scope"] = line["in_scope"]
                    entry["范围说明"] = line["范围说明"]
                    if was_invalid:
                        entry["status"] = ST_WAIT_DISPATCH
                        entry["pending"] = True
                        corrected += 1
                entry["来源文件"] = line["来源文件"]
                entry["文件行号"] = line["文件行号"]
                entry["line_no"] = line["文件行号"]
                entry["出处"] = line["出处"]
                entry["provenance"] = line["出处"]
                entry["场次编号"] = line["场次编号"]
                entry["session_key"] = line["场次编号"]
                entry["巡演名称"] = line["巡演名称"] or entry.get("巡演名称", "")
                entry["举办场地"] = line["举办场地"] or entry.get("举办场地", "")
                if line["合作方"]:
                    entry["合作方"] = line["合作方"]
                    entry.setdefault("接收方", line["合作方"])
                entry["行程类型"] = line["行程类型"]
                entry["改期行"] = line["改期行"]
                entry["搭建情况"] = line["搭建情况"] or entry.get("搭建情况", "")
                entry["搭建已开始"] = line["搭建已开始"]
                entry["备注说明"] = line["备注说明"] or entry.get("备注说明", "")
                entry["重复场次"] = line["重复场次"] or entry.get("重复场次", False)
                entry["duplicate_session"] = entry["重复场次"]
                updated += 1
                view = dict(line)
                view.update(self._row_view(entry))
                view["导入结果"] = "识别原申请-已更新" if not was_invalid else "识别原申请-时间已更正"
                result_lines.append(view)

        summary = self._import_summary(result_lines, file_label, persisted=True)
        summary.update({
            "created": created,
            "recognized": recognized,
            "updated": updated,
            "protected": protected,
            "corrected": corrected,
            "items": [self._row_view(row) for row in store.rows(self.MODULE)],
        })
        summary["message"] = (
            f"《{file_label}》导入完成：共 {summary['total']} 行，新增 {created} 条，"
            f"识别原申请 {recognized} 条（其中 {protected} 条已签派安排保留原时间与接收方），"
            f"时间待更正 {summary['invalid_count']} 行（保留原行号），重复场次 {summary['duplicate_count']} 行；"
            f"合法行可继续送签。"
        )
        return summary

    # ---------- 送签 / 办结 / 更正 ----------

    def dispatch_entry(self, entry_id: int, receiver: str | None = None) -> tuple[dict[str, Any] | None, str]:
        """把一条合法场次交给合作方签派（逐场确认承接的起点）。"""
        with store.edit(self.MODULE):
            entry = store.find(self.MODULE, entry_id)
            if entry is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            line_no = entry.get("文件行号")
            if entry.get("status") in TERMINAL_STATUSES:
                return entry, f"第{line_no}行已处于「{entry.get('status')}」终态，不能重复送签"
            if not entry.get("时间合法"):
                return None, (f"第{line_no}行举办时间非法（原文：{entry.get('时间原文') or '空'}），"
                              f"已保留原行号，更正为合法时间后才能送签")
            if entry.get("status") == ST_DISPATCHED:
                return entry, (f"第{line_no}行已送签，原时间（{entry.get('举办时间')}）与接收方"
                              f"（{entry.get('接收方') or entry.get('合作方')}）保持不变")
            target_receiver = (receiver or entry.get("接收方") or entry.get("合作方") or "").strip()
            entry["接收方"] = target_receiver or "巡演合作方"
            if not entry.get("合作方"):
                entry["合作方"] = entry["接收方"]
            entry["status"] = ST_DISPATCHED
            entry["pending"] = True
            entry["abnormal"] = False
            entry["送签时间"] = now_text()
            entry["签派日期"] = str(entry.get("举办时间") or "")[:10]
            return entry, (f"第{line_no}行（{entry.get('场次编号')}，{entry.get('举办时间')}）"
                           f"已送合作方「{entry['接收方']}」签派承接；出处 {entry.get('出处')}")

    def resolve_entry(self, entry_id: int, resolution: str,
                      remark: str | None = None) -> tuple[dict[str, Any] | None, str]:
        """办理同场二选一：原地办结或改期办结，同时把同场另一行置为未签并保留原因/行号。"""
        kind = RESOLUTION_ALIASES.get(str(resolution or "").strip())
        if kind is None:
            return None, "办结方式无效：请使用 original（原地办结）或 rescheduled（改期办结）"
        with store.edit(self.MODULE):
            chosen = store.find(self.MODULE, entry_id)
            if chosen is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            if not chosen.get("时间合法"):
                return None, f"第{chosen.get('文件行号')}行举办时间非法，不能办理承接办结"
            session_key = chosen.get("场次编号") or f"未命名-{entry_id}"
            all_rows = store.rows(self.MODULE)
            session_rows = [r for r in all_rows if (r.get("场次编号") or f"未命名-{r.get('id')}") == session_key]
            already = next((r for r in session_rows if r.get("status") in RESOLVED_STATUSES
                            and r["id"] != chosen["id"]), None)
            if already is not None:
                return None, (f"同场活动「{session_key}」只能在一个日期签派：已按第{already.get('文件行号')}行"
                              f"（{already.get('status')}，{already.get('举办时间')}）办结，不能再办理第"
                              f"{chosen.get('文件行号')}行")
            if chosen.get("status") in RESOLVED_STATUSES:
                return chosen, f"第{chosen.get('文件行号')}行已按「{chosen.get('status')}」办结，无需重复办理"

            chosen["办结时间"] = now_text()
            chosen["办结备注"] = remark or ""
            chosen["接收方"] = chosen.get("接收方") or chosen.get("合作方") or "巡演合作方"
            chosen["签派日期"] = str(chosen.get("举办时间") or "")[:10]

            closed: list[dict[str, Any]] = []
            if kind == RESOLUTION_ORIGINAL:
                chosen["status"] = ST_ORIGINAL_DONE
                chosen["承接结论"] = ST_ORIGINAL_DONE
                chosen["继续原场地搭建"] = True
                chosen["搭建决定"] = "继续原场地搭建"
                chosen["搭建指引"] = (
                    f"原地办结：统筹可继续原场地搭建，现场依原场场次（{chosen.get('举办时间')}"
                    f"{('，' + chosen['举办场地']) if chosen.get('举办场地') else ''}）按原方案施工。")
                chosen["搭建安排"] = "按原场次、原场地继续搭建"
                chosen["运输安排"] = ""
            else:
                chosen["status"] = ST_RESCHEDULED_DONE
                chosen["承接结论"] = ST_RESCHEDULED_DONE
                chosen["继续原场地搭建"] = False
                chosen["搭建决定"] = "停止原场地搭建，按新场次运输"
                chosen["搭建指引"] = (
                    f"改期办结：统筹应停止原场地搭建、不再按原场施工；"
                    f"合作方可依新场次（{chosen.get('举办时间')}"
                    f"{('，' + chosen['举办场地']) if chosen.get('举办场地') else ''}）安排运输与进场。")
                chosen["搭建安排"] = "停止原场地搭建"
                chosen["运输安排"] = (
                    f"合作方依新场次 {chosen.get('举办时间')}"
                    f"{('（' + chosen['举办场地'] + '）') if chosen.get('举办场地') else ''}"
                    f"安排道具运输、装车与进场。")

            for sibling in session_rows:
                if sibling["id"] == chosen["id"]:
                    continue
                if sibling.get("status") in TERMINAL_STATUSES:
                    continue
                if not sibling.get("时间合法"):
                    # 非法时间行仍在更正流程中，不替它下未签结论
                    continue
                sibling["status"] = ST_UNSIGNED
                sibling["承接结论"] = ST_UNSIGNED
                sibling["pending"] = False
                sibling["abnormal"] = False
                sibling["未签原因"] = self._unsigned_reason(chosen, sibling, kind)
                closed.append(sibling)

            chosen["pending"] = False
            chosen["abnormal"] = False
            closed_desc = "；".join(
                f"第{s.get('文件行号')}行（{s.get('出处')}）转未签：{s.get('未签原因')}"
                for s in closed
            ) or "同场无其他待办行程行"
            message = (
                f"「{session_key}」已按第{chosen.get('文件行号')}行办理{chosen['status']}"
                f"（{chosen.get('举办时间')}，出处 {chosen.get('出处')}），同场仅在该日期签派；"
                f"统筹{('可继续原场地搭建' if kind == RESOLUTION_ORIGINAL else '应停止原场地搭建，合作方按新场次安排运输')}。"
                f"未签行处理：{closed_desc}"
            )
            return chosen, message

    def correct_time(self, entry_id: int, new_time: str) -> tuple[dict[str, Any] | None, str]:
        """更正非法时间：原文件行号与出处保持不变，更正后转为待送签。"""
        normalized, error = parse_hold_time(new_time)
        if normalized is None:
            return None, f"更正时间仍不合法：{error}；原行号保留，可再次更正"
        with store.edit(self.MODULE):
            entry = store.find(self.MODULE, entry_id)
            if entry is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            old_time = entry.get("举办时间")
            in_range, range_message = check_contract_range(normalized)
            entry["更正前时间"] = old_time
            entry["举办时间"] = normalized
            entry["time"] = normalized
            entry["时间合法"] = True
            entry["time_valid"] = True
            entry["时间错误"] = ""
            entry["符合合作范围"] = in_range
            entry["in_scope"] = in_range
            entry["范围说明"] = range_message
            entry["更正时间"] = now_text()
            entry["更正后时间"] = normalized
            if entry.get("status") == ST_CORRECT:
                entry["status"] = ST_WAIT_DISPATCH
                entry["pending"] = True
            return entry, (f"第{entry.get('文件行号')}行时间已更正为 {normalized}"
                           f"（原行号 {entry.get('文件行号')}、出处 {entry.get('出处')} 保留），该行可送签")

    # ---------- 查询：场次分组 / 合法场次领用 ----------

    def list_session_groups(self) -> list[dict[str, Any]]:
        """按巡演场次编号分组，给出二选一结论与统筹的搭建决定。"""
        groups: dict[str, list[dict[str, Any]]] = {}
        for row in store.rows(self.MODULE):
            key = row.get("场次编号") or f"未命名-{row.get('id')}"
            groups.setdefault(str(key), []).append(row)
        result: list[dict[str, Any]] = []
        for key, rows in groups.items():
            rows_sorted = sorted(rows, key=lambda r: int(r.get("文件行号") or 0))
            resolved = next((r for r in rows_sorted if r.get("status") in RESOLVED_STATUSES), None)
            if resolved is not None and resolved["status"] == ST_ORIGINAL_DONE:
                decision, continue_setup = RESOLUTION_ORIGINAL, True
                setup_brief = "原地办结：统筹可继续原场地搭建，现场依原场时间与原场地施工"
            elif resolved is not None and resolved["status"] == ST_RESCHEDULED_DONE:
                decision, continue_setup = RESOLUTION_RESCHEDULED, False
                setup_brief = "改期办结：统筹应停止原场地搭建，合作方依新场次安排运输"
            else:
                decision, continue_setup = "pending", None
                setup_brief = "原批准行与改期行均待合作方确认，尚未形成签派与搭建决定"
            result.append({
                "session_key": key,
                "场次编号": key,
                "巡演名称": rows_sorted[0].get("巡演名称", ""),
                "rows": [self._row_view(r) for r in rows_sorted],
                "row_count": len(rows_sorted),
                "resolved_id": resolved.get("id") if resolved else None,
                "resolution": decision,
                "办结状态": resolved.get("status") if resolved else "",
                "continue_original_setup": continue_setup,
                "是否继续原场地搭建": continue_setup,
                "搭建决定": setup_brief,
                "unsigned_rows": [
                    {"id": r.get("id"), "文件行号": r.get("文件行号"),
                     "出处": r.get("出处"), "未签原因": r.get("未签原因", "")}
                    for r in rows_sorted if r.get("status") == ST_UNSIGNED
                ],
            })
        result.sort(key=lambda g: g["session_key"])
        return result

    def is_legal_session(self, row: dict[str, Any]) -> bool:
        """一条「合法场次」：时间可解析、在合同范围内、未处于更正/未签终态。"""
        return (
            bool(row.get("时间合法"))
            and row.get("符合合作范围") is not False
            and row.get("status") not in (ST_CORRECT, ST_UNSIGNED)
        )

    def list_valid_sessions(self) -> list[dict[str, Any]]:
        """供合作交流签订协议时领用的合法场次清单。"""
        out: list[dict[str, Any]] = []
        for row in store.rows(self.MODULE):
            legal = self.is_legal_session(row)
            requisitioned = bool(row.get("领用协议ID"))
            view = self._row_view(row)
            view.update({
                "合法场次": legal,
                "legal": legal,
                "可领用": legal and not requisitioned,
                "requisitionable": legal and not requisitioned,
                "领用说明": (
                    f"已被协议 {row.get('领用协议编号') or row.get('领用协议ID')} 领用"
                    if requisitioned else ("可领用" if legal else "时间/范围或状态不合法，不可领用")
                ),
            })
            out.append(view)
        return out

    def find_requisitionable(self, ref: Any, exclude_coop_id: int | None = None) -> dict[str, Any] | None:
        """按清册行 id、出处、场次+行号、登记编号等定位一条可领用的合法场次。"""
        if ref is None:
            return None
        text = str(ref).strip()
        if not text:
            return None
        rows = store.rows(self.MODULE)

        candidates: list[dict[str, Any]] = []
        if text.isdigit():
            target = int(text)
            candidates = [r for r in rows if int(r.get("id", -1)) == target]
        if not candidates:
            # 支持出处、登记编号、“场次#行号”、领用标签等多种引用写法（子串匹配）
            def haystack(r: dict[str, Any]) -> str:
                return " ".join(str(r.get(key) or "") for key in (
                    "出处", "provenance", "登记编号", "场次编号", "文件行号",
                    "领用清册场次", "来源文件", "举办时间",
                )) + f" #{r.get('id', '')} {r.get('场次编号', '')}#{r.get('文件行号', '')}"

            candidates = [r for r in rows if text in haystack(r)]
        for row in candidates:
            if not self.is_legal_session(row):
                continue
            if row.get("领用协议ID") and row.get("领用协议ID") != exclude_coop_id:
                continue
            return row
        # 引用的行存在但不可领用（如已被其他协议领用），也返回给调用方做精确报错
        return candidates[0] if candidates else None

    def mark_requisitioned(self, tour_id: int, coop_entry: dict[str, Any]) -> dict[str, Any] | None:
        """协议签订成功后，回写清册行的领用协议信息（出处与时间不动）。"""
        with store.edit(self.MODULE):
            row = store.find(self.MODULE, tour_id)
            if row is None:
                return None
            row["领用状态"] = "已领用"
            row["领用协议ID"] = coop_entry.get("id")
            row["领用协议编号"] = coop_entry.get("登记编号") or f"COOP-{int(coop_entry.get('id', 0)):04d}"
            row["领用合作方"] = coop_entry.get("合作方", "")
            row["领用合作内容"] = coop_entry.get("合作内容", "")
            row["领用时间"] = now_text()
            return row

    # ---------- 通用动作分派（兼容 /api/{module}/{id}/actions） ----------

    def run_action(self, entry_id: int, action: str, remark: str | None = None,
                   params: dict[str, Any] | None = None) -> tuple[dict[str, Any] | None, str]:
        action = (action or "").strip()
        params = params if isinstance(params, dict) else None
        if action in ("送签", "签派", "提交签派", "送签承接", "确认送签"):
            receiver = None
            if params:
                receiver = params.get("receiver") or params.get("接收方")
            return self.dispatch_entry(entry_id, receiver=receiver or (remark or None))
        if action in ("原地办结", "确认原地办结", "原场办结", "按原场办结"):
            return self.resolve_entry(entry_id, RESOLUTION_ORIGINAL, remark)
        if action in ("改期办结", "确认改期办结", "改期承接", "按改期办结"):
            return self.resolve_entry(entry_id, RESOLUTION_RESCHEDULED, remark)
        if action in ("确认承接", "承接确认", "确认签派", "逐场承接", "承接"):
            # 未显式指定办结方式时，按该行的行程类型推断采纳原场还是改期
            row = store.find(self.MODULE, entry_id)
            if row is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            kind = RESOLUTION_RESCHEDULED if row.get("改期行") or "改期" in str(row.get("行程类型") or "") else RESOLUTION_ORIGINAL
            if params and params.get("resolution"):
                kind = RESOLUTION_ALIASES.get(str(params["resolution"]).strip(), kind)
            return self.resolve_entry(entry_id, kind, remark)
        if action == "更正时间":
            new_time = remark
            if params:
                new_time = params.get("time") or params.get("举办时间") or params.get("new_time") or new_time
            if not new_time:
                return None, "更正时间动作需要在 remark/params 中提供新的举办时间"
            return self.correct_time(entry_id, str(new_time))
        return super().run_action(entry_id, action)

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        """通用登记入口：手工登记一行清册场次，同样做时间合法性归一。"""
        values = dict(values)
        time_raw = str(values.get("举办时间") or "").strip()
        normalized, error = parse_hold_time(time_raw)
        if normalized:
            values["举办时间"] = normalized
            values.setdefault("时间原文", time_raw)
            values["时间合法"] = True
            values["时间错误"] = ""
            in_range, message = check_contract_range(normalized)
            values["符合合作范围"] = in_range
            values["范围说明"] = message
        else:
            values["时间合法"] = False
            values["时间错误"] = error or "举办时间非法"
            values["符合合作范围"] = False
            values.setdefault("时间原文", time_raw)
        if not str(values.get("出处") or "").strip():
            source = values.get("来源文件") or "手工登记"
            line_no = values.get("文件行号") or "—"
            values["出处"] = f"{source}：第{line_no}行"
        entry, missing = super()._create_entry(values)
        if entry is None:
            return entry, missing
        entry["line_no"] = entry.get("文件行号")
        entry["time"] = entry.get("举办时间")
        entry["duplicate_session"] = bool(entry.get("重复场次", False))
        entry["status"] = ST_WAIT_DISPATCH if entry.get("时间合法") else ST_CORRECT
        entry["pending"] = True
        if not entry.get("登记编号"):
            entry["登记编号"] = f"TD-{int(entry['id']):04d}"
        return entry, []

    # ---------- 内部工具 ----------

    def _build_entry(self, entry_id: int, line: dict[str, Any]) -> dict[str, Any]:
        entry: dict[str, Any] = {"id": entry_id, "status": ST_WAIT_DISPATCH if line["时间合法"] else ST_CORRECT,
                                 "pending": True, "abnormal": False}
        for field in self.LIST_FIELDS:
            entry[field] = line.get(field, "" if field not in ("文件行号",) else line.get("文件行号"))
        entry["文件行号"] = line["文件行号"]
        entry["line_no"] = line["文件行号"]
        entry["time"] = line["举办时间"]
        entry["duplicate_session"] = line["重复场次"]
        entry["登记编号"] = f"TD-{entry_id:04d}"
        entry["承接结论"] = ""
        entry["未签原因"] = ""
        entry["搭建指引"] = ""
        entry["继续原场地搭建"] = None
        entry["运输安排"] = ""
        entry["签派日期"] = str(line["举办时间"])[:10] if line["时间合法"] else ""
        entry["领用状态"] = ""
        entry["领用协议ID"] = None
        entry["领用协议编号"] = ""
        entry["重新导入次数"] = 0
        return entry

    @staticmethod
    def _row_view(row: dict[str, Any]) -> dict[str, Any]:
        """返回带英文别名的行视图（不复制大对象以外的东西，直接补充键）。"""
        view = dict(row)
        view.setdefault("line_no", row.get("文件行号"))
        view.setdefault("time", row.get("举办时间"))
        view.setdefault("duplicate_session", row.get("重复场次", False))
        view.setdefault("session_key", row.get("场次编号"))
        view.setdefault("provenance", row.get("出处"))
        return view

    def _match_existing(self, rows: list[dict[str, Any]], line: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        """识别原申请：优先 同文件+原行号，其次 同文件+同场次+同原始时间，最后出处。"""
        file_name = line.get("来源文件") or ""
        line_no = line.get("文件行号")
        if file_name and line_no is not None:
            for row in rows:
                if row.get("来源文件") == file_name and int(row.get("文件行号") or -1) == int(line_no):
                    return row, "同文件同文件行号"
        if file_name:
            for row in rows:
                if (row.get("来源文件") == file_name
                        and row.get("场次编号") == line.get("场次编号")
                        and str(row.get("时间原文") or row.get("举办时间") or "") == str(line.get("时间原文") or "")):
                    return row, "同文件同场次同时间"
        provenance = line.get("出处")
        if provenance:
            for row in rows:
                if row.get("出处") == provenance:
                    return row, "出处一致"
        return None, ""

    @staticmethod
    def _unsigned_reason(chosen: dict[str, Any], sibling: dict[str, Any], kind: str) -> str:
        """为未签行生成保留实际原因与原行号的说明。"""
        same_rule = "同场活动只能在一个日期签派"
        if kind == RESOLUTION_ORIGINAL:
            return (
                f"{same_rule}：本场次已采纳原批准行（出处 {chosen.get('出处')}，"
                f"举办时间 {chosen.get('举办时间')}"
                f"{('，场地 ' + str(chosen.get('举办场地'))) if chosen.get('举办场地') else ''}"
                f"{('，' + str(chosen.get('搭建情况'))) if chosen.get('搭建情况') else ''}）"
                f"原地办结，现场按原场搭建；本行（文件第{sibling.get('文件行号')}行，"
                f"{sibling.get('行程类型') or '行程行'}，时间 {sibling.get('举办时间')}）的改期安排"
                f"未获签派承接。本行原行号 {sibling.get('文件行号')} 与出处 {sibling.get('出处')} 保留备查。"
            )
        return (
            f"{same_rule}：本场次已采纳改期行（出处 {chosen.get('出处')}，新举办时间 "
            f"{chosen.get('举办时间')}{('，场地 ' + str(chosen.get('举办场地'))) if chosen.get('举办场地') else ''}）"
            f"改期办结，合作方依新场次安排运输；原批准行（本行，文件第{sibling.get('文件行号')}行，"
            f"原时间 {sibling.get('举办时间')}"
            f"{('，' + str(sibling.get('搭建情况'))) if sibling.get('搭建情况') else ''}）不再签派，"
            f"原场地停止搭建。本行原行号 {sibling.get('文件行号')} 与出处 {sibling.get('出处')} 保留备查。"
        )

    @staticmethod
    def _import_summary(lines: list[dict[str, Any]], file_label: str, *, persisted: bool) -> dict[str, Any]:
        invalid = [l for l in lines if not l.get("时间合法")]
        dup = [l for l in lines if l.get("重复场次")]
        return {
            "ok": True,
            "file_name": file_label,
            "persisted": persisted,
            "total": len(lines),
            "valid_count": len(lines) - len(invalid),
            "invalid_count": len(invalid),
            "duplicate_count": len(dup),
            "duplicate_lines": [l.get("文件行号") for l in dup],
            "invalid_lines": [
                {"文件行号": l.get("文件行号"), "举办时间": l.get("时间原文"),
                 "时间错误": l.get("时间错误")}
                for l in invalid
            ],
            "lines": [TourDispatchService._row_view(l) if "id" in l else l for l in lines],
            "message": (
                f"预览《{file_label}》：共 {len(lines)} 行，合法 {len(lines) - len(invalid)} 行，"
                f"时间非法 {len(invalid)} 行（保留原行号等待更正），重复场次 {len(dup)} 行"
                f"（行号：{'、'.join(str(l.get('文件行号')) for l in dup) or '无'}）。"
            ),
        }

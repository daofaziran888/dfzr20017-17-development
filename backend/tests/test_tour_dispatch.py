"""巡演签派清册（tour_dispatch） feature 测试。

覆盖需求主线：
- 行程文件导入预览：文件行号、举办时间、重复场次；非法时间保留原行号；
- 导入入库与同文件同场次再导入识别原申请，已签派安排保留原时间与接收方；
- 同一巡演场次原批准行/改期行二选一签派，两张行程保留出处，未签行保留实际原因与原行号；
- 原地办结 → 继续原场地搭建；改期办结 → 停止原场搭建、依新场次运输；
- 合作交流签订协议时领用清册一条合法场次。
"""
from __future__ import annotations

import pytest


ITINERARY_CSV = """巡演场次,巡演名称,举办时间,举办场地,合作方,行程类型,搭建情况
TOUR-001,非遗展演巡演,2026-10-18 19:30,苏州文化中心大剧院,江南演艺合作方,原批准,搭建已经开始
TOUR-001,非遗展演巡演,2026-11-08 19:30,苏州文化中心大剧院,江南演艺合作方,改期(主办方已批准并已送承接),
TOUR-002,非遗展演巡演,时间待定,南京保利大剧院,江苏巡演承办中心,行程行,
TOUR-003,非遗展演巡演,2026-10-25 19:30,杭州大剧院,浙江文旅展演中心,原批准,未开始
"""

FILE_NAME = "合作方巡演行程_测试.csv"


@pytest.fixture
def client(reset_store):
    from app.main import app
    from fastapi.testclient import TestClient
    return TestClient(app)


def _import(client, content=ITINERARY_CSV, file_name=FILE_NAME):
    resp = client.post("/api/tour_dispatch/import", json={"file_name": file_name, "content": content})
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True
    return data


def _ids_by_line(import_data):
    return {line["文件行号"]: line["id"] for line in import_data["lines"]}


# ---------- 模块注册与通用资源接口 ----------

def test_tour_module_registered(client):
    resp = client.get("/api/health")
    assert resp.json()["modules"] == 19
    resp = client.get("/api/tour_dispatch?size=200")
    assert resp.status_code == 200
    assert resp.json()["total"] >= 4  # 种子数据中的示例清册行
    # 别名 key 分派到同一份清册
    alias = client.get("/api/tour_roster?size=200")
    assert alias.status_code == 200
    assert alias.json()["total"] == resp.json()["total"]


# ---------- 导入预览 ----------

def test_preview_lists_line_no_time_and_duplicate_sessions(client):
    resp = client.post("/api/tour_dispatch/import/preview",
                      json={"file_name": FILE_NAME, "content": ITINERARY_CSV})
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 4
    assert data["valid_count"] == 3
    assert data["invalid_count"] == 1
    assert data["duplicate_count"] == 2

    by_line = {line["文件行号"]: line for line in data["lines"]}
    # 物理文件行号：表头第1行，数据从第2行开始
    assert by_line[2]["举办时间"] == "2026-10-18 19:30"
    assert by_line[2]["时间合法"] is True
    assert by_line[2]["重复场次"] is True
    assert by_line[3]["举办时间"] == "2026-11-08 19:30"
    assert by_line[3]["重复场次"] is True
    # 重复场次互相提示行号
    assert "3" in by_line[2]["重复场次提示"]
    assert "2" in by_line[3]["重复场次提示"]
    # 非法时间保留原行号与原文
    bad = by_line[4]
    assert bad["文件行号"] == 4
    assert bad["时间合法"] is False
    assert bad["举办时间"] == "时间待定"
    assert bad["时间原文"] == "时间待定"
    assert bad["时间错误"]
    # 两行备选都在合同巡演日期范围内
    assert by_line[2]["符合合作范围"] is True
    assert by_line[3]["符合合作范围"] is True
    # 出处保留文件名与行号
    assert by_line[2]["出处"] == f"{FILE_NAME}：第2行"


def test_preview_supports_structured_rows(client):
    resp = client.post("/api/tour_dispatch/preview", json={"rows": [
        {"文件行号": 7, "场次编号": "R1", "举办时间": "2026/10/01", "举办场地": "上海大剧院"},
        {"文件行号": 8, "场次编号": "R1", "举办时间": "下月初", "举办场地": "上海大剧院"},
    ]})
    data = resp.json()
    assert data["total"] == 2
    assert data["lines"][0]["举办时间"] == "2026-10-01"
    assert data["lines"][0]["时间合法"] is True
    assert data["lines"][1]["时间合法"] is False
    assert data["lines"][1]["文件行号"] == 8


# ---------- 导入入库与再导入识别 ----------

def test_import_persists_rows_and_keeps_invalid_line(client):
    data = _import(client)
    ids = _ids_by_line(data)
    assert set(ids) == {2, 3, 4, 5}

    listing = client.get("/api/tour_dispatch?size=200").json()
    rows = {r["id"]: r for r in listing["items"]}
    assert rows[ids[2]]["status"] == "待送签"
    assert rows[ids[2]]["场次编号"] == "TOUR-001"
    assert rows[ids[2]]["行程类型"] == "原批准行"
    assert rows[ids[2]]["搭建已开始"] is True
    assert rows[ids[3]]["行程类型"] == "改期行"
    assert rows[ids[3]]["改期行"] is True
    # 非法行入库为「时间待更正」，原行号保留
    bad = rows[ids[4]]
    assert bad["status"] == "时间待更正"
    assert bad["文件行号"] == 4
    assert bad["出处"] == f"{FILE_NAME}：第4行"


def test_reimport_same_file_recognizes_original_application(client):
    first = _import(client)
    first_ids = _ids_by_line(first)
    second = _import(client)
    assert second["created"] == 0
    assert second["recognized"] == 4
    second_ids = _ids_by_line(second)
    assert second_ids == first_ids  # 同一行仍是同一条清册记录

    total = client.get("/api/tour_dispatch?size=200").json()["total"]
    # 4 条种子 + 4 条导入，没有因再导入产生重复
    assert total == 8


def test_reimport_preserves_dispatched_time_and_receiver(client):
    data = _import(client)
    ids = _ids_by_line(data)
    orig_id = ids[2]
    dispatch = client.post(f"/api/tour_dispatch/{orig_id}/dispatch",
                          json={"receiver": "江南演艺合作方"})
    assert dispatch.json()["ok"] is True

    # 再导入同一文件：已签派安排保留原时间与接收方
    again = _import(client)
    line2 = next(l for l in again["lines"] if l["文件行号"] == 2)
    assert line2["导入结果"].startswith("识别原申请")
    assert line2["保留原时间"] == "2026-10-18 19:30"
    assert line2["保留接收方"] == "江南演艺合作方"

    row = client.get(f"/api/tour_dispatch/{orig_id}").json()
    assert row["status"] == "已送签"
    assert row["举办时间"] == "2026-10-18 19:30"
    assert row["接收方"] == "江南演艺合作方"
    assert row["出处"] == f"{FILE_NAME}：第2行"


def test_dispatch_rejects_invalid_time_row(client):
    data = _import(client)
    bad_id = _ids_by_line(data)[4]
    resp = client.post(f"/api/tour_dispatch/{bad_id}/dispatch", json={})
    body = resp.json()
    assert body["ok"] is False
    assert "行号" in body["message"] and "更正" in body["message"]


# ---------- 同场二选一办结：原地 ----------

def test_original_resolution_keeps_both_sources_and_closes_reschedule(client):
    data = _import(client)
    ids = _ids_by_line(data)
    orig_id, resh_id = ids[2], ids[3]
    client.post(f"/api/tour_dispatch/{orig_id}/dispatch", json={"receiver": "江南合作方"})
    client.post(f"/api/tour_dispatch/{resh_id}/dispatch", json={"receiver": "江南合作方"})

    resp = client.post(f"/api/tour_dispatch/{orig_id}/accept",
                      json={"resolution": "original"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert "原地办结" in body["message"]
    assert "继续原场地搭建" in body["message"]

    orig = client.get(f"/api/tour_dispatch/{orig_id}").json()
    resh = client.get(f"/api/tour_dispatch/{resh_id}").json()
    assert orig["status"] == "原地办结"
    assert orig["继续原场地搭建"] is True
    assert "原场" in orig["搭建指引"] and "搭建" in orig["搭建指引"]
    # 两张行程都保留出处
    assert orig["出处"] == f"{FILE_NAME}：第2行"
    assert resh["出处"] == f"{FILE_NAME}：第3行"
    # 未签行保留实际原因和原行号
    assert resh["status"] == "未签"
    assert resh["文件行号"] == 3
    reason = resh["未签原因"]
    assert "第3行" in reason
    assert "只能在一个日期签派" in reason
    assert "原批准行" in reason and "2026-10-18" in reason
    assert "改期安排" in reason or "改期行" in reason

    groups = client.get("/api/tour_dispatch/session-groups").json()["groups"]
    group = next(g for g in groups if g["场次编号"] == "TOUR-001")
    assert group["resolution"] == "original"
    assert group["continue_original_setup"] is True
    assert "继续原场地搭建" in group["搭建决定"]
    assert len(group["unsigned_rows"]) == 1
    assert group["unsigned_rows"][0]["文件行号"] == 3

    # 同场不能在另一个日期再次签派
    again = client.post(f"/api/tour_dispatch/{resh_id}/accept",
                        json={"resolution": "rescheduled"})
    assert again.json()["ok"] is False
    assert "只能在一个日期签派" in again.json()["message"]


# ---------- 同场二选一办结：改期 ----------

def test_rescheduled_resolution_drives_transport_and_unsigned_original(client):
    data = _import(client)
    ids = _ids_by_line(data)
    orig_id, resh_id = ids[2], ids[3]

    resp = client.post(f"/api/tour_dispatch/{resh_id}/accept",
                      json={"resolution": "rescheduled"})
    body = resp.json()
    assert body["ok"] is True
    assert "改期办结" in body["message"]
    assert "运输" in body["message"]

    resh = client.get(f"/api/tour_dispatch/{resh_id}").json()
    orig = client.get(f"/api/tour_dispatch/{orig_id}").json()
    assert resh["status"] == "改期办结"
    assert resh["继续原场地搭建"] is False
    assert "运输" in resh["运输安排"] and "2026-11-08" in resh["运输安排"]
    assert "停止原场地搭建" in resh["搭建指引"]

    assert orig["status"] == "未签"
    assert orig["文件行号"] == 2
    reason = orig["未签原因"]
    assert "第2行" in reason
    assert "原批准行" in reason and "搭建已经开始" in reason
    assert "2026-11-08" in reason and "运输" in reason
    assert orig["出处"] == f"{FILE_NAME}：第2行"

    groups = client.get("/api/tour_dispatch/sessions").json()["groups"]
    group = next(g for g in groups if g["场次编号"] == "TOUR-001")
    assert group["resolution"] == "rescheduled"
    assert group["continue_original_setup"] is False
    assert "运输" in group["搭建决定"]


# ---------- 非法时间更正 ----------

def test_correct_invalid_time_keeps_line_number(client):
    data = _import(client)
    bad_id = _ids_by_line(data)[4]
    resp = client.post(f"/api/tour_dispatch/{bad_id}/correct-time",
                      json={"time": "2026-11-15 14:00"})
    assert resp.json()["ok"] is True
    row = client.get(f"/api/tour_dispatch/{bad_id}").json()
    assert row["举办时间"] == "2026-11-15 14:00"
    assert row["时间合法"] is True
    assert row["status"] == "待送签"
    assert row["文件行号"] == 4  # 原行号不变
    assert row["出处"] == f"{FILE_NAME}：第4行"

    # 更正为非法时间会被拒绝
    bad2 = client.post(f"/api/tour_dispatch/{bad_id}/correct-time",
                       json={"time": "2026-13-40"})
    assert bad2.json()["ok"] is False


def test_generic_action_correct_time_with_remark(client):
    data = _import(client)
    bad_id = _ids_by_line(data)[4]
    resp = client.post(f"/api/tour_dispatch/{bad_id}/actions",
                       json={"action": "更正时间", "remark": "2026-12-01 09:00"})
    body = resp.json()
    assert body["ok"] is True
    assert body["entry"]["举办时间"] == "2026-12-01 09:00"


def test_generic_action_dispatch_and_resolve(client):
    data = _import(client)
    ids = _ids_by_line(data)
    orig_id = ids[2]
    r1 = client.post(f"/api/tour_dispatch/{orig_id}/actions", json={"action": "送签"})
    assert r1.json()["ok"] is True
    assert r1.json()["entry"]["status"] == "已送签"
    r2 = client.post(f"/api/tour_dispatch/{orig_id}/actions",
                     json={"action": "原地办结"})
    assert r2.json()["ok"] is True
    assert r2.json()["entry"]["status"] == "原地办结"


# ---------- 合作交流领用清册场次 ----------

def test_cooperation_sign_requisitions_valid_session(client):
    data = _import(client)
    ids = _ids_by_line(data)
    session_id = ids[3]  # 改期行（合法）

    create = client.post("/api/cooperation", json={"values": {
        "合作方": "江南演艺合作有限公司",
        "合作内容": "非遗巡演改期场次承接协议",
        "签署日期": "2026-12-04",
        "清册场次ID": session_id,
    }})
    assert create.json()["ok"] is True
    coop = create.json()["entry"]
    coop_id = coop["id"]
    assert coop["清册场次ID"] == session_id
    assert FILE_NAME in coop["领用清册场次"]

    sign = client.post(f"/api/cooperation/{coop_id}/actions",
                       json={"action": "签订协议"})
    assert sign.json()["ok"] is True
    assert "领用" in sign.json()["message"]

    tour_row = client.get(f"/api/tour_dispatch/{session_id}").json()
    assert tour_row["领用状态"] == "已领用"
    assert tour_row["领用协议ID"] == coop_id
    assert tour_row["领用协议编号"]  # 回写协议编号

    options = client.get("/api/tour_dispatch/valid-sessions").json()["items"]
    target = next(v for v in options if v["id"] == session_id)
    assert target["可领用"] is False
    assert "领用" in target["领用说明"]


def test_requisition_endpoint_then_sign(client):
    data = _import(client)
    session_id = _ids_by_line(data)[5]  # TOUR-003 合法待送签
    create = client.post("/api/cooperation", json={"values": {
        "合作方": "浙江文旅展演中心", "合作内容": "杭州站巡演协议", "签署日期": "2026-12-04"}})
    coop_id = create.json()["entry"]["id"]

    req = client.post(f"/api/cooperation/{coop_id}/requisition",
                      json={"tour_dispatch_id": session_id})
    assert req.json()["ok"] is True
    coop = client.get(f"/api/cooperation/{coop_id}").json()
    assert coop["清册场次ID"] == session_id

    sign = client.post(f"/api/cooperation/{coop_id}/actions",
                        json={"action": "签订协议"})
    assert sign.json()["ok"] is True


def test_sign_with_invalid_requisition_blocked(client):
    create = client.post("/api/cooperation", json={"values": {
        "合作方": "某公司", "合作内容": "协议", "签署日期": "2026-12-04",
        "清册场次ID": 999999}})
    coop_id = create.json()["entry"]["id"]
    sign = client.post(f"/api/cooperation/{coop_id}/actions",
                       json={"action": "签订协议"})
    assert sign.json()["ok"] is False
    assert "合法场次" in sign.json()["message"]
    # 协议仍为草稿，未被签订
    assert client.get(f"/api/cooperation/{coop_id}").json()["status"] == "草稿"


def test_duplicate_requisition_blocked(client):
    data = _import(client)
    session_id = _ids_by_line(data)[2]
    c1 = client.post("/api/cooperation", json={"values": {
        "合作方": "甲", "合作内容": "协议一", "签署日期": "2026-12-04",
        "清册场次ID": session_id}}).json()["entry"]["id"]
    assert client.post(f"/api/cooperation/{c1}/actions",
                       json={"action": "签订协议"}).json()["ok"] is True

    c2 = client.post("/api/cooperation", json={"values": {
        "合作方": "乙", "合作内容": "协议二", "签署日期": "2026-12-04",
        "清册场次ID": session_id}}).json()["entry"]["id"]
    blocked = client.post(f"/api/cooperation/{c2}/actions",
                          json={"action": "签订协议"})
    assert blocked.json()["ok"] is False
    assert "重复领用" in blocked.json()["message"] or "已被协议" in blocked.json()["message"]


def test_legacy_cooperation_sign_without_session_still_works(client):
    """不带清册引用的普通合作协议保持原有签订流程（回归兼容）。"""
    create = client.post("/api/cooperation", json={"values": {
        "合作方": "苏州文化公司", "合作内容": "苏绣文创合作", "签署日期": "2026-06-01",
        "协议期限": "3年"}})
    coop_id = create.json()["entry"]["id"]
    sign = client.post(f"/api/cooperation/{coop_id}/actions",
                       json={"action": "签订协议"})
    assert sign.json()["ok"] is True
    assert sign.json()["entry"]["status"] == "已确认"


# ---------- 服务层直接调用 ----------

def test_service_parse_and_resolve_flow():
    from app.services.tour_dispatch import TourDispatchService
    svc = TourDispatchService()
    preview = svc.preview_import(file_name="svc.csv", content=ITINERARY_CSV)
    assert preview["duplicate_count"] == 2
    summary = svc.commit_import(file_name="svc.csv", content=ITINERARY_CSV)
    ids = {line["文件行号"]: line["id"] for line in summary["lines"]}
    entry, msg = svc.resolve_entry(ids[3], "rescheduled")
    assert entry["status"] == "改期办结"
    assert "运输" in msg
    groups = svc.list_session_groups()
    group = next(g for g in groups if g["场次编号"] == "TOUR-001")
    assert group["continue_original_setup"] is False
    legal = svc.list_valid_sessions()
    assert any(item["id"] == ids[2] and item["status"] == "未签" and item["可领用"] is False
               for item in legal)

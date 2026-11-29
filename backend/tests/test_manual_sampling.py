"""人工采样工作流测试：空态、人工委托、双来源、复核与回执交接。"""
from __future__ import annotations

import pytest

PERIOD = "2026-11-29 上午"
SEGMENT = "西河"


@pytest.fixture
def flow(store):
    """与 store 同一代模块的 manual_sampling，避免 reload 后引用旧 store。"""
    import app.services.manual_sampling as module
    return module


def two_sources(flow):
    """造出“人工首瓶 + 站点上报”两份合格结果。"""
    commission, _ = flow.register_commission(SEGMENT, "王测", PERIOD)
    flow.accept_commission(commission["id"], accepted_at="2026-11-29 09:20:00")
    manual, _ = flow.deliver_manual_result(
        commission["id"],
        {"pH值": "7.1", "溶解氧": "6.6", "氨氮浓度": "0.42"},
        delivered_at="2026-11-29 09:50:00",
        bottle_no="B-1001",
    )
    flow.set_station_status(4, "在线", at="2026-11-29 09:55:00")
    station_result, _, receipt = flow.submit_station_result(
        4, SEGMENT, PERIOD,
        {"pH值": "7.3", "溶解氧": "6.9", "氨氮浓度": "0.38"},
        delivered_at="2026-11-29 09:55:00",
    )
    return commission, manual, station_result, receipt


def scenario(flow):
    """两份人工瓶 + 站点上报，用于复核与回执交接。"""
    commission, _ = flow.register_commission(SEGMENT, "王测", PERIOD)
    flow.accept_commission(commission["id"], accepted_at="2026-11-29 09:20:00")
    first, _ = flow.deliver_manual_result(
        commission["id"],
        {"pH值": "7.1", "溶解氧": "6.6", "氨氮浓度": "0.42"},
        delivered_at="2026-11-29 09:50:00",
        bottle_no="B-1001",
    )
    spare, _ = flow.deliver_manual_result(
        commission["id"],
        {"pH值": "7.2", "溶解氧": "6.7", "氨氮浓度": "0.40"},
        delivered_at="2026-11-29 09:52:00",
        bottle_no="B-1002",
        bottle_type="备用瓶",
    )
    flow.set_station_status(4, "在线", at="2026-11-29 09:55:00")
    station_result, _, receipt = flow.submit_station_result(
        4, SEGMENT, PERIOD,
        {"pH值": "7.3", "溶解氧": "6.9", "氨氮浓度": "0.38"},
        delivered_at="2026-11-29 09:55:00",
    )
    return commission, first, spare, station_result, receipt


class TestStationAvailability:
    """空态必须区分设备掉线和无站点，覆盖范围外设备不得脱空。"""

    def test_xiahe_is_outage_not_missing(self, store, flow):
        state = flow.station_availability(SEGMENT)
        assert state["状态"] == "设备掉线"
        assert state["空态"] is True
        assert state["可以登记人工采样"] is True
        assert "掉线" in state["空态原因"]

    def test_no_station_segment_is_different(self, store, flow):
        state = flow.station_availability("南河")
        assert state["状态"] == "无站点"
        assert state["空态"] is True
        assert "没有覆盖" in state["空态原因"]

    def test_out_of_coverage_online_device_does_not_clear_outage(self, store, flow):
        east = store.find("monitor_stn", 5)
        assert east["设备状态"] == "在线"
        state = flow.station_availability(SEGMENT)
        assert state["状态"] == "设备掉线"
        assert state["覆盖范围外设备计入"] is False

    def test_station_with_usable_device_is_not_empty(self, store, flow):
        state = flow.station_availability("东河")
        assert state["状态"] == "可用"
        assert state["空态"] is False
        assert state["可以登记人工采样"] is False


class TestManualCommission:
    """人工委托的登记、接单与事后可追溯字段。"""

    def test_register_requires_empty_segment(self, store, flow):
        commission, message = flow.register_commission(SEGMENT, "王测", PERIOD)
        assert commission is not None
        assert commission["现场人"] == "王测"
        assert commission["空态原因"] == "设备掉线"
        assert commission["开始时间"] == ""

        blocked, message = flow.register_commission("东河", "王测", PERIOD)
        assert blocked is None
        assert "无需登记人工采样" in message

    def test_accept_records_real_start_time(self, store, flow):
        commission, _ = flow.register_commission(SEGMENT, "王测", PERIOD)
        accepted, message = flow.accept_commission(
            commission["id"], accepted_at="2026-11-29 09:20:00")
        assert accepted["状态"] == "已接单"
        assert accepted["开始时间"] == "2026-11-29 09:20:00"

    def test_recovery_keeps_start_time_and_records_recovery_at(self, store, flow):
        commission, _ = flow.register_commission(SEGMENT, "王测", PERIOD)
        flow.accept_commission(commission["id"], accepted_at="2026-11-29 09:20:00")
        station, message, affected = flow.set_station_status(
            4, "在线", at="2026-11-29 09:55:00")
        assert station["设备状态"] == "在线"
        assert [row["id"] for row in affected] == [commission["id"]]
        refreshed = store.aux_find("manual_commission", commission["id"])
        assert refreshed["开始时间"] == "2026-11-29 09:20:00"
        assert refreshed["站点恢复时点"] == "2026-11-29 09:55:00"
        assert flow.station_availability(SEGMENT)["状态"] == "可用"

    def test_trace_reports_start_person_and_recovery(self, store, flow):
        commission, _ = flow.register_commission(SEGMENT, "王测", PERIOD)
        flow.accept_commission(commission["id"], accepted_at="2026-11-29 09:20:00")
        flow.set_station_status(4, "在线", at="2026-11-29 09:55:00")
        traced = flow.trace(SEGMENT, PERIOD)
        assert traced["人工委托"]["开始时间"] == "2026-11-29 09:20:00"
        assert traced["人工委托"]["现场人"] == "王测"
        assert traced["站点恢复时点"] == "2026-11-29 09:55:00"


class TestDualSourceSingleFormal:
    """同一河段同一时段只采用一份正式结果，另一份独立留作参考。"""

    def test_only_one_formal_source(self, store, flow):
        commission, manual, station_result, _ = two_sources(flow)
        adopted, message, references = flow.adopt_result(manual["id"])
        assert adopted["采用"] == "正式"
        assert [row["id"] for row in references] == [station_result["id"]]
        assert references[0]["采用"] == "参考"

        blocked, message, _ = flow.adopt_result(station_result["id"])
        assert blocked is None
        assert "不能再改采" in message
        assert store.aux_find("sample_result", station_result["id"])["采用"] == "参考"

    def test_second_result_remains_usable_as_reference(self, store, flow):
        _, manual, station_result, _ = two_sources(flow)
        flow.adopt_result(manual["id"])
        kept = store.aux_find("sample_result", station_result["id"])
        assert kept["采用"] == "参考"
        assert kept["留存方式"] == "独立参考"
        assert kept["pH值"] == "7.3"
        assert kept["溶解氧"] == "6.9"

    def test_consume_commission_writes_site_value_and_flags_choice(self, store, flow):
        commission, manual, _, _ = two_sources(flow)
        entry, message, context = flow.consume_commission(commission["id"])
        assert entry["pH值"] == "7.1"
        assert entry["_source_manual_commission_id"] == commission["id"]
        assert context["待确认来源"] is True
        assert context["可以确认来源"] is True
        assert context["正式来源"] is None

        flow.adopt_result(manual["id"])
        _, _, after = flow.consume_commission(commission["id"])
        assert after["待确认来源"] is False
        assert after["正式来源"]["来源"] == "人工"


class TestStationReceipt:
    """回执区分掉线、覆盖范围外和缺数据，且覆盖范围外不解除空态。"""

    def test_offline_station_receipt_is_rejected(self, store, flow):
        result, message, receipt = flow.submit_station_result(
            4, SEGMENT, PERIOD, {"pH值": "7.2", "溶解氧": "6.5", "氨氮浓度": "0.4"})
        assert result is None
        assert receipt["原因分类"] == "设备掉线"
        assert receipt["回执状态"] == "已退回"
        assert flow.station_availability(SEGMENT)["状态"] == "设备掉线"

    def test_out_of_coverage_receipt_is_rejected(self, store, flow):
        result, message, receipt = flow.submit_station_result(
            5, SEGMENT, PERIOD, {"pH值": "7.2", "溶解氧": "6.5", "氨氮浓度": "0.4"})
        assert result is None
        assert receipt["原因分类"] == "覆盖范围外"
        assert flow.station_availability(SEGMENT)["状态"] == "设备掉线"

    def test_missing_indicator_receipt_is_rejected(self, store, flow):
        flow.set_station_status(4, "在线", at="2026-11-29 09:55:00")
        result, message, receipt = flow.submit_station_result(
            4, SEGMENT, PERIOD, {"pH值": "7.2"})
        assert result is None
        assert receipt["原因分类"] == "数据不完整"


class TestRecheckAndHandover:
    """按正式来源发起复核、沿人工委托出船、备用瓶交接与回执退回交接。"""

    def test_recheck_follows_formal_source_and_manual_commission(self, store, flow):
        commission, first, spare, station_result, receipt = scenario(flow)
        flow.adopt_result(first["id"])

        blocked, message = flow.create_recheck(station_result["id"])
        assert blocked is None
        assert "正式来源" in message

        task, message = flow.create_recheck(first["id"])
        assert task["沿人工委托出船"] is True
        assert task["委托id"] == commission["id"]
        assert task["备用瓶瓶号"] == "B-1002"
        assert task["备用瓶保管人"] == "王测"
        assert task["正式来源"] == "人工"

    def test_assign_recheck_moves_spare_bottle(self, store, flow):
        commission, first, spare, _, _ = scenario(flow)
        flow.adopt_result(first["id"])
        task, _ = flow.create_recheck(first["id"])
        assigned, message = flow.assign_recheck(task["id"], "李接班")
        assert assigned["接手人"] == "李接班"
        assert assigned["备用瓶保管人"] == "李接班"
        assert "李接班" in assigned["备用瓶去向"]

    def test_return_receipt_after_formal_source_keeps_original_records(self, store, flow):
        commission, first, spare, station_result, receipt = scenario(flow)
        flow.adopt_result(first["id"])
        task, _ = flow.create_recheck(first["id"])
        flow.assign_recheck(task["id"], "李接班")

        returned, message, succession = flow.return_station_receipt(
            receipt["id"], reason="站点校验回执数据复核不通过",
            returned_at="2026-11-29 11:00:00")

        assert returned["回执状态"] == "已退回"
        assert succession["正式来源"]["结果id"] == first["id"]
        assert succession["原人工委托"]["状态"] == "已完成"
        assert succession["原人工委托"]["开始时间"] == "2026-11-29 09:20:00"
        assert succession["原人工委托"]["站点恢复时点"] == "2026-11-29 09:55:00"
        assert succession["备用瓶"]["保管人"] == "李接班"
        assert succession["续测工作接手人"] == "李接班"
        assert succession["读数数量"] == 3

        ph_values = {row["pH值"] for row in succession["最初读数"]}
        assert ph_values == {"7.1", "7.2", "7.3"}

    def test_return_receipt_can_name_successor(self, store, flow):
        commission, first, spare, station_result, receipt = scenario(flow)
        flow.adopt_result(first["id"])
        task, _ = flow.create_recheck(first["id"])
        returned, _, succession = flow.return_station_receipt(
            receipt["id"], reason="站点校验退回", successor="赵接班")
        assert task["id"] == succession["复核任务"]["id"]
        assert succession["复核任务"]["接手人"] == "赵接班"
        assert succession["续测工作接手人"] == "赵接班"
        assert store.aux_find("recheck_task", task["id"])["备用瓶保管人"] == "赵接班"

    def test_receipt_returned_before_formal_source_does_not_invent_one(self, store, flow):
        commission, first, spare, station_result, receipt = scenario(flow)
        returned, _, succession = flow.return_station_receipt(
            receipt["id"], reason="站点校验退回")
        assert succession["正式来源"] is None
        assert succession["原人工委托"]["状态"] == "已送检"
        assert succession["读数数量"] == 3


class TestManualSamplingAPI:
    """API 层走完整场景：掉线 → 委托 → 9:55 恢复 → 双来源 → 复核 → 退回。"""

    def test_full_scenario(self, client):
        availability = client.get("/api/biz/manual-sampling/station-availability",
                                  params={"segment": SEGMENT}).json()
        assert availability["状态"] == "设备掉线"

        registered = client.post("/api/biz/manual-sampling/commissions", json={
            "segment": SEGMENT, "period": PERIOD, "site_person": "王测",
        }).json()
        assert registered["ok"] is True
        commission_id = registered["commission"]["id"]

        accepted = client.post(
            f"/api/biz/manual-sampling/commissions/{commission_id}/accept",
            json={"accepted_at": "2026-11-29 09:20:00"}).json()
        assert accepted["ok"] is True

        delivered = client.post(
            f"/api/biz/manual-sampling/commissions/{commission_id}/deliver",
            json={"values": {"pH值": "7.1", "溶解氧": "6.6", "氨氮浓度": "0.42"},
                  "delivered_at": "2026-11-29 09:50:00", "bottle_no": "B-2001"}).json()
        assert delivered["ok"] is True
        manual_id = delivered["result"]["id"]

        recovered = client.post("/api/biz/manual-sampling/stations/4/status",
                                json={"status": "在线", "at": "2026-11-29 09:55:00"}).json()
        assert recovered["ok"] is True
        assert recovered["affected_commissions"][0]["开始时间"] == "2026-11-29 09:20:00"

        consumed_before = client.post(
            f"/api/biz/manual-sampling/commissions/{commission_id}/consume", json={}).json()
        assert consumed_before["ok"] is True
        assert consumed_before["source_confirmation"]["待确认来源"] is False

        station = client.post("/api/biz/manual-sampling/station-results", json={
            "station_id": 4, "segment": SEGMENT, "period": PERIOD,
            "values": {"pH值": "7.3", "溶解氧": "6.9", "氨氮浓度": "0.38"},
            "delivered_at": "2026-11-29 09:55:00",
        }).json()
        assert station["ok"] is True
        assert station["receipt"]["原因分类"] == "设备在线"

        consumed = client.post(
            f"/api/biz/manual-sampling/commissions/{commission_id}/consume", json={}).json()
        assert consumed["ok"] is True
        assert consumed["source_confirmation"]["待确认来源"] is True
        assert consumed["source_confirmation"]["可以确认来源"] is True

        adopted = client.post(
            f"/api/biz/manual-sampling/results/{manual_id}/adopt", json={}).json()
        assert adopted["ok"] is True
        assert adopted["result"]["采用"] == "正式"
        assert len(adopted["references"]) == 1

        task = client.post(
            f"/api/biz/manual-sampling/results/{manual_id}/recheck", json={}).json()
        assert task["ok"] is True
        assert task["recheck"]["沿人工委托出船"] is True

        returned = client.post(
            f"/api/biz/manual-sampling/receipts/{station['receipt']['id']}/return",
            json={"reason": "站点校验回执被退回", "successor": "李接班"}).json()
        assert returned["ok"] is True
        assert returned["succession"]["正式来源"]["结果id"] == manual_id
        assert returned["succession"]["续测工作接手人"] == "李接班"

        traced = client.get("/api/biz/manual-sampling/trace",
                            params={"segment": SEGMENT, "period": PERIOD}).json()
        assert traced["人工委托"]["开始时间"] == "2026-11-29 09:20:00"
        assert traced["人工委托"]["现场人"] == "王测"
        assert traced["站点恢复时点"] == "2026-11-29 09:55:00"
        assert len(traced["样本结果"]) == 2
        assert traced["正式来源"]["来源"] == "人工"

    def test_out_of_coverage_receipt_api(self, client):
        response = client.post("/api/biz/manual-sampling/station-results", json={
            "station_id": 5, "segment": SEGMENT, "period": PERIOD,
            "values": {"pH值": "7.3", "溶解氧": "6.9", "氨氮浓度": "0.38"},
        }).json()
        assert response["ok"] is False
        assert response["receipt"]["原因分类"] == "覆盖范围外"
        state = client.get("/api/biz/manual-sampling/station-availability",
                           params={"segment": SEGMENT}).json()
        assert state["状态"] == "设备掉线"


class TestSuccessionTrail:
    """回执退回后，接班人应能沿原记录确认后续实测责任。"""

    def test_trace_after_return_keeps_two_readings_and_responsibility(self, store, flow):
        commission, first, spare, station_result, receipt = scenario(flow)
        flow.adopt_result(first["id"])
        task, _ = flow.create_recheck(first["id"])
        flow.assign_recheck(task["id"], "李接班")
        flow.return_station_receipt(receipt["id"], reason="站点校验回执被退回")

        traced = flow.trace(SEGMENT, PERIOD)
        assert traced["正式来源"]["来源"] == "人工"
        assert traced["人工委托"]["状态"] == "已完成"
        assert traced["人工委托"]["开始时间"] == "2026-11-29 09:20:00"
        assert traced["人工委托"]["现场人"] == "王测"
        assert traced["站点恢复时点"] == "2026-11-29 09:55:00"
        assert traced["复核任务"]["接手人"] == "李接班"
        assert traced["复核任务"]["备用瓶保管人"] == "李接班"
        # 最初两份读数（人工首瓶 + 站点）都保留，参考结果不被正式来源覆盖。
        by_bottle = {(row["来源"], row["瓶号"]): row for row in traced["样本结果"]}
        formal_reading = by_bottle[("人工", "B-1001")]
        assert formal_reading["pH值"] == "7.1"
        assert formal_reading["采用"] == "正式"
        reference_reading = by_bottle[("站点", "")]
        assert reference_reading["pH值"] == "7.3"
        assert reference_reading["采用"] == "参考"

    def test_successor_can_follow_original_trace(self, store, flow):
        commission, first, spare, station_result, receipt = scenario(flow)
        flow.adopt_result(first["id"])
        task, _ = flow.create_recheck(first["id"])
        returned, _, succession = flow.return_station_receipt(
            receipt["id"], reason="站点校验回执被退回")
        # 没有指定接班人时，沿原复核任务/原委托给出责任链，而不是空白。
        assert succession["复核任务"]["复核编号"] == task["复核编号"]
        assert succession["原人工委托"]["现场人"] == "王测"
        assert succession["后续实测责任"]


class TestReceiptReasonClassification:
    """回执要区分设备掉线、覆盖范围外和无站点三种情况。"""

    def test_no_station_segment_receipt_says_no_station(self, store, flow):
        # 东河站只在东河在线，用它替南河上报时，南河本身没有任何站点。
        result, message, receipt = flow.submit_station_result(
            5, "南河", PERIOD, {"pH值": "7.2", "溶解氧": "6.5", "氨氮浓度": "0.4"})
        assert result is None
        assert receipt["原因分类"] == "无站点"
        assert flow.station_availability("南河")["状态"] == "无站点"

    def test_out_of_coverage_still_says_out_of_coverage(self, store, flow):
        result, _, receipt = flow.submit_station_result(
            5, SEGMENT, PERIOD, {"pH值": "7.2", "溶解氧": "6.5", "氨氮浓度": "0.4"})
        assert receipt["原因分类"] == "覆盖范围外"

    def test_consume_is_idempotent(self, store, flow):
        commission, manual, _, _ = two_sources(flow)
        first, _, _ = flow.consume_commission(commission["id"])
        second, _, _ = flow.consume_commission(commission["id"])
        assert first["id"] == second["id"]
        linked = [
            row for row in store.rows("water_quality")
            if row.get("_source_manual_commission_id") == commission["id"]
        ]
        assert len(linked) == 1

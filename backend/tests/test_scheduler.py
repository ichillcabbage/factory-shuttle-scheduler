"""排程规则引擎单元测试"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.scheduler import (
    _calc_vehicles, _time_to_minutes,
    rule_b_merge_times, rule_c_departure, rule_a_1715,
)


class TestCalcVehicles:
    """车辆数计算"""

    def test_empty(self):
        assert _calc_vehicles(0) == 0

    def test_one_vehicle(self):
        assert _calc_vehicles(20) == 1
        assert _calc_vehicles(48) == 1

    def test_two_vehicles(self):
        assert _calc_vehicles(49) == 1   # 48+1, 1<24 → 不加车，仅1辆
        assert _calc_vehicles(72) == 2   # 48+24 → 2辆
        assert _calc_vehicles(73) == 2   # 48+25 → 2辆

    def test_edge_cases(self):
        """关键边界值"""
        assert _calc_vehicles(72) == 2   # 48+24 → 2辆
        assert _calc_vehicles(75) == 2   # 48+27 → 2辆
        assert _calc_vehicles(96) == 2   # 48+48 → 2辆
        assert _calc_vehicles(120) == 3  # 48+48+24 → 3辆
        assert _calc_vehicles(150) == 3  # 48+48+48+6 → 3辆

    def test_large(self):
        assert _calc_vehicles(200) == 4  # 48+48+48+48+8 → 4辆


class TestTimeMerge:
    """时间合并规则 (规则B)"""

    def test_merge_within_15min(self):
        entries = [
            {"route": "茶园", "off_duty_time": "20:15", "passenger_count": 10, "source_name": "车间A"},
            {"route": "茶园", "off_duty_time": "20:30", "passenger_count": 15, "source_name": "车间B"},
        ]
        merged = rule_b_merge_times(entries)
        assert len(merged) == 1
        assert merged[0]["merged_time"] == "20:30"
        assert merged[0]["total_passengers"] == 25

    def test_no_merge_over_15min(self):
        entries = [
            {"route": "茶园", "off_duty_time": "20:00", "passenger_count": 10, "source_name": "车间A"},
            {"route": "茶园", "off_duty_time": "20:20", "passenger_count": 10, "source_name": "车间B"},
        ]
        merged = rule_b_merge_times(entries)
        assert len(merged) == 2  # 差20分钟，不合并

    def test_different_routes_not_merged(self):
        entries = [
            {"route": "茶园", "off_duty_time": "20:15", "passenger_count": 10, "source_name": "车间A"},
            {"route": "大石坝", "off_duty_time": "20:15", "passenger_count": 10, "source_name": "车间B"},
        ]
        merged = rule_b_merge_times(entries)
        assert len(merged) == 2  # 不同路线

    def test_merge_time_takes_latest(self):
        entries = [
            {"route": "双龙", "off_duty_time": "06:45", "passenger_count": 5, "source_name": "车间A"},
            {"route": "双龙", "off_duty_time": "06:50", "passenger_count": 3, "source_name": "车间B"},
            {"route": "双龙", "off_duty_time": "07:00", "passenger_count": 8, "source_name": "车间C"},
        ]
        merged = rule_b_merge_times(entries)
        # 06:45→06:50: 5min ✓, 06:50→07:00: 10min ✓ → all merge to 07:00
        assert len(merged) == 1
        assert merged[0]["merged_time"] == "07:00"
        assert merged[0]["total_passengers"] == 16


class TestDepartureThreshold:
    """发车门槛 (规则C)"""

    def test_regular_threshold_met(self):
        merged = [{"route": "石坪", "merged_time": "20:00", "total_passengers": 40, "source_names": ["车间A"]}]
        results, alerts = rule_c_departure(merged, "single")
        assert len(results) == 1
        assert results[0]["vehicle_count"] == 1

    def test_regular_threshold_not_met(self):
        merged = [{"route": "石坪", "merged_time": "20:00", "total_passengers": 35, "source_names": ["车间A"]}]
        results, alerts = rule_c_departure(merged, "single")
        assert len(results) == 0  # 不够36人，没兜底 → 不发车
        assert len(alerts) >= 1   # 有告警通知调度员

    def test_night_threshold(self):
        # 夜间 >21:00，门槛降到20人
        merged = [{"route": "木耳", "merged_time": "22:00", "total_passengers": 25, "source_names": ["车间A"]}]
        results, alerts = rule_c_departure(merged, "single")
        assert len(results) == 1

    def test_fallback_merge(self):
        # 茶园 + 大石坝人数不足 → 全球通 兜底
        merged = [
            {"route": "茶园", "merged_time": "20:00", "total_passengers": 10, "source_names": ["车间A"]},
            {"route": "大石坝", "merged_time": "20:00", "total_passengers": 15, "source_names": ["车间B"]},
        ]
        results, alerts = rule_c_departure(merged, "single")
        # 10+15=25, still <36 → still not enough
        assert len(results) == 0
        assert len(alerts) >= 1   # 有兜底告警


class TestTimeToMinutes:
    def test_conversion(self):
        assert _time_to_minutes("17:15") == 1035
        assert _time_to_minutes("00:00") == 0
        assert _time_to_minutes("21:00") == 1260
        assert _time_to_minutes("08:00") == 480

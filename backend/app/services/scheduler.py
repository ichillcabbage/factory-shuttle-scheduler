"""排程规则引擎 — 三层优先级规则实现"""
from datetime import datetime, date
from typing import Optional

from sqlalchemy.orm import Session

from app.config import (
    VEHICLE_CAPACITY, EXTRA_VEHICLE_THRESHOLD,
    ROUTES_1715, ALL_ROUTES, FALLBACK_MERGE, WORKSHOPS,
)
from app.models import Report, Schedule, FixedVehicle1715


def _dedup_join(names: list[str], sep: str = "、") -> str:
    """去重后拼接车间名，避免「总装车间、总装车间」"""
    seen = []
    for n in names:
        if n not in seen:
            seen.append(n)
    return sep.join(seen)


# ============================================================
# 工具函数
# ============================================================
def _time_to_minutes(t: str) -> int:
    """"17:15" → 1035 (分钟数)"""
    parts = t.split(":")
    return int(parts[0]) * 60 + int(parts[1])


def _calc_vehicles(total: int) -> int:
    """根据总人数计算所需车辆数
    规则：单车48人，超48人后每多出≥24人，加1辆
    例：48→1辆, 72→2辆(48+24), 75→2辆(48+27), 120→3辆(48+48+24)
    """
    if total <= 0:
        return 0
    vehicles = 1
    remaining = total - VEHICLE_CAPACITY
    while remaining >= EXTRA_VEHICLE_THRESHOLD:
        vehicles += 1
        remaining -= VEHICLE_CAPACITY
    return vehicles


def _is_holiday(target_date: str) -> bool:
    """判断是否中国法定节假日（库不支持时默认非假日）"""
    try:
        from chinese_calendar import is_holiday
        d = datetime.strptime(target_date, "%Y-%m-%d").date()
        return is_holiday(d)
    except (ImportError, ValueError, NotImplementedError):
        # 库数据未覆盖该年份，默认非节假日（工厂周末照样发车）
        return False


def _group_by_route(entries: list[dict]) -> dict:
    """将上报条目按线路分组，每组内人数求和"""
    groups: dict[str, int] = {}
    for e in entries:
        route = e["route"]
        groups[route] = groups.get(route, 0) + e["passenger_count"]
    return groups


# ============================================================
# 规则A：17:15 固定班次
# ============================================================
def rule_a_1715(db: Session, target_date: str, workshop_entries: list[dict]) -> list[dict]:
    """
    17:15 专属规则
    返回：[{source_name, departure_time, route, vehicle_count, total_passengers, rule_type}, ...]
    """
    results = []
    is_hol = _is_holiday(target_date)

    for route in ROUTES_1715:
        total_vehicles = 0

        # A1. 职能固定基础车
        fixed = db.query(FixedVehicle1715).filter(
            FixedVehicle1715.target_date == target_date,
            FixedVehicle1715.route == route,
        ).first()

        base_vehicle = 0
        if not is_hol:  # 节假日全部取消
            if fixed is None or not fixed.is_cancelled:
                base_vehicle = 1

        total_vehicles += base_vehicle

        # A2. 车间加车（仅看工艺车间 17:15 数据）
        # 筛选同线路的车间上报
        route_passengers = sum(
            e["passenger_count"] for e in workshop_entries
            if e["route"] == route
        )

        extra_vehicles = 0
        if route_passengers >= 20:  # 触发门槛
            extra_vehicles = _calc_vehicles(route_passengers)

        total_vehicles += extra_vehicles

        if total_vehicles > 0:
            results.append({
                "source_name": "数智工厂固定车" if extra_vehicles == 0 else "数智工厂固定车 + 车间加车",
                "departure_time": "17:15",
                "route": route,
                "vehicle_count": total_vehicles,
                "total_passengers": route_passengers,
                "rule_type": "fixed_1715_base" if extra_vehicles == 0 else "fixed_1715_extra",
            })

    return results


# ============================================================
# 规则B：非17:15 时间合并
# ============================================================
def rule_b_merge_times(entries: list[dict], merge_threshold: int = 15) -> list[dict]:
    """
    时间合并：同线路 + 下班时间差≤merge_threshold分钟 → 合并为最晚时间
    输入：[{route, off_duty_time, passenger_count, source_name}, ...]
    返回：[{route, merged_time, total_passengers, source_names}, ...]
    """
    # 按线路分组
    by_route: dict[str, list[dict]] = {}
    for e in entries:
        route = e["route"]
        by_route.setdefault(route, []).append(e)

    merged = []
    for route, items in by_route.items():
        # 按时间排序
        items.sort(key=lambda x: _time_to_minutes(x["off_duty_time"]))

        # 贪心合并：相邻时间差≤15分钟则合并
        groups = []
        current_group = [items[0]]

        for item in items[1:]:
            last_time = _time_to_minutes(current_group[-1]["off_duty_time"])
            this_time = _time_to_minutes(item["off_duty_time"])
            if this_time - last_time <= merge_threshold:
                current_group.append(item)
            else:
                groups.append(current_group)
                current_group = [item]
        groups.append(current_group)

        for g in groups:
            # 取最晚下班时间作为发车时间
            latest = max(g, key=lambda x: _time_to_minutes(x["off_duty_time"]))
            merged.append({
                "route": route,
                "merged_time": latest["off_duty_time"],
                "total_passengers": sum(e["passenger_count"] for e in g),
                "source_names": [e["source_name"] for e in g],
            })

    return merged


# ============================================================
# 规则C：通用发车/加车/兜底
# ============================================================
def rule_c_departure(merged_groups: list[dict], production_mode: str) -> list[dict]:
    """
    对合并后的每组判断发车门槛、计算车辆数、执行兜底

    新增「强制合并」：同线路相邻时段都不足门槛时，
    自动以较晚时间为准合并，凑够门槛就发车。
    """
    results = []
    fallback_pool: dict[str, dict] = {}  # 兜底池：跨线路合并
    forced_merge_alerts = []             # 强制合并告警

    # 按线路分组，同线路内尝试强制合并
    by_route: dict[str, list[dict]] = {}
    for g in merged_groups:
        by_route.setdefault(g["route"], []).append(g)

    for route, groups in by_route.items():
        # 按 时间排序
        groups.sort(key=lambda g: _time_to_minutes(g["merged_time"]))

        # 先判断每组独立是否满足门槛
        i = 0
        while i < len(groups):
            g = groups[i]
            total = g["total_passengers"]
            time_min = _time_to_minutes(g["merged_time"])
            threshold = _get_threshold(time_min, production_mode)

            if total >= threshold:
                vehicles = _calc_vehicles(total)
                results.append({
                    "source_name": _dedup_join(g["source_names"]),
                    "departure_time": g["merged_time"],
                    "route": route,
                    "vehicle_count": vehicles,
                    "total_passengers": total,
                    "rule_type": "merged_normal",
                })
                i += 1
            else:
                # 不足门槛 → 尝试向后一组"伸手"合并
                if i + 1 < len(groups):
                    next_g = groups[i + 1]
                    combined_total = total + next_g["total_passengers"]
                    combined_time = next_g["merged_time"]  # 取较晚时间
                    combined_time_min = _time_to_minutes(combined_time)
                    combined_threshold = _get_threshold(combined_time_min, production_mode)

                    if combined_total >= combined_threshold:
                        # 强制合并成功
                        vehicles = _calc_vehicles(combined_total)
                        results.append({
                            "source_name": _dedup_join(g["source_names"] + next_g["source_names"]),
                            "departure_time": combined_time,
                            "route": route,
                            "vehicle_count": vehicles,
                            "total_passengers": combined_total,
                            "rule_type": "merged_forced",
                        })
                        forced_merge_alerts.append({
                            "level": "info",
                            "message": f"{route}线自动强制合并: {g['merged_time']}({total}人) + {next_g['merged_time']}({next_g['total_passengers']}人)",
                            "detail": f"时间差超过15分钟但凑够{combined_threshold}人门槛，自动以{combined_time}发车。合并车间: {', '.join(g['source_names'] + next_g['source_names'])}"
                        })
                        i += 2  # 跳过两组
                        continue
                    else:
                        # 合并了也不够门槛 → 兜底尝试
                        merged_route = _get_fallback_route(route)
                        if merged_route:
                            pool = fallback_pool.setdefault(merged_route, {
                                "route": merged_route, "departure_time": g["merged_time"],
                                "total_passengers": 0, "source_names": [], "rule_type": "merged_fallback",
                            })
                            pool["total_passengers"] += total
                            if time_min > _time_to_minutes(pool["departure_time"]):
                                pool["departure_time"] = g["merged_time"]
                            pool["source_names"].extend(g["source_names"])
                        i += 1
                else:
                    # 最后一组，没有可以合并的对象 → 兜底
                    merged_route = _get_fallback_route(route)
                    if merged_route:
                        pool = fallback_pool.setdefault(merged_route, {
                            "route": merged_route, "departure_time": g["merged_time"],
                            "total_passengers": 0, "source_names": [], "rule_type": "merged_fallback",
                        })
                        pool["total_passengers"] += total
                        if time_min > _time_to_minutes(pool["departure_time"]):
                            pool["departure_time"] = g["merged_time"]
                        pool["source_names"].extend(g["source_names"])
                    i += 1

    # 处理兜底池：如果目标线路已经发了车，把兜底的人也加进去
    for merged_route, pool in fallback_pool.items():
        # 先找是否已有该线路的排程
        existing = None
        for r in results:
            if r["route"] == merged_route:
                existing = r
                break

        if existing:
            # 并入已有排程
            existing["total_passengers"] += pool["total_passengers"]
            existing["vehicle_count"] = _calc_vehicles(existing["total_passengers"])
            existing["source_name"] = _dedup_join(
                existing["source_name"].split("、") + pool["source_names"]
            )
            if existing["rule_type"] == "merged_normal":
                existing["rule_type"] = "merged_fallback"
            if _time_to_minutes(pool["departure_time"]) > _time_to_minutes(existing["departure_time"]):
                existing["departure_time"] = pool["departure_time"]
        else:
            # 新建兜底排程
            total = pool["total_passengers"]
            time_min = _time_to_minutes(pool["departure_time"])
            threshold = _get_threshold(time_min, production_mode)
            if total >= threshold:
                vehicles = _calc_vehicles(total)
                results.append({
                    "source_name": _dedup_join(pool["source_names"]),
                    "departure_time": pool["departure_time"],
                    "route": merged_route,
                    "vehicle_count": vehicles,
                    "total_passengers": total,
                    "rule_type": "merged_fallback",
                })

    # 收集失败组（强制合并也搞不定的）
    failed_groups = []
    # 已被成功排程的 (source, route) 对
    dispatched_pairs = set()
    for r in results:
        for name in r["source_name"].split("、"):
            dispatched_pairs.add((name, r["route"]))

    for route_key, groups in by_route.items():
        for g in groups:
            # 判断该组每个来源是否在该路线上被排程
            all_dispatched = all(
                (name, route_key) in dispatched_pairs
                for name in g["source_names"]
            )
            if not all_dispatched:
                total = g["total_passengers"]
                time_min = _time_to_minutes(g["merged_time"])
                threshold = _get_threshold(time_min, production_mode)
                fallback = _get_fallback_route(route_key)
                failed_groups.append({
                    "level": "warning",
                    "message": f"{g['merged_time']} 班次人数不足",
                    "detail": (
                        f"{', '.join(g['source_names'])} 共 {total} 人，"
                        f"不满足{threshold}人发车门槛，且无法通过强制合并凑够。"
                        f"{'已尝试兜底到' + fallback if fallback else '无兜底线路'}。"
                        f"请调度员手动决策。"
                    ),
                    "route": route_key,
                })

    return results, forced_merge_alerts + failed_groups


def _get_threshold(time_min: int, production_mode: str) -> int:
    """根据时间和生产模式返回发车门槛"""
    if production_mode == "double":
        return 20
    return 36 if time_min <= 21 * 60 else 20


def _get_fallback_route(route: str) -> str | None:
    """获取兜底合并目标线路"""
    for (r1, r2), target in FALLBACK_MERGE.items():
        if route in (r1, r2):
            return target
    return None


# ============================================================
# 冲突检测
# ============================================================
def _detect_conflicts(entries: list[dict], production_mode: str) -> list[dict]:
    """
    检测同线路时间差>15分钟、各自不足门槛的冲突场景

    返回告警列表，供调度员手动决策
    """
    alerts = []

    # 按线路分组
    by_route: dict[str, list[dict]] = {}
    for e in entries:
        by_route.setdefault(e["route"], []).append(e)

    for route, items in by_route.items():
        if len(items) < 2:
            continue

        # 按时 间排序
        items.sort(key=lambda x: _time_to_minutes(x["off_duty_time"]))

        # 检测相邻时间差 > 15 分钟的切割点
        groups = []
        current = [items[0]]
        for item in items[1:]:
            last_t = _time_to_minutes(current[-1]["off_duty_time"])
            this_t = _time_to_minutes(item["off_duty_time"])
            if this_t - last_t <= 15:
                current.append(item)
            else:
                groups.append(current)
                current = [item]
        groups.append(current)

        if len(groups) < 2:
            continue  # 只有一组，无冲突

        # 判断每组是否满足发车门槛
        for g in groups:
            total = sum(e["passenger_count"] for e in g)
            t = _time_to_minutes(g[-1]["off_duty_time"])
            threshold = 20 if (production_mode == "double" or t > 21 * 60) else 36

            if total < threshold:
                fallback_target = None
                for (r1, r2), target in FALLBACK_MERGE.items():
                    if route in (r1, r2):
                        fallback_target = target
                        break

                alerts.append({
                    "level": "warning",
                    "message": f"{route}线 {g[-1]['off_duty_time']} 班次人数不足",
                    "route": route,
                    "dep_time": g[-1]['off_duty_time'],
                    "detail": (
                        f"{', '.join(e['source_name'] for e in g)} 共 {total} 人，"
                        f"不满足{threshold}人发车门槛。"
                        f"时间差过大无法与其他车间合并。"
                        f"{'已尝试兜底合并到' + fallback_target if fallback_target else '无兜底规则'}。"
                        f"请调度员手动决策：合并到相邻班次 / 取消发车。"
                    )
                })

    return alerts

def run_scheduler(
    db: Session,
    target_date: str,
    shift_type: str,
    production_mode: str = "single",
    merge_threshold: int = 15,
) -> dict:
    """
    执行完整排程流程
    返回：{schedules_created, total_vehicles, total_passengers, alerts, matrix}
    """
    # 1. 收集该日期该班次所有有效上报
    all_reports = db.query(Report).filter(
        Report.target_date == target_date,
        Report.shift_type == shift_type,
        Report.is_active == True,
        Report.confirmed == True,
    ).all()

    # 分离：17:15 vs 非17:15，工艺车间 vs 职能部门
    entries_1715_workshop = []     # 17:15 工艺车间
    entries_non1715 = []           # 非17:15（仅工艺车间）
    entries_1715_functional = []   # 17:15 职能部门

    for r in all_reports:
        entry = {
            "source_type": r.source_type,
            "source_name": r.source_name,
            "route": r.route,
            "off_duty_time": r.off_duty_time,
            "passenger_count": r.passenger_count,
        }
        if r.off_duty_time == "17:15" and r.route in ROUTES_1715:
            # 17:15 + 固定线路 → 走规则A
            if r.source_type == "workshop":
                entries_1715_workshop.append(entry)
            else:
                entries_1715_functional.append(entry)
        else:
            # 非17:15 / 17:15但不在固定线路 → 走规则B+C
            if r.source_type == "workshop":
                entries_non1715.append(entry)

    # 2. 执行规则
    all_results = []

    # 规则A：17:15 固定班次 — 始终生成（不依赖上报数据）
    all_results.extend(rule_a_1715(db, target_date, entries_1715_workshop))

    # 规则B + C：非17:15 数据
    forced_merge_alerts = []
    if entries_non1715:
        merged = rule_b_merge_times(entries_non1715, merge_threshold)
        c_results, c_alerts = rule_c_departure(merged, production_mode)
        all_results.extend(c_results)
        forced_merge_alerts.extend(c_alerts)

    # 3. 清除旧排程结果，写入新结果
    db.query(Schedule).filter(
        Schedule.target_date == target_date,
        Schedule.shift_type == shift_type,
        Schedule.is_manual_override == False,
    ).delete()

    for r in all_results:
        db.add(Schedule(
            target_date=target_date,
            shift_type=shift_type,
            source_name=r["source_name"],
            departure_time=r["departure_time"],
            route=r["route"],
            vehicle_count=r["vehicle_count"],
            total_passengers=r["total_passengers"],
            rule_type=r["rule_type"],
            production_mode=production_mode,
            status="auto_generated",
        ))

    db.commit()

    # 3.5 告警汇总
    alerts = forced_merge_alerts  # 含强制合并提醒 + 真正无法排程的告警

    # 4. 构建返回结果
    total_vehicles = sum(r["vehicle_count"] for r in all_results)
    total_passengers = sum(r["total_passengers"] for r in all_results)

    return {
        "target_date": target_date,
        "shift_type": shift_type,
        "schedules_created": len(all_results),
        "total_vehicles": total_vehicles,
        "total_passengers": total_passengers,
        "alerts": alerts,
        "results": all_results,
    }


def preview_for_workshop(
    db: Session,
    target_date: str,
    shift_type: str,
    production_mode: str,
    new_entries: list[dict],
    source_name: str,
) -> dict:
    """
    预览：临时合并新数据到现有数据，但不保存
    返回：预览结果 + 其他车间已上报数据（方便车间主管了解全貌）
    """
    # 获取已有上报（排除该车间该班次该日的数据）
    existing = db.query(Report).filter(
        Report.target_date == target_date,
        Report.shift_type == shift_type,
        Report.is_active == True,
        Report.confirmed == True,
        ~((Report.source_name == source_name) & (Report.shift_type == shift_type)),
    ).all()

    # 汇总其他车间已上报数据（按线路分组）
    other_submissions: dict[str, list[dict]] = {}
    for r in existing:
        if r.route not in other_submissions:
            other_submissions[r.route] = []
        other_submissions[r.route].append({
            "source_name": r.source_name,
            "passenger_count": r.passenger_count,
            "off_duty_time": r.off_duty_time,
        })

    # 本次上报按线路汇总
    my_summary: dict[str, int] = {}
    for e in new_entries:
        my_summary[e["route"]] = my_summary.get(e["route"], 0) + e["passenger_count"]

    # 构建合并后的数据集合用于预览排程
    all_entries = []
    for r in existing:
        all_entries.append({
            "source_type": r.source_type,
            "source_name": r.source_name,
            "route": r.route,
            "off_duty_time": r.off_duty_time,
            "passenger_count": r.passenger_count,
        })
    for e in new_entries:
        all_entries.append({
            "source_type": e["source_type"],
            "source_name": e["source_name"],
            "route": e["route"],
            "off_duty_time": e["off_duty_time"],
            "passenger_count": e["passenger_count"],
        })

    # 模拟排程
    entries_1715_w = [e for e in all_entries if e["off_duty_time"] == "17:15" and e["source_type"] == "workshop"]
    entries_1715_f = [e for e in all_entries if e["off_duty_time"] == "17:15" and e["source_type"] == "functional"]
    entries_non = [e for e in all_entries if e["off_duty_time"] != "17:15" and e["source_type"] == "workshop"]

    results = []
    results.extend(rule_a_1715(db, target_date, entries_1715_w))
    if entries_non:
        merged = rule_b_merge_times(entries_non)
        c_results, _ = rule_c_departure(merged, production_mode)
        results.extend(c_results)

    # 按线路合并：本次 + 其他人 → 总人数（去重：同线路只保留一条）
    route_summary = []
    seen_routes = set()
    for route in set(list(my_summary.keys()) + list(other_submissions.keys())):
        if route in seen_routes:
            continue
        seen_routes.add(route)
        mine = my_summary.get(route, 0)
        others_list = other_submissions.get(route, [])
        others = sum(s["passenger_count"] for s in others_list)
        # 去重来源名称
        other_sources = list(set(s["source_name"] for s in others_list))
        route_summary.append({
            "route": route,
            "my_count": mine,
            "others_count": others,
            "total_after": mine + others,
            "other_sources": other_sources,
        })

    return {
        "target_date": target_date,
        "shift_type": shift_type,
        "preview": True,
        "estimated_trips": len(results),
        "estimated_vehicles": sum(r["vehicle_count"] for r in results),
        "route_summary": route_summary,       # 新增：按线路汇总
        "results": results,
    }

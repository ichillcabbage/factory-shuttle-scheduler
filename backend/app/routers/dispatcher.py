"""调度员管理路由"""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.auth import require_role
from app.database import get_db
from app.models import User, FixedVehicle1715, Schedule, Report, ScheduleLog, ScheduleLock, ProductionModeConfig
from app.schemas import FixedVehicleResponse, FixedVehicleUpdate, AlertItem, ManualScheduleRequest, ProductionModeSet
from app.services.scheduler import run_scheduler

router = APIRouter(prefix="/api/dispatcher", tags=["调度员"])


# ============================================================
# 仪表盘
# ============================================================
@router.get("/dashboard")
def dashboard(
    date: str = Query(None),
    shift: str = Query(None),
    user: User = Depends(require_role("dispatcher")),
    db: Session = Depends(get_db),
):
    """调度仪表盘汇总（可按班次过滤）"""
    target = date or datetime.now().strftime("%Y-%m-%d")

    pending_query = db.query(Report).filter(
        Report.target_date == target,
        Report.is_active == True,
        Report.confirmed == False,
    )
    if shift:
        pending_query = pending_query.filter(Report.shift_type == shift)
    pending = pending_query.count()

    sched_query = db.query(Schedule).filter(Schedule.target_date == target)
    if shift:
        sched_query = sched_query.filter(Schedule.shift_type == shift)
    total_schedules = sched_query.count()

    veh_query = db.query(Schedule).filter(Schedule.target_date == target)
    if shift:
        veh_query = veh_query.filter(Schedule.shift_type == shift)
    total_vehicles = veh_query.all()
    vehicles = sum(s.vehicle_count for s in total_vehicles)

    # 告警
    alerts = []
    # 检查运力不足（按班次过滤）
    cap_query = db.query(Schedule).filter(Schedule.target_date == target)
    if shift:
        cap_query = cap_query.filter(Schedule.shift_type == shift)
    for s in cap_query.all():
        if s.total_passengers > s.vehicle_count * 48:
            alerts.append(AlertItem(
                level="warning",
                message=f"[{s.shift_type}] {s.route}线 {s.departure_time} 运力可能不足",
                detail=f"{s.total_passengers}人 / {s.vehicle_count}车"
            ))

    # 检查各 shift 的排程冲突告警（按班次过滤）
    from app.services.scheduler import _detect_conflicts
    shift_list = [shift] if shift else ["夜班下班", "白班下班"]
    for st in shift_list:
        reports = db.query(Report).filter(
            Report.target_date == target,
            Report.shift_type == st,
            Report.is_active == True,
            Report.confirmed == True,
            Report.off_duty_time != "17:15",
            Report.source_type == "workshop",
        ).all()
        if reports:
            entries = [{"route": r.route, "off_duty_time": r.off_duty_time,
                        "passenger_count": r.passenger_count, "source_name": r.source_name}
                       for r in reports]
            conflict_alerts = _detect_conflicts(entries, "single")
            for ca in conflict_alerts:
                alerts.append(AlertItem(
                    level=ca["level"],
                    message=f"[{st}] {ca['message']}",
                    detail=ca.get("detail", ""),
                    route=ca.get("route", ""),
                    dep_time=ca.get("dep_time", ""),
                ))

    return {
        "date": target,
        "pending_reports": pending,
        "total_schedules": total_schedules,
        "total_vehicles": vehicles,
        "alerts": alerts,
    }


# ============================================================
# 查看所有上报
# ============================================================
@router.get("/reports")
def get_all_reports(
    date: str = Query(None),
    shift: str = Query(None),
    user: User = Depends(require_role("dispatcher")),
    db: Session = Depends(get_db),
):
    """查看所有上报记录"""
    query = db.query(Report).filter(Report.is_active == True)
    if date:
        query = query.filter(Report.target_date == date)
    if shift:
        query = query.filter(Report.shift_type == shift)

    reports = query.order_by(Report.source_name, Report.route).all()
    return [
        {
            "id": r.id,
            "source_type": r.source_type,
            "source_name": r.source_name,
            "shift_type": r.shift_type,
            "route": r.route,
            "off_duty_time": r.off_duty_time,
            "passenger_count": r.passenger_count,
            "target_date": r.target_date,
            "confirmed": r.confirmed,
            "submitted_at": r.submitted_at,
        }
        for r in reports
    ]


@router.delete("/reports/{report_id}")
def delete_report(
    report_id: int,
    user: User = Depends(require_role("dispatcher")),
    db: Session = Depends(get_db),
):
    """调度员删除指定上报记录（删除后自动重算排程）"""
    r = db.query(Report).filter(Report.id == report_id).first()
    if not r:
        raise HTTPException(status_code=404, detail="上报记录不存在")
    target_date, shift_type = r.target_date, r.shift_type
    db.delete(r)
    db.add(ScheduleLog(
        action="delete_report",
        description=f"调度员删除上报: {r.target_date} {r.shift_type} {r.source_name} {r.route} ({r.passenger_count}人)",
        triggered_by=user.id,
    ))
    # 如果没有锁定，重算排程以同步删除结果
    lock = db.query(ScheduleLock).filter(
        ScheduleLock.target_date == target_date,
        ScheduleLock.shift_type == shift_type,
        ScheduleLock.is_locked == True,
    ).first()
    if not lock:
        run_scheduler(db, target_date, shift_type, "single")
    db.commit()
    return {"message": f"已删除 {r.source_name} 的 {r.route} 线上报记录，排程已同步更新"}


@router.delete("/reports")
def clear_all_reports(
    date: str = Query(...),
    shift: str = Query(...),
    user: User = Depends(require_role("dispatcher")),
    db: Session = Depends(get_db),
):
    """调度员批量清除某日某班次的所有上报（清除后自动重算排程）"""
    deleted = db.query(Report).filter(
        Report.target_date == date,
        Report.shift_type == shift,
        Report.is_active == True,
    ).delete()
    db.add(ScheduleLog(
        action="clear_reports",
        description=f"调度员批量清除上报: {date} {shift}（共 {deleted} 条）",
        triggered_by=user.id,
    ))
    # 如果没有锁定，重算排程以同步删除结果
    lock = db.query(ScheduleLock).filter(
        ScheduleLock.target_date == date,
        ScheduleLock.shift_type == shift,
        ScheduleLock.is_locked == True,
    ).first()
    if not lock:
        run_scheduler(db, date, shift, "single")
    db.commit()
    return {"message": f"已清除 {date} {shift} 的 {deleted} 条上报记录，排程已同步更新"}


# ============================================================
# 手动运行排程
# ============================================================
@router.post("/schedule/run")
def manual_run(
    date: str = Query(...),
    shift: str = Query(...),
    mode: str = Query("single"),
    merge_minutes: int = Query(15, ge=5, le=120, description="可合并时间范围（分钟）"),
    user: User = Depends(require_role("dispatcher")),
    db: Session = Depends(get_db),
):
    """调度员手动触发排程（可设置合并时间范围）"""
    result = run_scheduler(db, date, shift, mode, merge_threshold=merge_minutes)

    # 记录日志
    db.add(ScheduleLog(
        action="manual_run",
        description=f"调度员手动触发排程: {date} {shift}",
        triggered_by=user.id,
    ))
    db.commit()

    return result


# ============================================================
# 手动创建排程
# ============================================================
@router.post("/schedule-manual")
def create_manual_schedule(
    body: ManualScheduleRequest,
    user: User = Depends(require_role("dispatcher")),
    db: Session = Depends(get_db),
):
    """调度员手动创建/覆盖排程（不依赖车间主管上报）"""
    # 检查是否已有相同排程
    existing = db.query(Schedule).filter(
        Schedule.target_date == body.target_date,
        Schedule.shift_type == body.shift_type,
        Schedule.source_name == body.source_name,
        Schedule.departure_time == body.departure_time,
        Schedule.route == body.route,
    ).first()

    if existing:
        existing.vehicle_count = body.vehicle_count
        existing.total_passengers = body.total_passengers
        existing.rule_type = "manual"
        existing.is_manual_override = True
        existing.adjusted_by = user.id
        existing.status = "manual"
        msg = f"已更新排程: {body.target_date} {body.shift_type} {body.route} {body.departure_time}"
        s = existing
    else:
        s = Schedule(
            target_date=body.target_date,
            shift_type=body.shift_type,
            source_name=body.source_name,
            departure_time=body.departure_time,
            route=body.route,
            vehicle_count=body.vehicle_count,
            total_passengers=body.total_passengers,
            rule_type="manual",
            production_mode="single",
            is_manual_override=True,
            adjusted_by=user.id,
            status="manual",
        )
        db.add(s)
        msg = f"手动创建排程: {body.target_date} {body.shift_type} {body.route} {body.departure_time}"

    db.add(ScheduleLog(
        action="manual_create",
        description=msg,
        triggered_by=user.id,
    ))
    db.commit()
    db.refresh(s)

    return {
        "message": msg,
        "schedule": {
            "id": s.id,
            "target_date": s.target_date,
            "shift_type": s.shift_type,
            "source_name": s.source_name,
            "departure_time": s.departure_time,
            "route": s.route,
            "vehicle_count": s.vehicle_count,
            "total_passengers": s.total_passengers,
            "rule_type": s.rule_type,
        }
    }


# ============================================================
# 告警操作：强制合并 / 取消
# ============================================================
@router.post("/force-merge")
def force_merge(
    date: str = Query(...),
    shift: str = Query(...),
    route: str = Query(...),
    from_time: str = Query(...),
    to_time: str = Query(...),
    user: User = Depends(require_role("dispatcher")),
    db: Session = Depends(get_db),
):
    """调度员手动合并：将某线路某时间的上报合并到另一时间"""
    # 找到该线路该时间的上报
    reports = db.query(Report).filter(
        Report.target_date == date,
        Report.shift_type == shift,
        Report.route == route,
        Report.off_duty_time == from_time,
        Report.is_active == True,
    ).all()

    if not reports:
        raise HTTPException(status_code=404, detail=f"未找到 {date} {shift} {route} {from_time} 的上报")

    count = 0
    for r in reports:
        r.off_duty_time = to_time
        count += 1

    db.add(ScheduleLog(
        action="force_merge",
        description=f"调度员手动合并: {date} {shift} {route} 线 {from_time} → {to_time}（{count} 条上报）",
        triggered_by=user.id,
    ))
    db.commit()

    # 重新运行排程
    result = run_scheduler(db, date, shift, reports[0].production_mode)
    return {"message": f"已将 {route} 线 {from_time} 的 {count} 条上报合并到 {to_time}，排程已重算", "result": result}


@router.post("/cancel-route")
def cancel_route(
    date: str = Query(...),
    shift: str = Query(...),
    route: str = Query(...),
    dep_time: str = Query(...),
    user: User = Depends(require_role("dispatcher")),
    db: Session = Depends(get_db),
):
    """调度员取消某线路某时间的发车（清除上报并删除排程）"""
    # 清除上报
    rpt_deleted = db.query(Report).filter(
        Report.target_date == date,
        Report.shift_type == shift,
        Report.route == route,
        Report.off_duty_time == dep_time,
        Report.is_active == True,
    ).delete()

    # 删除排程
    sch_deleted = db.query(Schedule).filter(
        Schedule.target_date == date,
        Schedule.shift_type == shift,
        Schedule.route == route,
        Schedule.departure_time == dep_time,
    ).delete()

    db.add(ScheduleLog(
        action="cancel_route",
        description=f"调度员取消发车: {date} {shift} {route} 线 {dep_time}（清除 {rpt_deleted} 条上报，{sch_deleted} 条排程）",
        triggered_by=user.id,
    ))
    db.commit()

    return {"message": f"已取消 {route} 线 {dep_time} 的发车（清除 {rpt_deleted} 条上报 + {sch_deleted} 条排程）"}


# ============================================================
# 排程锁定 / 清除
# ============================================================
@router.post("/schedule-lock")
def lock_schedule(
    date: str = Query(...),
    shift: str = Query(...),
    user: User = Depends(require_role("dispatcher")),
    db: Session = Depends(get_db),
):
    """锁定排程：清除所有排程并阻止车间上报触发重算"""
    # 删除所有排程
    deleted = db.query(Schedule).filter(
        Schedule.target_date == date,
        Schedule.shift_type == shift,
    ).delete()

    # 创建或更新锁
    existing_lock = db.query(ScheduleLock).filter(
        ScheduleLock.target_date == date,
        ScheduleLock.shift_type == shift,
    ).first()
    if existing_lock:
        existing_lock.is_locked = True
        existing_lock.locked_by = user.id
        existing_lock.locked_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    else:
        db.add(ScheduleLock(
            target_date=date,
            shift_type=shift,
            is_locked=True,
            locked_by=user.id,
        ))

    db.add(ScheduleLog(
        action="lock_schedule",
        description=f"调度员锁定排程: {date} {shift}（已清除 {deleted} 条排程，车间上报不再触发重算）",
        triggered_by=user.id,
    ))
    db.commit()

    return {"message": f"已锁定 {date} {shift}，清除了 {deleted} 条排程"}


@router.delete("/schedule-lock")
def unlock_schedule(
    date: str = Query(...),
    shift: str = Query(...),
    user: User = Depends(require_role("dispatcher")),
    db: Session = Depends(get_db),
):
    """解锁排程：恢复车间上报自动触发重算"""
    db.query(ScheduleLock).filter(
        ScheduleLock.target_date == date,
        ScheduleLock.shift_type == shift,
    ).delete()

    db.add(ScheduleLog(
        action="unlock_schedule",
        description=f"调度员解锁排程: {date} {shift}",
        triggered_by=user.id,
    ))
    db.commit()

    return {"message": f"已解锁 {date} {shift}，车间上报恢复正常"}


@router.get("/schedule-lock")
def check_lock(
    date: str = Query(...),
    shift: str = Query(...),
    user: User = Depends(require_role("dispatcher")),
    db: Session = Depends(get_db),
):
    """检查排程是否已锁定"""
    lock = db.query(ScheduleLock).filter(
        ScheduleLock.target_date == date,
        ScheduleLock.shift_type == shift,
        ScheduleLock.is_locked == True,
    ).first()
    return {"is_locked": lock is not None, "locked_by": lock.locked_by if lock else None, "locked_at": lock.locked_at if lock else None}


@router.delete("/schedules")
def clear_all_schedules(
    date: str = Query(...),
    shift: str = Query(...),
    user: User = Depends(require_role("dispatcher")),
    db: Session = Depends(get_db),
):
    """清除指定日期+班次的所有排程（不解锁）"""
    deleted = db.query(Schedule).filter(
        Schedule.target_date == date,
        Schedule.shift_type == shift,
    ).delete()

    db.add(ScheduleLog(
        action="clear_schedules",
        description=f"调度员手动清除排程: {date} {shift}（共 {deleted} 条）",
        triggered_by=user.id,
    ))
    db.commit()

    return {"message": f"已清除 {deleted} 条排程"}


# ============================================================
# 手动调整排程
# ============================================================
@router.put("/schedules/{schedule_id}")
def adjust_schedule(
    schedule_id: int,
    vehicle_count: int = Query(None),
    departure_time: str = Query(None),
    user: User = Depends(require_role("dispatcher")),
    db: Session = Depends(get_db),
):
    """手动微调排程结果"""
    s = db.query(Schedule).filter(Schedule.id == schedule_id).first()
    if not s:
        raise HTTPException(status_code=404, detail="排程记录不存在")

    if vehicle_count is not None:
        s.vehicle_count = vehicle_count
    if departure_time is not None:
        s.departure_time = departure_time

    s.is_manual_override = True
    s.adjusted_by = user.id
    s.status = "manual_adjusted"

    db.add(ScheduleLog(
        action="manual_adjust",
        description=f"手动调整排程 #{schedule_id}",
        triggered_by=user.id,
    ))
    db.commit()

    return {"message": "调整成功"}


# ============================================================
# 固定车管理
# ============================================================
@router.get("/fixed-vehicles")
def get_fixed_vehicles(
    start: str = Query(None),
    end: str = Query(None),
    user: User = Depends(require_role("dispatcher")),
    db: Session = Depends(get_db),
):
    """查看固定车配置（默认近30天）"""
    if not start:
        start = datetime.now().strftime("%Y-%m-%d")
    if not end:
        from datetime import timedelta
        end_date = datetime.now() + timedelta(days=30)
        end = end_date.strftime("%Y-%m-%d")

    records = db.query(FixedVehicle1715).filter(
        FixedVehicle1715.target_date >= start,
        FixedVehicle1715.target_date <= end,
    ).order_by(FixedVehicle1715.target_date, FixedVehicle1715.route).all()

    return [FixedVehicleResponse.model_validate(r) for r in records]


@router.put("/fixed-vehicles/{record_id}")
def update_fixed_vehicle(
    record_id: int,
    body: FixedVehicleUpdate,
    user: User = Depends(require_role("dispatcher")),
    db: Session = Depends(get_db),
):
    """手动取消/恢复固定车"""
    record = db.query(FixedVehicle1715).filter(FixedVehicle1715.id == record_id).first()
    if not record:
        raise HTTPException(status_code=404, detail="固定车记录不存在")

    record.is_cancelled = body.is_cancelled
    record.reason = body.reason
    record.cancelled_by = user.id
    record.cancelled_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    db.add(ScheduleLog(
        action="cancel_fixed" if body.is_cancelled else "restore_fixed",
        description=f"{'取消' if body.is_cancelled else '恢复'}固定车: {record.target_date} {record.route}",
        triggered_by=user.id,
    ))
    db.commit()

    return {"message": "操作成功"}


# ============================================================
# 告警
# ============================================================
@router.get("/submission-status")
def submission_status(
    date: str = Query(None),
    shift: str = Query(None),
    user: User = Depends(require_role("dispatcher")),
    db: Session = Depends(get_db),
):
    """查看各车间上报完成情况（谁报了、谁没报）"""
    target = date or datetime.now().strftime("%Y-%m-%d")
    shift_filter = shift or "夜班下班"

    # 获取已上报的车间
    submitted = db.query(Report.source_name).filter(
        Report.target_date == target,
        Report.shift_type == shift_filter,
        Report.is_active == True,
        Report.confirmed == True,
        Report.source_type == "workshop",
    ).distinct().all()
    submitted_names = set(s[0] for s in submitted)

    # 全部工艺车间
    from app.config import WORKSHOPS
    status_list = []
    for ws in WORKSHOPS:
        status_list.append({
            "workshop": ws,
            "submitted": ws in submitted_names,
        })

    submitted_count = sum(1 for s in status_list if s["submitted"])
    return {
        "date": target,
        "shift": shift_filter,
        "total": len(WORKSHOPS),
        "submitted": submitted_count,
        "missing": len(WORKSHOPS) - submitted_count,
        "workshops": status_list,
    }


@router.get("/alerts")
def get_alerts(
    date: str = Query(None),
    user: User = Depends(require_role("dispatcher")),
    db: Session = Depends(get_db),
):
    """查看当前告警列表"""
    target = date or datetime.now().strftime("%Y-%m-%d")
    alerts = []

    # 未确认的上报
    unconfirmed = db.query(Report).filter(
        Report.target_date == target,
        Report.confirmed == False,
        Report.is_active == True,
    ).count()
    if unconfirmed > 0:
        alerts.append(AlertItem(
            level="warning",
            message=f"{unconfirmed} 条上报未确认",
            detail=""
        ))

    return {"date": target, "alerts": alerts}


# ============================================================
# 生产模式配置（调度员统一设置，车间主管默认使用）
# ============================================================
@router.get("/production-mode")
def get_production_mode(
    date: str = Query(...),
    user: User = Depends(require_role("dispatcher")),
    db: Session = Depends(get_db),
):
    """查询某日的生产模式配置"""
    config = db.query(ProductionModeConfig).filter(
        ProductionModeConfig.target_date == date,
    ).first()
    return {
        "date": date,
        "mode": config.mode if config else "single",
        "is_set": config is not None,
    }


@router.put("/production-mode")
def set_production_mode(
    body: ProductionModeSet,
    user: User = Depends(require_role("dispatcher")),
    db: Session = Depends(get_db),
):
    """调度员设置某日的生产模式（车间主管将默认使用此模式）"""
    config = db.query(ProductionModeConfig).filter(
        ProductionModeConfig.target_date == body.target_date,
    ).first()
    if config:
        config.mode = body.mode
        config.set_by = user.id
        config.set_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    else:
        config = ProductionModeConfig(
            target_date=body.target_date,
            mode=body.mode,
            set_by=user.id,
        )
        db.add(config)

    db.add(ScheduleLog(
        action="set_production_mode",
        description=f"调度员设置生产模式: {body.target_date} → {body.mode}",
        triggered_by=user.id,
    ))
    db.commit()
    return {"message": f"已设置 {body.target_date} 生产模式为 {'单班' if body.mode == 'single' else '双班'}"}

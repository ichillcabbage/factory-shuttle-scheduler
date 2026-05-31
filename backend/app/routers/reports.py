"""车间主管/职能部门上报路由"""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.auth import require_auth, require_role
from app.database import get_db
from app.models import Report, User, ScheduleLog, ScheduleLock, ProductionModeConfig
from app.schemas import ReportSubmitRequest, ReportResponse, RouteEntry, ScheduleMatrixResponse
from app.services.scheduler import run_scheduler, preview_for_workshop

router = APIRouter(prefix="/api/reports", tags=["上报"])


def _upsert_report(db: Session, user: User, route_entry, body: ReportSubmitRequest):
    """插入或更新单条上报记录（同一日期+班次+下班时间+线路唯一，覆盖旧数据）"""
    existing = db.query(Report).filter(
        Report.source_type == ("workshop" if user.role == "workshop_admin" else "functional"),
        Report.source_name == (user.workshop or user.full_name),
        Report.shift_type == body.shift_type,
        Report.route == route_entry.route,
        Report.target_date == body.target_date,
        Report.off_duty_time == body.off_duty_time,
    ).first()

    if existing:
        existing.passenger_count = route_entry.passenger_count
        existing.off_duty_time = body.off_duty_time
        existing.production_mode = body.production_mode
        existing.submitted_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        existing.notes = body.notes
        existing.confirmed = True
    else:
        db.add(Report(
            source_type="workshop" if user.role == "workshop_admin" else "functional",
            source_name=user.workshop or user.full_name,
            shift_type=body.shift_type,
            route=route_entry.route,
            off_duty_time=body.off_duty_time,
            passenger_count=route_entry.passenger_count,
            target_date=body.target_date,
            production_mode=body.production_mode,
            submitted_by=user.id,
            confirmed=True,
            notes=body.notes,
        ))


@router.get("/mine")
def get_my_reports(
    date: str = None,
    shift: str = None,
    user: User = Depends(require_role("workshop_admin", "functional_contact")),
    db: Session = Depends(get_db),
):
    """查看我的当前上报（返回所有线路的人数）"""
    query = db.query(Report).filter(
        Report.submitted_by == user.id,
        Report.is_active == True,
    )
    if date:
        query = query.filter(Report.target_date == date)
    if shift:
        query = query.filter(Report.shift_type == shift)

    reports = query.order_by(Report.route).all()
    return [ReportResponse.model_validate(r) for r in reports]


@router.post("/preview")
def preview_submit(
    body: ReportSubmitRequest,
    user: User = Depends(require_role("workshop_admin", "functional_contact")),
    db: Session = Depends(get_db),
):
    """预计算：提交前预览该车间需求对排程的影响（不保存）"""
    source_name = user.workshop or user.full_name
    source_type = "workshop" if user.role == "workshop_admin" else "functional"

    # 构建临时数据（带 off_duty_time）
    temp_entries = []
    for r in body.routes:
        if r.passenger_count > 0:
            temp_entries.append({
                "source_type": source_type,
                "source_name": source_name,
                "route": r.route,
                "off_duty_time": body.off_duty_time,
                "passenger_count": r.passenger_count,
            })

    # 获取已有上报 + 新数据合并预览
    # 排除该车间同一日期+班次+下班时间的旧数据（因为新数据会覆盖）
    result = preview_for_workshop(
        db=db,
        target_date=body.target_date,
        shift_type=body.shift_type,
        off_duty_time=body.off_duty_time,
        production_mode=body.production_mode,
        new_entries=temp_entries,
        source_name=source_name,
    )

    return result


@router.post("/submit")
def submit_reports(
    body: ReportSubmitRequest,
    user: User = Depends(require_role("workshop_admin", "functional_contact")),
    db: Session = Depends(get_db),
):
    """确认提交：批量写入所有线路人数，触发全量重算"""
    source_name = user.workshop or user.full_name

    # 批量写入
    for route_entry in body.routes:
        _upsert_report(db, user, route_entry, body)

    db.commit()

    # 检查是否被锁定
    is_locked = db.query(ScheduleLock).filter(
        ScheduleLock.target_date == body.target_date,
        ScheduleLock.shift_type == body.shift_type,
        ScheduleLock.is_locked == True,
    ).first()

    if is_locked:
        route_list = [r.route for r in body.routes if r.passenger_count > 0]
        db.add(ScheduleLog(
            action="submit_blocked",
            description=f"{source_name} 尝试提交 {body.target_date} {body.shift_type} 的上报（{', '.join(route_list)}），但排程已锁定，未触发重算",
            triggered_by=user.id,
        ))
        db.commit()
        return {
            "message": f"上报成功（{source_name} 已更新 {len(route_list)} 条线路数据），但排程已被调度员锁定，请联系调度员",
            "schedule_result": None,
        }

    # 触发实时重算
    result = run_scheduler(
        db=db,
        target_date=body.target_date,
        shift_type=body.shift_type,
        production_mode=body.production_mode,
    )

    # 记录变动日志
    route_list = [r.route for r in body.routes if r.passenger_count > 0]
    log_desc = f"{source_name} 更新了 {body.target_date} {body.shift_type} 的下班信息：{', '.join(route_list)} 等 {len(route_list)} 条线路 → 排程已重算（{result.get('schedules_created', 0)} 条排程，{result.get('total_vehicles', 0)} 辆车）"
    db.add(ScheduleLog(
        action="submit_trigger",
        description=log_desc,
        triggered_by=user.id,
        metadata_json=str({"target_date": body.target_date, "shift_type": body.shift_type, "source_name": source_name, "schedules_created": result.get("schedules_created", 0), "total_vehicles": result.get("total_vehicles", 0)})
    ))
    db.commit()

    return {
        "message": f"上报成功，{source_name} 已更新 {len(route_list)} 条线路数据",
        "schedule_result": result,
    }


@router.delete("/mine")
def delete_my_reports(
    date: str = Query(...),
    shift: str = Query(...),
    off_duty_time: str | None = Query(None),
    user: User = Depends(require_role("workshop_admin", "functional_contact")),
    db: Session = Depends(get_db),
):
    """车间主管批量删除自己的上报（某日期+班次+可选下班时间）"""
    source_name = user.workshop or user.full_name
    source_type = "workshop" if user.role == "workshop_admin" else "functional"
    query = db.query(Report).filter(
        Report.source_type == source_type,
        Report.source_name == source_name,
        Report.target_date == date,
        Report.shift_type == shift,
    )
    # 如果指定了下班时间，则只删除对应批次的记录
    if off_duty_time:
        query = query.filter(Report.off_duty_time == off_duty_time)
    deleted = query.delete()
    desc_suffix = f" {off_duty_time}" if off_duty_time else ""
    db.add(ScheduleLog(
        action="delete_my_reports",
        description=f"{source_name} 删除了 {date} {shift}{desc_suffix} 的 {deleted} 条上报",
        triggered_by=user.id,
    ))
    # 如果没有锁定，触发排程重算
    lock = db.query(ScheduleLock).filter(
        ScheduleLock.target_date == date,
        ScheduleLock.shift_type == shift,
        ScheduleLock.is_locked == True,
    ).first()
    if not lock:
        from app.services.scheduler import run_scheduler
        run_scheduler(db, date, shift, "single")
    db.commit()
    return {"message": f"已删除 {source_name} 在 {date} {shift}{desc_suffix} 的 {deleted} 条上报记录"}


@router.get("/history")
def get_report_history(
    date: str = None,
    user: User = Depends(require_role("workshop_admin", "functional_contact", "dispatcher")),
    db: Session = Depends(get_db),
):
    """查看上报历史记录"""
    query = db.query(Report).filter(Report.is_active == True)
    if date:
        query = query.filter(Report.target_date == date)
    if user.role in ("workshop_admin", "functional_contact"):
        query = query.filter(Report.submitted_by == user.id)

    reports = query.order_by(Report.submitted_at.desc()).limit(200).all()
    return [ReportResponse.model_validate(r) for r in reports]


@router.get("/breakdown")
def get_breakdown(
    date: str = Query(...),
    shift: str = Query(None),
    route: str = Query(None),
    user: User = Depends(require_role("dispatcher", "workshop_admin", "functional_contact")),
    db: Session = Depends(get_db),
):
    """查询某日某班次的车间上报明细（用于车辆详情弹窗）"""
    query = db.query(Report).filter(
        Report.target_date == date,
        Report.is_active == True,
        Report.confirmed == True,
    )
    if shift:
        query = query.filter(Report.shift_type == shift)
    if route:
        query = query.filter(Report.route == route)

    reports = query.order_by(Report.source_name, Report.route).all()

    # 按车间+路线分组汇总
    by_route: dict[str, list[dict]] = {}
    for r in reports:
        key = r.route
        if key not in by_route:
            by_route[key] = []
        by_route[key].append({
            "source_name": r.source_name,
            "passenger_count": r.passenger_count,
            "off_duty_time": r.off_duty_time,
        })

    return {
        "date": date,
        "shift_type": shift,
        "breakdown": by_route,
    }


@router.get("/production-mode")
def get_default_production_mode(
    date: str = Query(...),
    user: User = Depends(require_role("workshop_admin", "functional_contact", "dispatcher")),
    db: Session = Depends(get_db),
):
    """车间主管查询某日的默认生产模式（由调度员设置）"""
    config = db.query(ProductionModeConfig).filter(
        ProductionModeConfig.target_date == date,
    ).first()
    return {
        "date": date,
        "mode": config.mode if config else "single",
        "is_set": config is not None,
    }

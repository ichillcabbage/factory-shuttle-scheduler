"""员工查看路由（只读，免登录）"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models import Schedule, User, ScheduleLog, FixedVehicle1715
from app.config import ALL_ROUTES, ROUTES_1715
from app.services.scheduler import _is_holiday as _holiday_check

router = APIRouter(prefix="/api/employee", tags=["员工"])


@router.get("/timetable")
def get_timetable(
    date: str = Query(...),
    shift: str = Query(None),
    route: str = Query(None),
    user: User = Depends(get_current_user),  # 可选登录
    db: Session = Depends(get_db),
):
    """员工查看班车时刻表（无需登录）"""
    query = db.query(Schedule).filter(Schedule.target_date == date)
    if shift:
        query = query.filter(Schedule.shift_type == shift)
        # 夜班不展示17:15固定车
        if shift != "白班下班":
            query = query.filter(Schedule.departure_time != "17:15")
    if route:
        query = query.filter(Schedule.route == route)

    schedules = query.order_by(Schedule.departure_time, Schedule.route).all()

    # 构建已有排程路线集合（用于去重：不重复添加已在调度器生成的17:15车）
    existing_routes = set()
    timetable = []
    for s in schedules:
        existing_routes.add((s.departure_time, s.route))
        timetable.append({
            "departure_time": s.departure_time,
            "route": s.route,
            "vehicle_count": s.vehicle_count,
            "total_passengers": s.total_passengers,
            "source_name": s.source_name,
        })

    # 注入 17:15 固定车（始终显示，除非节假日或被调度员取消）
    is_hol = _holiday_check(date)
    if not is_hol and (not shift or shift == "白班下班"):  # 17:15 属于白班下班
        for route in ROUTES_1715:
            key = ("17:15", route)
            if key not in existing_routes:
                # 检查是否被取消
                fixed = db.query(FixedVehicle1715).filter(
                    FixedVehicle1715.target_date == date,
                    FixedVehicle1715.route == route,
                ).first()
                if fixed is None or not fixed.is_cancelled:
                    timetable.append({
                        "departure_time": "17:15",
                        "route": route,
                        "vehicle_count": 1,
                        "total_passengers": 0,
                        "source_name": "数智工厂固定车",
                    })

    # 按发车时间排序
    timetable.sort(key=lambda x: x["departure_time"])

    return {
        "date": date,
        "routes": ALL_ROUTES,
        "timetable": timetable,
    }


@router.get("/changes")
def get_recent_changes(
    date: str = Query(None),
    limit: int = Query(10, ge=1, le=50),
    db: Session = Depends(get_db),
):
    """查看最近的排程变动信息（无需登录）"""
    query = db.query(ScheduleLog).filter(
        ScheduleLog.action.in_(["submit_trigger", "manual_create", "manual_adjust"])
    )
    if date:
        # 按 created_at 日期筛选（ScheduleLog 的 created_at 格式是 "YYYY-MM-DD HH:MM:SS"）
        query = query.filter(ScheduleLog.created_at >= f"{date} 00:00:00")
        query = query.filter(ScheduleLog.created_at <= f"{date} 23:59:59")

    logs = query.order_by(ScheduleLog.created_at.desc()).limit(limit).all()

    return {
        "changes": [
            {
                "id": log.id,
                "action": log.action,
                "description": log.description,
                "created_at": log.created_at,
            }
            for log in logs
        ]
    }

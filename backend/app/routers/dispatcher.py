"""
调度员管理路由 — 项目中最复杂、端点最多的文件
=====================================================
【这是什么文件？】
这个文件定义了调度员专属的所有 API 端点（URL 接口）。
前端调度员页面的每个操作，最终都是调用这里的某个端点。

【文件结构（按功能分组）】
  1. 仪表盘        — GET  /dashboard          （首页数据汇总）
  2. 上报管理      — GET/DELETE /reports      （查看/删除车间上报）
  3. 排程运行      — POST /schedule/run        （触发排程引擎）
  4. 手动排程      — POST /schedule-manual     （手动创建排程）
  5. 告警操作      — POST /force-merge, /cancel-route
  6. 排程锁定      — POST/DELETE /schedule-lock
  7. 固定车管理    — GET/PUT /fixed-vehicles
  8. 生产模式      — GET/PUT /production-mode  （单班/双班设置）
  9. 日志管理      — GET/DELETE /schedule-logs

【FastAPI 核心概念速览】
  - @router.get/post/put/delete("/path")  — 定义端点
  - Depends(require_role("dispatcher"))   — 权限校验（自动拦截非调度员）
  - Depends(get_db)                       — 获取数据库会话（用完自动关闭）
  - Query(...)                            — URL 查询参数（如 ?date=2026-06-01）
  - HTTPException(404)                    — 返回 HTTP 错误响应
  - Pydantic Body model                   — JSON 请求体的自动校验

【通用模式：删除上报 → 重算排程】
  任何删除上报的操作，都会检查该日期+班次是否被锁定：
    if not lock:  → 自动重算排程（保持数据一致）
    if lock:      → 只删除，不重算（调度员已手动接管）

【通用模式：操作日志】
  每个修改操作都调用 db.add(ScheduleLog(...)) 记录日志。
  这让所有变动都可追溯，同时在员工端展示"变动通知"。
"""

from datetime import datetime

# FastAPI 核心组件
#   APIRouter: 路由分组器（所有端点挂在 router 下）
#   Depends:   依赖注入（自动调用函数获取参数）
#   HTTPException: 抛出 HTTP 错误（如 404 Not Found）
#   Query:     定义 URL 查询参数（?key=value）
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

# require_role: 角色权限校验函数
# 例：Depends(require_role("dispatcher")) → 自动检查当前用户是否是调度员
from app.auth import require_role

# get_db: FastAPI 的依赖注入函数，提供数据库会话
# 流程：请求进来 → 创建数据库连接 → 处理 → 自动关闭连接
from app.database import get_db

# 数据库模型（对应 8 张表）
from app.models import (
    User, FixedVehicle1715, Schedule, Report,
    ScheduleLog, ScheduleLock, ProductionModeConfig,
)

# Pydantic 校验模型（定义请求/响应的"数据形状"）
from app.schemas import (
    FixedVehicleResponse, FixedVehicleUpdate, AlertItem,
    ManualScheduleRequest, ProductionModeSet,
    ProductionModeBatchSet, ReportBatchDelete,
)

# 排程引擎核心函数
from app.services.scheduler import run_scheduler

# 创建路由分组器
# prefix="/api/dispatcher" → 所有端点 URL 都以 /api/dispatcher 开头
# tags=["调度员"]          → 在 Swagger 文档中归为一组
router = APIRouter(prefix="/api/dispatcher", tags=["调度员"])


# =============================================================================
# 一、仪表盘 — 调度员首页的数据汇总
# =============================================================================
@router.get("/dashboard")
def dashboard(
    date: str = Query(None),                        # 日期筛选（可选）
    shift: str = Query(None),                       # 班次筛选（可选，用于区分白/夜班）
    user: User = Depends(require_role("dispatcher")), # 权限：只有调度员能访问
    db: Session = Depends(get_db),                  # 数据库会话（自动注入）
):
    """
    调度仪表盘汇总 — 四个统计数字 + 告警列表。

    返回给前端的数据用于顶部的四个统计卡片：
      - pending_reports : 待确认上报数
      - total_schedules : 已生成排程数
      - total_vehicles  : 需要的车辆总数
      - alerts          : 运力不足 / 冲突告警
    """
    # 如果没传日期参数，默认用今天
    target = date or datetime.now().strftime("%Y-%m-%d")

    # ─── 统计1：待确认上报数 ───
    # confirmed == False 表示车间主管提交了但没二次确认
    pending_query = db.query(Report).filter(
        Report.target_date == target,
        Report.is_active == True,
        Report.confirmed == False,
    )
    if shift:
        pending_query = pending_query.filter(Report.shift_type == shift)
    pending = pending_query.count()  # .count() 生成 SELECT COUNT(*) SQL

    # ─── 统计2：已生成排程数 ───
    sched_query = db.query(Schedule).filter(Schedule.target_date == target)
    if shift:
        sched_query = sched_query.filter(Schedule.shift_type == shift)
    total_schedules = sched_query.count()

    # ─── 统计3：总车辆数 ───
    # 注意：这里要先把数据取出来（.all()），再在 Python 里求和。
    # 因为 vehicle_count 分散在多条记录中，不能直接用 SQL SUM（需要聚合查询）。
    veh_query = db.query(Schedule).filter(Schedule.target_date == target)
    if shift:
        veh_query = veh_query.filter(Schedule.shift_type == shift)
    total_vehicles = veh_query.all()
    vehicles = sum(s.vehicle_count for s in total_vehicles)

    # ─── 告警检测1：运力不足 ───
    # 如果某条排程的人数 > 车辆数*48（即超载），标记为运力不足告警
    alerts = []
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

    # ─── 告警检测2：排程冲突 ───
    # 调用 scheduler.py 的 _detect_conflicts 函数，检测
    # "同线路、时间差>15分钟、各自不足门槛"的冲突场景
    from app.services.scheduler import _detect_conflicts
    shift_list = [shift] if shift else ["夜班下班", "白班下班"]
    for st in shift_list:
        reports = db.query(Report).filter(
            Report.target_date == target,
            Report.shift_type == st,
            Report.is_active == True,
            Report.confirmed == True,
            Report.off_duty_time != "17:15",        # 17:15走规则A，不需要冲突检测
            Report.source_type == "workshop",       # 只看工艺车间
        ).all()
        if reports:
            # 把 ORM 对象转成 scheduler 需要的字典格式
            entries = [
                {"route": r.route, "off_duty_time": r.off_duty_time,
                 "passenger_count": r.passenger_count, "source_name": r.source_name}
                for r in reports
            ]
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


# =============================================================================
# 二、上报管理 — 查看/删除上报
# =============================================================================

@router.get("/reports")
def get_all_reports(
    date: str = Query(None),
    shift: str = Query(None),
    user: User = Depends(require_role("dispatcher")),
    db: Session = Depends(get_db),
):
    """
    查看所有车间的上报记录。

    【与 /api/reports/mine 的区别】
    - /api/reports/mine : 车间主管只能看自己车间的
    - /api/dispatcher/reports : 调度员可以看到所有车间的
    """
    # 所有查询都基于"有效"上报（未被软删除）
    query = db.query(Report).filter(Report.is_active == True)
    if date:
        query = query.filter(Report.target_date == date)
    if shift:
        query = query.filter(Report.shift_type == shift)

    # 按车间名、线路名排序（前端矩阵展示用）
    reports = query.order_by(Report.source_name, Report.route).all()

    # 手动构建返回字典（不用 Pydantic model_validate，因为要控制返回字段）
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


# ⚠️ 注意：/reports/batch 必须在 /reports/{report_id} 之前定义！
# FastAPI 按定义顺序匹配路由。如果 /reports/{report_id} 先定义，
# 那么 /reports/batch 会被当成 report_id="batch"，类型校验失败。
@router.delete("/reports/batch")
def batch_delete_reports(
    dates: str = Query(..., description="逗号分隔的日期列表"),
    shifts: str = Query(..., description="逗号分隔的班次列表"),
    user: User = Depends(require_role("dispatcher")),
    db: Session = Depends(get_db),
):
    """
    批量删除多天×多班次的上报 — 跨日期一键清除。

    【为什么用查询参数而不是 JSON body？】
    HTTP DELETE 规范中，body 可能被中间代理丢弃。
    GET/DELETE 的参数应该放 URL 查询字符串中，更可靠。

    【URL 示例】
    DELETE /api/dispatcher/reports/batch?dates=2026-06-01,2026-06-02&shifts=白班下班,夜班下班
    """
    # 解析逗号分隔的参数
    dates_list = [d.strip() for d in dates.split(",")]
    shifts_list = [s.strip() for s in shifts.split(",")]

    total_deleted = 0
    affected_dates = set()  # 记录哪些 (日期,班次) 组合被影响了

    # 双重循环：每个日期 × 每个班次
    for date in dates_list:
        for shift in shifts_list:
            deleted = db.query(Report).filter(
                Report.target_date == date,
                Report.shift_type == shift,
                Report.is_active == True,
            ).delete()  # .delete() 直接执行 DELETE SQL，返回删除行数
            if deleted > 0:
                total_deleted += deleted
                affected_dates.add(f"{date}|{shift}")

    # 记录操作日志
    db.add(ScheduleLog(
        action="batch_delete_reports",
        description=f"调度员批量删除上报: {dates_list} × {shifts_list}（共 {total_deleted} 条）",
        triggered_by=user.id,
    ))

    # 对每个受影响的日期+班次，如果没有锁定就重算排程
    for ds in affected_dates:
        d, s = ds.split("|")
        lock = db.query(ScheduleLock).filter(
            ScheduleLock.target_date == d,
            ScheduleLock.shift_type == s,
            ScheduleLock.is_locked == True,
        ).first()
        if not lock:
            run_scheduler(db, d, s, "single")

    db.commit()
    return {
        "message": f"已批量删除 {total_deleted} 条上报记录（涉及 {len(affected_dates)} 个日期班次），排程已同步更新",
        "deleted": total_deleted,
    }


@router.delete("/reports/{report_id}")
def delete_report(
    report_id: int,      # 路径参数：/reports/123 → report_id=123
    user: User = Depends(require_role("dispatcher")),
    db: Session = Depends(get_db),
):
    """
    删除单条上报记录（删除后自动重算排程）。

    【流程】
    ① 查出这条上报 → ② 删掉 → ③ 记日志 → ④ 查是否锁定
    → ⑤ 没锁就重算排程 → ⑥ 提交事务
    """
    r = db.query(Report).filter(Report.id == report_id).first()
    if not r:
        raise HTTPException(status_code=404, detail="上报记录不存在")

    # 记住日期和班次（删完后 r 对象就没有这些属性了）
    target_date, shift_type = r.target_date, r.shift_type

    # 软删除（.delete() 是真正的 SQL DELETE，直接硬删）
    db.delete(r)

    # 记录日志
    db.add(ScheduleLog(
        action="delete_report",
        description=f"调度员删除上报: {r.target_date} {r.shift_type} {r.source_name} {r.route} ({r.passenger_count}人)",
        triggered_by=user.id,
    ))

    # 检查锁定状态：如果没锁，重算排程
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
    date: str = Query(...),     # ... 表示必填参数
    shift: str = Query(...),
    user: User = Depends(require_role("dispatcher")),
    db: Session = Depends(get_db),
):
    """
    清除某个日期+班次的全部上报（比 batch_delete 轻量，只针对单日单班次）。

    【与 batch_delete 的区别】
    - 本端点：单日单班次，URL简单
    - batch_delete：多日多班次，适合批量操作
    """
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

    # 同样的锁检查+重算模式
    lock = db.query(ScheduleLock).filter(
        ScheduleLock.target_date == date,
        ScheduleLock.shift_type == shift,
        ScheduleLock.is_locked == True,
    ).first()
    if not lock:
        run_scheduler(db, date, shift, "single")

    db.commit()
    return {"message": f"已清除 {date} {shift} 的 {deleted} 条上报记录，排程已同步更新"}


# =============================================================================
# 三、排程运行 — 触 发排程引擎
# =============================================================================

@router.post("/schedule/run")
def manual_run(
    date: str = Query(...),
    shift: str = Query(...),
    mode: str = Query("single"),
    # ge=5, le=120 表示合法值范围是 5~120 分钟
    merge_minutes: int = Query(15, ge=5, le=120, description="可合并时间范围（分钟）"),
    user: User = Depends(require_role("dispatcher")),
    db: Session = Depends(get_db),
):
    """
    手动触发排程引擎 — 调度员点击"运行自动排程"按钮时调用。

    【参数 merge_minutes】
    控制规则B的时间合并范围。默认 15 分钟。
    调度员可以调大（如 30 分钟）让更多相近时间的上报合并，
    也可以调小（如 5 分钟）保持更精确的发车时间。
    """
    # 调用核心引擎
    result = run_scheduler(db, date, shift, mode, merge_threshold=merge_minutes)

    db.add(ScheduleLog(
        action="manual_run",
        description=f"调度员手动触发排程: {date} {shift}",
        triggered_by=user.id,
    ))
    db.commit()

    return result


# =============================================================================
# 四、手动排程 — 调度员绕过上报直接创建排程
# =============================================================================

@router.post("/schedule-manual")
def create_manual_schedule(
    body: ManualScheduleRequest,  # JSON body 自动校验
    user: User = Depends(require_role("dispatcher")),
    db: Session = Depends(get_db),
):
    """
    调度员手动创建排程 — 不依赖车间上报，直接指定全部参数。

    【Upsert 逻辑】
    如果 (日期, 班次, 车间, 时间, 线路) 完全相同 → 更新已有排程
    否则 → 创建新排程
    这样避免重复创建相同的排程条目。
    """
    # 检查是否已存在（精确匹配 5 个字段）
    existing = db.query(Schedule).filter(
        Schedule.target_date == body.target_date,
        Schedule.shift_type == body.shift_type,
        Schedule.source_name == body.source_name,
        Schedule.departure_time == body.departure_time,
        Schedule.route == body.route,
    ).first()

    if existing:
        # 情况A：已存在 → 更新
        existing.vehicle_count = body.vehicle_count
        existing.total_passengers = body.total_passengers
        existing.rule_type = "manual"
        existing.is_manual_override = True     # 标记手动创建，自动排程不会覆盖
        existing.adjusted_by = user.id
        existing.status = "manual"
        msg = f"已更新排程: {body.target_date} {body.shift_type} {body.route} {body.departure_time}"
        s = existing
    else:
        # 情况B：不存在 → 创建新记录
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
            is_manual_override=True,           # 关键：标记为手动，避免被自动排程覆盖
            adjusted_by=user.id,
            status="manual",
        )
        db.add(s)                               # 加入数据库会话
        msg = f"手动创建排程: {body.target_date} {body.shift_type} {body.route} {body.departure_time}"

    db.add(ScheduleLog(
        action="manual_create",
        description=msg,
        triggered_by=user.id,
    ))
    db.commit()
    db.refresh(s)  # 刷新对象，获取数据库生成的 id 等字段

    return {
        "message": msg,
        "schedule": {
            "id": s.id, "target_date": s.target_date, "shift_type": s.shift_type,
            "source_name": s.source_name, "departure_time": s.departure_time,
            "route": s.route, "vehicle_count": s.vehicle_count,
            "total_passengers": s.total_passengers, "rule_type": s.rule_type,
        }
    }


# =============================================================================
# 五、告警操作 — 强制合并 / 取消发车
# =============================================================================

@router.post("/force-merge")
def force_merge(
    date: str = Query(...), shift: str = Query(...),
    route: str = Query(...),
    from_time: str = Query(...),  # 从哪个时间
    to_time: str = Query(...),    # 合并到哪个时间
    user: User = Depends(require_role("dispatcher")),
    db: Session = Depends(get_db),
):
    """
    强制合并：将某线路某时间的全部上报改到另一个发车时间。

    【使用场景】
    告警提示"茶园线 18:30 只有 10 人，不足 36 人门槛"，
    调度员决定把这些人和 18:00 的合并一起发车。
    → 调用本端点，from_time="18:30", to_time="18:00"
    """
    reports = db.query(Report).filter(
        Report.target_date == date,
        Report.shift_type == shift,
        Report.route == route,
        Report.off_duty_time == from_time,
        Report.is_active == True,
    ).all()

    if not reports:
        raise HTTPException(status_code=404, detail=f"未找到 {date} {shift} {route} {from_time} 的上报")

    # 逐个修改下班时间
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

    # 修改上报后重新运行排程
    result = run_scheduler(db, date, shift, reports[0].production_mode)
    return {
        "message": f"已将 {route} 线 {from_time} 的 {count} 条上报合并到 {to_time}，排程已重算",
        "result": result,
    }


@router.post("/cancel-route")
def cancel_route(
    date: str = Query(...), shift: str = Query(...),
    route: str = Query(...), dep_time: str = Query(...),
    user: User = Depends(require_role("dispatcher")),
    db: Session = Depends(get_db),
):
    """
    取消发车：删除该线路该时间的所有上报和排程。

    【与 force_merge 的区别】
    - force_merge：把人合并到另一班车（人还会被运走）
    - cancel_route：直接取消发车（人没车了，调度员需另外安排）
    """
    # 删上报
    rpt_deleted = db.query(Report).filter(
        Report.target_date == date,
        Report.shift_type == shift,
        Report.route == route,
        Report.off_duty_time == dep_time,
        Report.is_active == True,
    ).delete()

    # 删排程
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


# =============================================================================
# 六、排程锁定 — 阻止车间上报触发自动重算
# =============================================================================

@router.post("/schedule-lock")
def lock_schedule(
    date: str = Query(...), shift: str = Query(...),
    user: User = Depends(require_role("dispatcher")),
    db: Session = Depends(get_db),
):
    """
    锁定排程 — 清空排程 + 阻止车间上报触发重算。

    【典型流程】
    调度员手动调好了排程 → 锁定 → 车间主管再提交/删除上报都不影响排程。
    调度员自己手动解锁后才能恢复自动排程。
    """
    # 清除该日期+班次的所有排程
    deleted = db.query(Schedule).filter(
        Schedule.target_date == date,
        Schedule.shift_type == shift,
    ).delete()

    # Upsert 锁定记录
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
            target_date=date, shift_type=shift,
            is_locked=True, locked_by=user.id,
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
    date: str = Query(...), shift: str = Query(...),
    user: User = Depends(require_role("dispatcher")),
    db: Session = Depends(get_db),
):
    """解锁排程：删除锁记录，车间上报恢复正常触发重算"""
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
    date: str = Query(...), shift: str = Query(...),
    user: User = Depends(require_role("dispatcher")),
    db: Session = Depends(get_db),
):
    """查询某日期+班次的锁定状态（前端用这个接口控制按钮显示）"""
    lock = db.query(ScheduleLock).filter(
        ScheduleLock.target_date == date,
        ScheduleLock.shift_type == shift,
        ScheduleLock.is_locked == True,
    ).first()
    return {
        "is_locked": lock is not None,
        "locked_by": lock.locked_by if lock else None,
        "locked_at": lock.locked_at if lock else None,
    }


@router.delete("/schedules")
def clear_all_schedules(
    date: str = Query(...), shift: str = Query(...),
    user: User = Depends(require_role("dispatcher")),
    db: Session = Depends(get_db),
):
    """
    清除排程（不解锁）— 与 lock 的区别：只清排程，不阻止后续自动重算。

    【使用场景】
    调度员想清空排程让系统重新自动生成，但不需要锁定。
    """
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


# =============================================================================
# 七、手动微调排程 — 修改已有排程的车辆数/时间
# =============================================================================

@router.put("/schedules/{schedule_id}")
def adjust_schedule(
    schedule_id: int,
    vehicle_count: int = Query(None),     # None=不修改该字段
    departure_time: str = Query(None),
    user: User = Depends(require_role("dispatcher")),
    db: Session = Depends(get_db),
):
    """微调某条排程（改车辆数或发车时间）"""
    s = db.query(Schedule).filter(Schedule.id == schedule_id).first()
    if not s:
        raise HTTPException(status_code=404, detail="排程记录不存在")

    if vehicle_count is not None:
        s.vehicle_count = vehicle_count
    if departure_time is not None:
        s.departure_time = departure_time

    s.is_manual_override = True    # 标记为手动调整过
    s.adjusted_by = user.id
    s.status = "manual_adjusted"

    db.add(ScheduleLog(
        action="manual_adjust",
        description=f"手动调整排程 #{schedule_id}",
        triggered_by=user.id,
    ))
    db.commit()

    return {"message": "调整成功"}


# =============================================================================
# 八、固定车管理 — 17:15 固定车的取消/恢复
# =============================================================================

@router.get("/fixed-vehicles")
def get_fixed_vehicles(
    start: str = Query(None), end: str = Query(None),
    user: User = Depends(require_role("dispatcher")),
    db: Session = Depends(get_db),
):
    """
    查询固定车配置 — 返回日期范围内的所有固定车记录。

    默认查询范围：今天 ~ 今天+30天。
    前端用这些数据渲染"路线×日期"矩阵视图。
    """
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

    # model_validate 把 ORM 对象转成 Pydantic 响应模型
    return [FixedVehicleResponse.model_validate(r) for r in records]


@router.put("/fixed-vehicles/{record_id}")
def update_fixed_vehicle(
    record_id: int,
    body: FixedVehicleUpdate,
    user: User = Depends(require_role("dispatcher")),
    db: Session = Depends(get_db),
):
    """取消或恢复某日某线路的固定车"""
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


# =============================================================================
# 九、车间上报状态 — 谁报了、谁没报
# =============================================================================

@router.get("/submission-status")
def submission_status(
    date: str = Query(None), shift: str = Query(None),
    user: User = Depends(require_role("dispatcher")),
    db: Session = Depends(get_db),
):
    """
    查看各车间上报完成情况。

    【返回示例】
    total=6, submitted=4, missing=2
    workshops: [{workshop:"总装车间", submitted:true}, ...]

    前端用这个数据显示"4/6 车间已上报"和未上报车间列表。
    """
    target = date or datetime.now().strftime("%Y-%m-%d")
    shift_filter = shift or "夜班下班"

    # 查哪些车间已经报了（distinct 去重）
    submitted = db.query(Report.source_name).filter(
        Report.target_date == target,
        Report.shift_type == shift_filter,
        Report.is_active == True,
        Report.confirmed == True,
        Report.source_type == "workshop",
    ).distinct().all()
    submitted_names = set(s[0] for s in submitted)

    # 对比全部工艺车间列表，判断谁报了谁没报
    from app.config import WORKSHOPS
    status_list = []
    for ws in WORKSHOPS:
        status_list.append({"workshop": ws, "submitted": ws in submitted_names})

    submitted_count = sum(1 for s in status_list if s["submitted"])
    return {
        "date": target,
        "shift": shift_filter,
        "total": len(WORKSHOPS),
        "submitted": submitted_count,
        "missing": len(WORKSHOPS) - submitted_count,
        "workshops": status_list,
    }


# =============================================================================
# 十、生产模式配置 — 单班/双班管理
# =============================================================================

@router.get("/production-mode")
def get_production_mode(
    date: str = Query(...),
    user: User = Depends(require_role("dispatcher")),
    db: Session = Depends(get_db),
):
    """查询某日的生产模式（用于调度员查看和车间主管获取默认值）"""
    config = db.query(ProductionModeConfig).filter(
        ProductionModeConfig.target_date == date,
    ).first()
    return {
        "date": date,
        "mode": config.mode if config else "single",  # 没设置就默认单班
        "is_set": config is not None,                  # 是否已设置过
    }


@router.put("/production-mode")
def set_production_mode(
    body: ProductionModeSet,
    user: User = Depends(require_role("dispatcher")),
    db: Session = Depends(get_db),
):
    """设置某日的生产模式（Upsert：有则更新，无则创建）"""
    config = db.query(ProductionModeConfig).filter(
        ProductionModeConfig.target_date == body.target_date,
    ).first()
    if config:
        config.mode = body.mode
        config.set_by = user.id
        config.set_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    else:
        config = ProductionModeConfig(
            target_date=body.target_date, mode=body.mode, set_by=user.id,
        )
        db.add(config)

    db.add(ScheduleLog(
        action="set_production_mode",
        description=f"调度员设置生产模式: {body.target_date} → {body.mode}",
        triggered_by=user.id,
    ))
    db.commit()
    return {"message": f"已设置 {body.target_date} 生产模式为 {'单班' if body.mode == 'single' else '双班'}"}


@router.put("/production-mode/batch")
def batch_set_production_mode(
    body: ProductionModeBatchSet,
    user: User = Depends(require_role("dispatcher")),
    db: Session = Depends(get_db),
):
    """批量设置多日生产模式（前端日期范围选择器调用）"""
    count = 0
    for d in body.dates:
        config = db.query(ProductionModeConfig).filter(
            ProductionModeConfig.target_date == d,
        ).first()
        if config:
            config.mode = body.mode
            config.set_by = user.id
            config.set_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        else:
            config = ProductionModeConfig(
                target_date=d, mode=body.mode, set_by=user.id,
            )
            db.add(config)
        count += 1

    db.add(ScheduleLog(
        action="batch_set_production_mode",
        description=f"调度员批量设置生产模式: {len(body.dates)}天 → {body.mode}",
        triggered_by=user.id,
    ))
    db.commit()
    return {"message": f"已批量设置 {count} 天的生产模式为 {'单班' if body.mode == 'single' else '双班'}", "count": count}


# =============================================================================
# 十一、排程变动日志 — 审计追溯
# =============================================================================

@router.get("/schedule-logs")
def get_schedule_logs(
    date: str = Query(None),
    limit: int = Query(50, ge=1, le=200),  # 最多200条
    user: User = Depends(require_role("dispatcher")),
    db: Session = Depends(get_db),
):
    """
    查询排程变动日志 — 谁在什么时候做了什么。

    【用途】
    ① 调度员排查"为什么排程变了"
    ② 前端"排程变动记录"展示
    """
    query = db.query(ScheduleLog)
    if date:
        # 按日期筛选（created_at 是字符串格式 "YYYY-MM-DD HH:MM:SS"）
        query = query.filter(ScheduleLog.created_at >= f"{date} 00:00:00")
        query = query.filter(ScheduleLog.created_at <= f"{date} 23:59:59")

    logs = query.order_by(ScheduleLog.created_at.desc()).limit(limit).all()
    return {
        "logs": [
            {"id": log.id, "action": log.action, "description": log.description,
             "triggered_by": log.triggered_by, "created_at": log.created_at}
            for log in logs
        ]
    }


@router.delete("/schedule-logs")
def batch_delete_schedule_logs(
    dates: str = Query(..., description="逗号分隔的日期列表"),
    user: User = Depends(require_role("dispatcher")),
    db: Session = Depends(get_db),
):
    """批量删除指定日期的变动日志（清理历史记录）"""
    dates_list = [d.strip() for d in dates.split(",")]
    total = 0
    for d in dates_list:
        deleted = db.query(ScheduleLog).filter(
            ScheduleLog.created_at >= f"{d} 00:00:00",
            ScheduleLog.created_at <= f"{d} 23:59:59",
        ).delete()
        total += deleted
    db.commit()
    return {"message": f"已删除 {total} 条排程变动记录（涉及 {len(dates_list)} 天）", "deleted": total}

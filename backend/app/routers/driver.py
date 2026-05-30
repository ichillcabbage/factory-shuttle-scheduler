"""司机任务路由"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth import require_role
from app.database import get_db
from app.models import DriverTask, Schedule, User

router = APIRouter(prefix="/api/driver", tags=["司机"])


@router.get("/tasks")
def get_my_tasks(
    user: User = Depends(require_role("driver")),
    db: Session = Depends(get_db),
):
    """查看我的任务列表"""
    tasks = db.query(DriverTask).filter(
        DriverTask.driver_id == user.id,
    ).order_by(DriverTask.created_at.desc()).all()

    results = []
    for t in tasks:
        schedule = db.query(Schedule).filter(Schedule.id == t.schedule_id).first()
        results.append({
            "task_id": t.id,
            "status": t.status,
            "vehicle_seq": t.vehicle_seq,
            "schedule": {
                "target_date": schedule.target_date if schedule else "",
                "departure_time": schedule.departure_time if schedule else "",
                "route": schedule.route if schedule else "",
                "shift_type": schedule.shift_type if schedule else "",
            } if schedule else None,
        })

    return {"tasks": results}


@router.put("/tasks/{task_id}/accept")
def accept_task(
    task_id: int,
    user: User = Depends(require_role("driver")),
    db: Session = Depends(get_db),
):
    """接受任务"""
    task = db.query(DriverTask).filter(
        DriverTask.id == task_id,
        DriverTask.driver_id == user.id,
    ).first()
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")

    task.status = "accepted"
    db.commit()
    return {"message": "已接受任务"}


@router.put("/tasks/{task_id}/decline")
def decline_task(
    task_id: int,
    user: User = Depends(require_role("driver")),
    db: Session = Depends(get_db),
):
    """拒绝任务"""
    task = db.query(DriverTask).filter(
        DriverTask.id == task_id,
        DriverTask.driver_id == user.id,
    ).first()
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")

    task.status = "declined"
    db.commit()
    return {"message": "已拒绝任务"}


@router.put("/tasks/{task_id}/complete")
def complete_task(
    task_id: int,
    user: User = Depends(require_role("driver")),
    db: Session = Depends(get_db),
):
    """完成任务"""
    task = db.query(DriverTask).filter(
        DriverTask.id == task_id,
        DriverTask.driver_id == user.id,
    ).first()
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")

    task.status = "completed"
    db.commit()
    return {"message": "任务已完成"}

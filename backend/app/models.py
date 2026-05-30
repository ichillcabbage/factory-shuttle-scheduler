"""SQLAlchemy 数据模型 — 6张核心表"""
from datetime import datetime

from sqlalchemy import (
    Column, Integer, String, Boolean, Text, ForeignKey, UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.database import Base


class User(Base):
    """用户表 — 统一存储所有角色"""
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(50), unique=True, nullable=False, index=True)
    password_hash = Column(String(200), nullable=False)
    full_name = Column(String(100), nullable=False)
    role = Column(String(30), nullable=False, index=True)  # workshop_admin / functional_contact / dispatcher / employee / driver
    workshop = Column(String(100), default="")  # 所属车间（主管和员工用）
    phone = Column(String(20), default="")
    is_active = Column(Boolean, default=True)
    created_at = Column(String(30), default=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))

    # 关系
    reports = relationship("Report", back_populates="submitter", foreign_keys="Report.submitted_by")


class Report(Base):
    """上报记录表 — 车间主管/职能对接人提交的需求

    唯一约束：同一来源 + 日期 + 班次 + 线路 = 一条有效记录
    """
    __tablename__ = "reports"

    id = Column(Integer, primary_key=True, index=True)
    source_type = Column(String(20), nullable=False, index=True)  # 'workshop' / 'functional'
    source_name = Column(String(100), nullable=False)              # 车间名 / 部门名
    shift_type = Column(String(30), nullable=False, index=True)    # '夜班下班' / '白班下班'
    route = Column(String(50), nullable=False, index=True)         # 线路名
    off_duty_time = Column(String(10), nullable=False)             # 下班时间 "17:15"
    passenger_count = Column(Integer, nullable=False, default=0)   # 乘车人数
    target_date = Column(String(20), nullable=False, index=True)   # "2026-05-31"
    production_mode = Column(String(20), nullable=False, default="single")  # 'single' / 'double'
    submitted_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    confirmed = Column(Boolean, default=False)                     # 是否二次确认
    is_active = Column(Boolean, default=True)
    submitted_at = Column(String(30), default=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    notes = Column(Text, default="")

    submitter = relationship("User", back_populates="reports", foreign_keys=[submitted_by])

    __table_args__ = (
        UniqueConstraint("source_type", "source_name", "shift_type", "route",
                         "target_date", name="uq_report_active"),
    )


class Schedule(Base):
    """排程结果表 — 核心输出"""
    __tablename__ = "schedules"

    id = Column(Integer, primary_key=True, index=True)
    target_date = Column(String(20), nullable=False, index=True)
    shift_type = Column(String(30), nullable=False, index=True)
    source_name = Column(String(200), nullable=False)               # 车间/部门名（合并后的）
    departure_time = Column(String(10), nullable=False)             # 发车时间
    route = Column(String(50), nullable=False, index=True)
    vehicle_count = Column(Integer, nullable=False, default=0)      # 车辆数
    total_passengers = Column(Integer, nullable=False, default=0)   # 总人数
    rule_type = Column(String(50), nullable=False)                  # 触发规则标识
    production_mode = Column(String(20), default="single")
    is_manual_override = Column(Boolean, default=False)
    adjusted_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    status = Column(String(30), default="auto_generated")
    metadata_json = Column(Text, default="{}")                      # JSON: 关联的 report IDs
    created_at = Column(String(30), default=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))


class FixedVehicle1715(Base):
    """17:15 固定车配置 — 每天每条线路一条记录"""
    __tablename__ = "fixed_vehicles_1715"

    id = Column(Integer, primary_key=True, index=True)
    target_date = Column(String(20), nullable=False, index=True)
    route = Column(String(50), nullable=False)
    is_cancelled = Column(Boolean, default=False)
    cancelled_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    cancelled_at = Column(String(30), nullable=True)
    reason = Column(Text, default="")
    is_holiday = Column(Boolean, default=False)

    __table_args__ = (
        UniqueConstraint("target_date", "route", name="uq_fixed_date_route"),
    )


class ScheduleLock(Base):
    """排程锁定表 — 调度员锁定某日期+班次后，车间上报不触发自动重算"""
    __tablename__ = "schedule_locks"

    id = Column(Integer, primary_key=True, index=True)
    target_date = Column(String(20), nullable=False, index=True)
    shift_type = Column(String(30), nullable=False)
    is_locked = Column(Boolean, default=True)
    locked_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    locked_at = Column(String(30), default=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))

    __table_args__ = (
        UniqueConstraint("target_date", "shift_type", name="uq_schedule_lock"),
    )


class ScheduleLog(Base):
    """操作日志"""
    __tablename__ = "schedule_logs"

    id = Column(Integer, primary_key=True, index=True)
    action = Column(String(50), nullable=False)
    description = Column(Text, nullable=False)
    triggered_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    metadata_json = Column(Text, default="{}")
    created_at = Column(String(30), default=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))


class ProductionModeConfig(Base):
    """生产模式配置表 — 调度员设置每日的生产模式，车间主管默认使用"""
    __tablename__ = "production_mode_config"

    id = Column(Integer, primary_key=True, index=True)
    target_date = Column(String(20), nullable=False, unique=True, index=True)
    mode = Column(String(20), nullable=False, default="single")  # 'single' / 'double'
    set_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    set_at = Column(String(30), default=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))


class DriverTask(Base):
    """司机任务"""
    __tablename__ = "driver_tasks"

    id = Column(Integer, primary_key=True, index=True)
    schedule_id = Column(Integer, ForeignKey("schedules.id"), nullable=False)
    driver_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    vehicle_seq = Column(Integer, default=1)                       # 第几辆车
    status = Column(String(30), default="assigned")                # assigned / accepted / completed / declined
    created_at = Column(String(30), default=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))

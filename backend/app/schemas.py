"""Pydantic 请求/响应模型"""
from typing import Optional
from pydantic import BaseModel, Field


# ============================================================
# 认证
# ============================================================
class LoginRequest(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: dict


class UserInfo(BaseModel):
    id: int
    username: str
    full_name: str
    role: str
    workshop: str = ""

    class Config:
        from_attributes = True


# ============================================================
# 上报
# ============================================================
class RouteEntry(BaseModel):
    """单条线路的上报数据"""
    route: str
    passenger_count: int = 0


class ReportSubmitRequest(BaseModel):
    """车间主管提交上报（批量：所有线路一起提交）"""
    target_date: str                     # "2026-05-31"
    shift_type: str                      # "夜班下班" / "白班下班"
    off_duty_time: str                   # "17:15"
    production_mode: str = "single"      # "single" / "double"
    routes: list[RouteEntry]             # 各线路人数
    notes: str = ""


class ReportResponse(BaseModel):
    id: int
    source_type: str
    source_name: str
    shift_type: str
    route: str
    off_duty_time: str
    passenger_count: int
    target_date: str
    production_mode: str
    confirmed: bool
    submitted_at: str

    class Config:
        from_attributes = True


# ============================================================
# 排程结果
# ============================================================
class ScheduleItem(BaseModel):
    """排程结果中的一条"""
    source_name: str
    departure_time: str
    route: str
    vehicle_count: int
    total_passengers: int
    rule_type: str


class ScheduleMatrixRow(BaseModel):
    """排程结果矩阵的一行"""
    source_name: str
    departure_time: str
    vehicles: dict[str, int]                    # route → vehicle_count
    total_passengers: int = 0                   # 该行乘车总人数


class ScheduleMatrixResponse(BaseModel):
    """排程结果矩阵（对齐 Excel 格式）"""
    target_date: str
    shift_type: str
    production_mode: str
    routes: list[str]                           # 列头：10条线路
    rows: list[ScheduleMatrixRow]


# ============================================================
# 固定车管理
# ============================================================
class FixedVehicleResponse(BaseModel):
    id: int
    target_date: str
    route: str
    is_cancelled: bool
    is_holiday: bool
    reason: str = ""

    class Config:
        from_attributes = True


class FixedVehicleUpdate(BaseModel):
    is_cancelled: bool
    reason: str = ""


# ============================================================
# 通用
# ============================================================
class AlertItem(BaseModel):
    level: str       # "warning" / "error"
    message: str
    detail: str = ""
    route: str = ""              # 相关线路
    dep_time: str = ""           # 相关发车时间


class ScheduleRunResult(BaseModel):
    target_date: str
    shift_type: str
    schedules_created: int
    total_vehicles: int
    total_passengers: int
    alerts: list[AlertItem] = []


class ManualScheduleRequest(BaseModel):
    """调度员手动创建/覆盖排程"""
    target_date: str
    shift_type: str
    source_name: str
    departure_time: str
    route: str
    vehicle_count: int = 1
    total_passengers: int = 0


class ProductionModeSet(BaseModel):
    """调度员设置每日生产模式"""
    target_date: str
    mode: str = "single"  # "single" / "double"

"""
Pydantic 请求/响应模型 — API 的"数据合同"
===========================================
【这是什么文件？】
前端和后端之间通过 JSON 格式通信。这个文件用 Pydantic 定义了
每种请求和响应的"数据形状"——包含哪些字段、什么类型、有没有默认值。

【什么是 Pydantic？】
Pydantic 是 Python 的数据校验库。它做了三件事：
  ① 定义数据结构（替代手写字典）
  ② 自动校验输入（类型不对直接报错，比运行时崩掉好）
  ③ 生成 API 文档（FastAPI 自动根据 Pydantic 模型生成 Swagger 文档）

【类比理解】
你可以把 Pydantic 模型理解为"快递单模板"：
  - 寄件人：str（必须是字符串）
  - 收件人：str（必须是字符串）
  - 重量：float（必须是数字）
  - 保价：bool = False（选填，默认不保价）
如果有人填了"寄件人=123"，Pydantic 校验不过，直接拒收。
"""

from typing import Optional
from pydantic import BaseModel, Field


# =============================================================================
# 认证相关
# =============================================================================

class LoginRequest(BaseModel):
    """登录请求 — 前端发送的用户名和密码"""
    username: str
    password: str


class TokenResponse(BaseModel):
    """登录响应 — 后端返回的 JWT Token 和用户信息"""
    access_token: str              # JWT 令牌，后续请求放在 Header 里
    token_type: str = "bearer"     # 令牌类型，标准值
    user: dict                     # 用户基本信息（id, username, role, workshop）


class UserInfo(BaseModel):
    """用户信息 — 前端获取当前用户信息时返回"""
    id: int
    username: str
    full_name: str
    role: str
    workshop: str = ""

    class Config:
        # from_attributes = True 允许 Pydantic 从 SQLAlchemy ORM 对象读取属性
        # 之前版本叫 orm_mode = True，Pydantic v2 改名了
        from_attributes = True


# =============================================================================
# 上报相关
# =============================================================================

class RouteEntry(BaseModel):
    """
    单条线路的上报数据。

    车间主管一次可以报多条线路，每条线路一个 RouteEntry。
    例：{"route": "茶园", "passenger_count": 50}
    """
    route: str                        # 线路名
    passenger_count: int = 0          # 乘车人数（默认0表示不报这条线）


class ReportSubmitRequest(BaseModel):
    """
    车间主管提交上报的请求体 — 一次提交包含所有线路的数据。

    【为什么要"批量提交"？】
    一个车间可能同时有去不同线路的员工。
    如果每条线路分别提交 → 多次网络请求 + 多次触发排程 → 低效
    批量提交 → 一次请求提交所有线路 → 高效，排程只算一次
    """
    target_date: str                  # 发车日期，如 "2026-06-01"
    shift_type: str                   # 班次："白班下班" 或 "夜班下班"
    off_duty_time: str                # 下班时间，如 "17:15"
    production_mode: str = "single"   # 生产模式（由调度员预设，主管不可改）
    routes: list[RouteEntry]          # 所有线路的上报数据（可能0人多条）
    notes: str = ""                   # 备注


class ReportResponse(BaseModel):
    """上报记录的响应体"""
    id: int
    source_type: str
    source_name: str
    shift_type: str
    route: str
    off_duty_time: str
    passenger_count: int
    target_date: str
    production_mode: str
    confirmed: bool                   # 是否已确认
    submitted_at: str

    class Config:
        from_attributes = True


# =============================================================================
# 排程结果相关
# =============================================================================

class ScheduleItem(BaseModel):
    """排程结果中的一条 — 列表中用"""
    source_name: str                  # 服务车间
    departure_time: str               # 发车时间
    route: str                        # 线路
    vehicle_count: int                # 车辆数
    total_passengers: int             # 乘车总人数
    rule_type: str                    # 触发规则标识


class ScheduleMatrixRow(BaseModel):
    """
    排程矩阵中的一行 — 矩阵视图用。

    前端展示的是"矩阵"（行=发车时间，列=线路），
    这个模型对应矩阵的一行：
      - source_name: 显示在"服务车间"列
      - departure_time: 显示在"发车时间"列
      - vehicles: {"茶园": 1, "木耳": 2, ...} — 各线路的车辆数
    """
    source_name: str
    departure_time: str
    vehicles: dict[str, int]          # 线路名 → 车辆数
    total_passengers: int = 0         # 该行乘车总人数


class ScheduleMatrixResponse(BaseModel):
    """
    排程矩阵的完整响应 — API 返回给前端的格式。

    这个结构直接对应前端的表格：
      routes = ["全球通","茶园",...,"石坪"]  ← 列头
      rows = [{departure_time:"17:15", vehicles:{"茶园":1,...}}, ...]  ← 行数据
    """
    target_date: str
    shift_type: str
    production_mode: str
    routes: list[str]                 # 10条线路的列头
    rows: list[ScheduleMatrixRow]     # 每行数据


# =============================================================================
# 固定车管理相关
# =============================================================================

class FixedVehicleResponse(BaseModel):
    """固定车配置的响应体"""
    id: int
    target_date: str
    route: str
    is_cancelled: bool                # 是否被调度员取消
    is_holiday: bool                  # 是否节假日
    reason: str = ""                  # 取消原因

    class Config:
        from_attributes = True


class FixedVehicleUpdate(BaseModel):
    """取消/恢复固定车的请求体"""
    is_cancelled: bool                # True=取消, False=恢复
    reason: str = ""                  # 操作原因


# =============================================================================
# 通用
# =============================================================================

class AlertItem(BaseModel):
    """
    告警条目 — 排程过程中的提醒/警告信息。

    level 字段：
      - "info": 提示信息（如"系统自动强制合并了XX和YY"）
      - "warning": 警告（如"XX线路人数不足，无法发车"）
      - "error": 错误（如"排程计算失败"）
    """
    level: str                        # 告警级别
    message: str                      # 简短描述
    detail: str = ""                  # 详细信息
    route: str = ""                   # 相关线路
    dep_time: str = ""                # 相关发车时间


class ScheduleRunResult(BaseModel):
    """排程运行结果的响应体"""
    target_date: str
    shift_type: str
    schedules_created: int            # 生成了多少条排程
    total_vehicles: int               # 总共几辆车
    total_passengers: int             # 总共服务多少人
    alerts: list[AlertItem] = []      # 产生的告警


class ManualScheduleRequest(BaseModel):
    """
    调度员手动创建排程的请求体。

    调度员可以绕过自动排程引擎，直接指定：
      哪天、什么班次、几点、什么线路、几辆车、服务哪个车间
    """
    target_date: str
    shift_type: str
    source_name: str                  # 手动指定的车间名
    departure_time: str               # 手动指定的发车时间
    route: str                        # 线路
    vehicle_count: int = 1            # 车辆数
    total_passengers: int = 0         # 乘车人数


class ProductionModeSet(BaseModel):
    """单日生产模式设置的请求体"""
    target_date: str
    mode: str = "single"              # "single" 或 "double"


class ProductionModeBatchSet(BaseModel):
    """批量生产模式设置的请求体"""
    dates: list[str]                  # 日期列表，如 ["2026-06-01", "2026-06-02"]
    mode: str = "single"              # "single" 或 "double"


class ReportBatchDelete(BaseModel):
    """批量删除上报的请求体"""
    dates: list[str]                  # 日期列表
    shifts: list[str]                 # 班次列表，如 ["白班下班", "夜班下班"]

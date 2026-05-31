"""
SQLAlchemy 数据模型 — 8 张核心数据库表
===========================================
【这是什么文件？】
这个文件定义了项目的"数据骨架"——每张数据库表对应一个 Python 类。
用 SQLAlchemy ORM 后，操作数据库就像操作 Python 对象，
不需要手写 SQL 语句。

【关键概念】
ORM（对象关系映射）：把数据库的行映射为 Python 对象。
  例：user = db.query(User).filter(User.id == 1).first()
      相当于 SQL: SELECT * FROM users WHERE id = 1 LIMIT 1
      然后 user.username, user.role 等属性就是数据库的字段值。

【表依赖关系】
  User ────┐
            ├──→ Report (上报的提交者)
            ├──→ Schedule (排程的调整者)
            ├──→ FixedVehicle1715 (固定车取消者)
            ├──→ ScheduleLock (锁定者)
            ├──→ ScheduleLog (操作者)
            ├──→ ProductionModeConfig (设置者)
            └──→ DriverTask (司机)
  Report ──→ Schedule (通过排程引擎)
  Schedule ──→ DriverTask (排程分配给司机)

【学习建议】
先理解每个表"存什么"、"为什么需要"，
然后从 User → Report → Schedule 这个核心链路开始读。
"""

from datetime import datetime  # Python 标准库，处理日期时间

# SQLAlchemy 的数据类型和约束
from sqlalchemy import (
    Column,           # 列定义
    Integer,          # 整数类型
    String,           # 字符串类型
    Boolean,          # 布尔类型（True/False）
    Text,             # 长文本类型（不限长度）
    ForeignKey,       # 外键约束（关联另一张表的主键）
    UniqueConstraint, # 唯一约束（某几个列的组合不能重复）
)
from sqlalchemy.orm import relationship  # 表之间的关系（一对多/多对一）

# Base 是所有模型的"基类"——每个模型都继承它
# 它由 database.py 中的 declarative_base() 创建
# 可以理解为"注册中心"：所有继承了 Base 的类自动被 ORM 识别和管理
from app.database import Base


# =============================================================================
# 表1：用户表 users
# =============================================================================
class User(Base):
    """
    用户表 — 统一存储所有角色的账号信息。

    【为什么不给每个角色单独建表？】
    因为所有角色共享相同的字段（用户名、密码、姓名等），
    用 role 字段区分即可。只有角色特有属性才需要另外的表。

    【角色枚举】
    - dispatcher        : 调度员（最高权限）
    - workshop_admin    : 车间主管（管理本车间的上报）
    - functional_contact: 职能对接人（类似车间主管但属于职能部门）
    - employee          : 普通员工（只读查看）
    - driver            : 司机（接受/完成任务）
    """
    __tablename__ = "users"  # 数据库中的表名

    # ─── 字段定义 ───
    # primary_key=True: 主键（唯一标识一行）
    # index=True: 为该列创建索引（加快查询速度）
    # unique=True: 该列值不能重复
    # nullable=False: 不允许为空
    # default=...: 默认值
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(50), unique=True, nullable=False, index=True)
    password_hash = Column(String(200), nullable=False)  # 哈希后的密码，不存明文！
    full_name = Column(String(100), nullable=False)      # 真实姓名/显示名
    role = Column(String(30), nullable=False, index=True) # 角色：见上方枚举
    workshop = Column(String(100), default="")           # 所属车间（主管和员工用）
    phone = Column(String(20), default="")               # 联系电话
    is_active = Column(Boolean, default=True)             # 账号是否启用（禁用后无法登录）
    created_at = Column(String(30), default=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))

    # ─── 关系定义（不是数据库列，是 ORM 层面的关联）───
    # 一个 User 可以有多个 Report（一对多）
    # back_populates 是双向关系的连接点，对方（Report.submitter）也指向这里
    reports = relationship("Report", back_populates="submitter",
                           foreign_keys="Report.submitted_by")


# =============================================================================
# 表2：上报记录表 reports
# =============================================================================
class Report(Base):
    """
    上报记录表 — 车间主管/职能对接人提交的用车需求。

    【什么叫"上报"？】
    车间主管在系统里填写"我车间在XX日期、XX班次、XX时间下班，
    XX线路有XX人需要坐车"——这就是一条上报记录。

    【唯一约束】
    同一 (来源类型, 来源名称, 班次, 线路, 日期) 只能有一条有效记录。
    如果同一车间对同一线路提交第二次，会覆盖之前的。（由 API 层实现 upsert）

    【confirmed 字段】
    提交后需要二次确认才生效。这是为了防止误操作。
    """
    __tablename__ = "reports"

    # ─── 字段 ───
    id = Column(Integer, primary_key=True, index=True)
    source_type = Column(String(20), nullable=False, index=True)    # 'workshop'(车间) 或 'functional'(职能)
    source_name = Column(String(100), nullable=False)               # 车间名，如 "总装车间"
    shift_type = Column(String(30), nullable=False, index=True)     # '白班下班' 或 '夜班下班'
    route = Column(String(50), nullable=False, index=True)          # 线路名，如 "茶园"
    off_duty_time = Column(String(10), nullable=False)              # 下班时间，格式 "HH:MM"，如 "17:15"
    passenger_count = Column(Integer, nullable=False, default=0)    # 乘车人数
    target_date = Column(String(20), nullable=False, index=True)    # 发车日期，如 "2026-05-31"
    production_mode = Column(String(20), nullable=False, default="single")  # 'single'(单班) 或 'double'(双班)
    submitted_by = Column(Integer, ForeignKey("users.id"), nullable=False)   # 提交者ID → users表
    confirmed = Column(Boolean, default=False)                      # 是否已确认（草稿→确认）
    is_active = Column(Boolean, default=True)                       # 是否有效（软删除标记）
    submitted_at = Column(String(30), default=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    notes = Column(Text, default="")                                # 备注

    # ─── 关系 ───
    submitter = relationship("User", back_populates="reports",
                             foreign_keys=[submitted_by])

    # ─── 表级约束 ───
    # 同一个来源、同一天、同一班次、同一下班时间、同一条线路 → 唯一
    # 支持同一班次多次申报：不同下班时间的需求互不覆盖
    __table_args__ = (
        UniqueConstraint("source_type", "source_name", "shift_type",
                         "route", "target_date", "off_duty_time",
                         name="uq_report_active"),
    )


# =============================================================================
# 表3：排程结果表 schedules
# =============================================================================
class Schedule(Base):
    """
    排程结果表 — 系统的核心输出。

    【什么是"排程"？】
    排程 = 最终确定下来的发车计划。
    每条记录代表"某日某班次、几点几分、哪条线路、发几辆车、服务哪些车间"。

    【rule_type 字段的值】
    - fixed_1715_base   : 17:15 固定基础车（规则A1，没有车间加车）
    - fixed_1715_extra  : 17:15 固定车 + 车间加车（规则A2，有车间上报触发了加车）
    - merged_normal     : 规则B合并后正常发车（人数够门槛）
    - merged_forced     : 规则C强制合并后发车（两组凑够门槛）
    - merged_fallback   : 规则C兜底合并（跨线路合并）

    【is_manual_override】
    手动排程标记。调度员手动创建的排程会被标记为 True，
    这样自动排程不会覆盖手动创建的内容。
    """
    __tablename__ = "schedules"

    id = Column(Integer, primary_key=True, index=True)
    target_date = Column(String(20), nullable=False, index=True)        # 日期
    shift_type = Column(String(30), nullable=False, index=True)         # 班次
    source_name = Column(String(200), nullable=False)                   # 服务车间（用"、"连接）
    departure_time = Column(String(10), nullable=False)                 # 发车时间 "HH:MM"
    route = Column(String(50), nullable=False, index=True)              # 线路
    vehicle_count = Column(Integer, nullable=False, default=0)          # 车辆数
    total_passengers = Column(Integer, nullable=False, default=0)       # 总乘车人数
    rule_type = Column(String(50), nullable=False)                      # 规则类型（见上方枚举）
    production_mode = Column(String(20), default="single")              # 单班/双班
    is_manual_override = Column(Boolean, default=False)                 # 是否手动创建
    adjusted_by = Column(Integer, ForeignKey("users.id"), nullable=True) # 手动调整者
    status = Column(String(30), default="auto_generated")               # 状态
    metadata_json = Column(Text, default="{}")                          # 附加数据（关联的report ID列表）
    created_at = Column(String(30), default=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))


# =============================================================================
# 表4：固定车配置表 fixed_vehicles_1715
# =============================================================================
class FixedVehicle1715(Base):
    """
    17:15 固定车配置 — 每天每条固定线路一条记录。

    【为什么需要这张表？】
    17:15 固定车是"雷打不动"的，但调度员有时需要取消某天的某条线路
    （比如节假日、道路施工、车辆维修）。
    这张表记录了每天的每条固定线路是否被取消。

    【与 Rule A 的关系】
    scheduler.py 的 rule_a_1715() 会查询这张表：
      - 如果今天有记录且 is_cancelled=True → 不发车
      - 如果今天没有记录 → 默认正常发车
    """
    __tablename__ = "fixed_vehicles_1715"

    id = Column(Integer, primary_key=True, index=True)
    target_date = Column(String(20), nullable=False, index=True)       # 日期
    route = Column(String(50), nullable=False)                          # 线路
    is_cancelled = Column(Boolean, default=False)                       # 是否取消
    cancelled_by = Column(Integer, ForeignKey("users.id"), nullable=True) # 谁取消的
    cancelled_at = Column(String(30), nullable=True)                    # 何时取消的
    reason = Column(Text, default="")                                   # 取消原因
    is_holiday = Column(Boolean, default=False)                         # 是否节假日

    # 同一天 + 同线路 → 唯一
    __table_args__ = (
        UniqueConstraint("target_date", "route", name="uq_fixed_date_route"),
    )


# =============================================================================
# 表5：排程锁定表 schedule_locks
# =============================================================================
class ScheduleLock(Base):
    """
    排程锁定表 — 锁定后车间上报不会触发自动重算。

    【业务场景】
    调度员手动调好了排程，不想让车间主管的后续修改打乱计划。
    这时可以"锁定"该日期+班次。锁定时：
      - 自动清除该日期+班次的所有排程
      - 车间主管提交/删除上报时，系统检查是否锁定
      - 如果已锁定 → 不上报触发自动排程

    【解锁后】
    车间主管可以正常提交上报，系统恢复自动排程。
    """
    __tablename__ = "schedule_locks"

    id = Column(Integer, primary_key=True, index=True)
    target_date = Column(String(20), nullable=False, index=True)
    shift_type = Column(String(30), nullable=False)
    is_locked = Column(Boolean, default=True)                            # 是否锁定
    locked_by = Column(Integer, ForeignKey("users.id"), nullable=True)   # 谁锁定的
    locked_at = Column(String(30), default=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))

    # 每个日期+班次组合只能有一条锁定记录
    __table_args__ = (
        UniqueConstraint("target_date", "shift_type", name="uq_schedule_lock"),
    )


# =============================================================================
# 表6：操作日志表 schedule_logs
# =============================================================================
class ScheduleLog(Base):
    """
    操作日志 — 记录每一次对排程系统的修改操作。

    【为什么需要日志？】
    ① 追溯：谁在什么时候做了什么
    ② 审计：出了问题可以回溯
    ③ 展示：员工端"变动通知"的来源

    【action 字段常见值】
    - submit_trigger    : 车间提交上报触发了排程
    - manual_run        : 调度员手动运行排程
    - delete_report     : 调度员删除上报
    - clear_reports     : 调度员批量清除上报
    - set_production_mode : 设置生产模式
    - manual_create     : 手动创建排程
    - batch_delete_reports : 批量删除上报
    - 等等...
    """
    __tablename__ = "schedule_logs"

    id = Column(Integer, primary_key=True, index=True)
    action = Column(String(50), nullable=False)                          # 操作类型
    description = Column(Text, nullable=False)                           # 操作描述
    triggered_by = Column(Integer, ForeignKey("users.id"), nullable=True) # 操作者ID
    metadata_json = Column(Text, default="{}")                           # 附加元数据
    created_at = Column(String(30), default=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))


# =============================================================================
# 表7：生产模式配置表 production_mode_config
# =============================================================================
class ProductionModeConfig(Base):
    """
    生产模式配置 — 调度员设定每天的班制模式。

    【什么是生产模式？】
    - 单班 (single)：工厂只开白班（大多数情况）
    - 双班 (double)：工厂开白班+夜班

    生产模式影响排程门槛（见 scheduler.py 的 _get_threshold）：
    - 双班 → 门槛一律 20 人
    - 单班 → ≤21:00 门槛 36 人，>21:00 门槛 20 人

    【车间主管如何使用？】
    车间主管提交上报时，模式字段自动从这张表读取默认值（不可手动修改）。
    只有调度员可以设置生产模式。
    """
    __tablename__ = "production_mode_config"

    id = Column(Integer, primary_key=True, index=True)
    target_date = Column(String(20), nullable=False, unique=True, index=True)  # 日期（唯一，每天最多一条）
    mode = Column(String(20), nullable=False, default="single")                 # 'single' 或 'double'
    set_by = Column(Integer, ForeignKey("users.id"), nullable=True)             # 设置者
    set_at = Column(String(30), default=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))


# =============================================================================
# 表8：司机任务表 driver_tasks
# =============================================================================
class DriverTask(Base):
    """
    司机任务表 — 排程生成后，每辆车分配一个任务给司机。

    【任务生命周期】
    assigned → accepted → completed   （正常流程）
    assigned → declined               （司机拒绝，调度员需重新分配）

    【vehicle_seq】
    同一趟排程可能有 2-3 辆车，vehicle_seq 区分"第1辆"、"第2辆"。
    """
    __tablename__ = "driver_tasks"

    id = Column(Integer, primary_key=True, index=True)
    schedule_id = Column(Integer, ForeignKey("schedules.id"), nullable=False)  # 关联排程
    driver_id = Column(Integer, ForeignKey("users.id"), nullable=False)        # 司机
    vehicle_seq = Column(Integer, default=1)                                    # 第几辆车（1开始）
    status = Column(String(30), default="assigned")                             # 任务状态
    created_at = Column(String(30), default=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))

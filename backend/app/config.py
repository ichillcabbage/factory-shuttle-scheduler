"""应用配置"""
import os

# 数据库 — SQLite for MVP
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{BASE_DIR}/shuttle.db")

# JWT
SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-change-in-production")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24  # 24小时

# 固定线路（10条）
ROUTES_1715 = ["茶园", "大石坝", "西区", "双龙", "木耳", "石坪"]  # 17:15 固定车覆盖
ALL_ROUTES = ["全球通", "茶园", "肖家河", "西区", "鱼嘴", "木耳", "汉渝", "双龙", "大石坝", "石坪"]

# 车辆
VEHICLE_CAPACITY = 48       # 单车载客上限
EXTRA_VEHICLE_THRESHOLD = 24  # 超48后每多24人加1辆

# 工艺车间
WORKSHOPS = ["总装车间", "交付车间", "焊接车间", "涂装车间", "电池车间", "冲压车间"]

# 兜底合并映射
FALLBACK_MERGE = {
    ("茶园", "大石坝"): "全球通",
    ("双龙", "汉渝"): "双龙",
}

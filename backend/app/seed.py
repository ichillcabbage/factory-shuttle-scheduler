"""种子数据 — 初始用户、路线、班次"""
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.auth import hash_password
from app.database import SessionLocal, engine, Base
from app.models import User, FixedVehicle1715


def seed_all():
    """写入所有种子数据"""
    # 建表
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()

    try:
        # 检查是否已初始化
        if db.query(User).count() > 0:
            print("数据库已有数据，跳过种子初始化")
            return

        # ============================================================
        # 用户
        # ============================================================
        users = [
            # 车间主管（6个工艺车间）
            User(username="zongzhuang", password_hash=hash_password("123456"),
                 full_name="总装车间主管", role="workshop_admin", workshop="总装车间"),
            User(username="jiaofu", password_hash=hash_password("123456"),
                 full_name="交付车间主管", role="workshop_admin", workshop="交付车间"),
            User(username="hanjie", password_hash=hash_password("123456"),
                 full_name="焊接车间主管", role="workshop_admin", workshop="焊接车间"),
            User(username="tuzhuang", password_hash=hash_password("123456"),
                 full_name="涂装车间主管", role="workshop_admin", workshop="涂装车间"),
            User(username="dianchi", password_hash=hash_password("123456"),
                 full_name="电池车间主管", role="workshop_admin", workshop="电池车间"),
            User(username="chongya", password_hash=hash_password("123456"),
                 full_name="冲压车间主管", role="workshop_admin", workshop="冲压车间"),
            # 职能部门对接人
            User(username="zhineng", password_hash=hash_password("123456"),
                 full_name="职能对接人", role="functional_contact", workshop="数智工厂"),
            # 调度员
            User(username="diaodu", password_hash=hash_password("123456"),
                 full_name="交通车调度专员", role="dispatcher"),
            # 普通员工
            User(username="employee1", password_hash=hash_password("123456"),
                 full_name="员工张三", role="employee", workshop="总装车间"),
            # 司机
            User(username="driver1", password_hash=hash_password("123456"),
                 full_name="司机李四", role="driver"),
            User(username="driver2", password_hash=hash_password("123456"),
                 full_name="司机王五", role="driver"),
        ]
        db.add_all(users)
        db.flush()

        # ============================================================
        # 未来 30 天 17:15 固定车（6条线路 x 30天 = 180条记录）
        # ============================================================
        today = datetime.now().date()
        fixed_records = []
        for day_offset in range(30):
            d = today + timedelta(days=day_offset)
            date_str = d.strftime("%Y-%m-%d")
            for route in ["茶园", "大石坝", "西区", "双龙", "木耳", "石坪"]:
                fixed_records.append(FixedVehicle1715(
                    target_date=date_str,
                    route=route,
                    is_cancelled=False,
                    is_holiday=False,
                ))
        db.add_all(fixed_records)

        db.commit()
        print(f"种子数据初始化完成：{len(users)} 个用户，{len(fixed_records)} 条固定车记录")

    except Exception as e:
        db.rollback()
        print(f"种子数据初始化失败: {e}")
        raise
    finally:
        db.close()


if __name__ == "__main__":
    seed_all()

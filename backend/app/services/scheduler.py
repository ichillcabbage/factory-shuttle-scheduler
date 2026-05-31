"""
排程规则引擎 — 三层优先级规则实现
============================================
【这是什么文件？】
这个文件是整个项目的"大脑"。它的任务是：
  输入：车间主管提交的「用车需求」（哪条线路、多少人、几点下班）
  输出：一张「排程表」（几点发车、多少辆车、服务哪些车间）

【什么是"三层规则"？】
系统按优先级依次执行三条规则：
  规则A（最高优先级）→ 17:15 固定班次，雷打不动
  规则B（中优先级）   → 把时间相近的需求合并，避免空车
  规则C（最低优先级）→ 判断人数够不够，不够就强行合并或兜底

【学习方法建议】
按"自底向上"的顺序读：
  ① 先看工具函数（_time_to_minutes, _calc_vehicles 等）—— 它们是乐高积木
  ② 再看规则A/B/C —— 它们是搭积木的过程
  ③ 最后看 run_scheduler —— 它是总装流水线
"""

# =============================================================================
# 第一部分：导入依赖
# =============================================================================

# datetime 是 Python 内置的日期时间处理模块
#   - datetime.strptime("2026-06-01", "%Y-%m-%d") 把字符串变成日期对象
#   - 用于判断节假日
from datetime import datetime, date

# Optional 是类型提示，表示一个值可能是 None
#   例：Optional[str] 意思是"可能是字符串，也可能是 None"
from typing import Optional

# Session 是 SQLAlchemy 的数据库会话对象
#   - 所有数据库操作（查询、插入、删除）都通过 Session 进行
#   - 类比：Session 就像你跟数据库之间的"电话线"
from sqlalchemy.orm import Session

# 从项目配置文件中导入常量（值定义在 config.py）
#   VEHICLE_CAPACITY = 48          — 每辆车最多坐多少人
#   EXTRA_VEHICLE_THRESHOLD = 24   — 超过48人后，每多24人加一辆车
#   ROUTES_1715 = ["茶园","大石坝",...]  — 17:15固定车覆盖的6条线路
#   ALL_ROUTES = ["全球通","茶园",...]  — 全部10条线路
#   FALLBACK_MERGE = {...}         — 兜底合并映射（哪两条线路可以合并到第三条）
#   WORKSHOPS = [...]              — 6个工艺车间列表
from app.config import (
    VEHICLE_CAPACITY, EXTRA_VEHICLE_THRESHOLD,
    ROUTES_1715, ALL_ROUTES, FALLBACK_MERGE, WORKSHOPS,
)

# 从数据库模型中导入三个表对应的 Python 类
#   Report  — 车间上报表（谁报了哪条线路多少人）
#   Schedule — 排程结果表（最终生成的发车计划）
#   FixedVehicle1715 — 17:15固定车配置表（某日某线路是否取消）
from app.models import Report, Schedule, FixedVehicle1715


# =============================================================================
# 第二部分：工具函数（底层乐高积木）
# =============================================================================

def _dedup_join(names: list[str], sep: str = "、") -> str:
    """
    去重后拼接车间名，用指定分隔符连接。

    【为什么需要这个函数？】
    多个车间合并后，车间名列表可能是：
      ["总装车间", "焊接车间", "总装车间"]  ← 重复了！
    这个函数会去重后输出：
      "总装车间、焊接车间"

    【参数说明】
    names: 车间名列表，如 ["总装车间", "焊接车间", "总装车间"]
    sep:   分隔符，默认是中文顿号"、"

    【返回值】
    去重拼接后的字符串，如 "总装车间、焊接车间"
    """
    # seen 列表用于记录"已经见过的名字"
    # 为什么用列表而不是 set？因为要保留出现顺序
    seen = []
    for n in names:
        # 如果这个名字还没出现过，就加入 seen
        if n not in seen:
            seen.append(n)
    # join 方法把列表用分隔符连成字符串
    # 例：["总装", "焊接"] → "总装、焊接"
    return sep.join(seen)


def _time_to_minutes(t: str) -> int:
    """
    把 "HH:MM" 格式的时间字符串转换成"从零点开始的分钟数"。

    【为什么需要这个函数？】
    比较 "17:15" 和 "18:00" 谁早谁晚，如果直接用字符串比较：
      "17:15" < "18:00"  ← 字符串比较碰巧对了
    但如果比较 "9:00" 和 "17:00"：
      "9:00" > "17:00"   ← 字符串比较错了！因为 "9" > "1"
    所以全部转成分钟数再比：17*60+15=1035 < 18*60+0=1080 ✅

    【参数】t: 时间字符串，如 "17:15"
    【返回】分钟数，如 1035
    """
    parts = t.split(":")                        # "17:15" → ["17", "15"]
    return int(parts[0]) * 60 + int(parts[1])   # 17*60 + 15 = 1035


def _calc_vehicles(total: int) -> int:
    """
    根据总乘车人数，计算需要多少辆车。

    【核心业务规则】
    - 基础：每辆车最多坐 48 人（VEHICLE_CAPACITY）
    - 加车规则：超出 48 人后，每多出 ≥24 人，就加 1 辆车
    - 为什么是 24 而不是 48？
      因为要留一些余量 —— 不能让第49个人就单独叫一辆车，
      但也不能等到96人才叫第二辆，那样第一辆太挤了。
      24 是一个折中值：够灵活，又不浪费。

    【计算示例】
    总人数    计算过程                    结果
    ──────    ──────────────────────      ──
    0人       ≤0 → 不发车                 0辆
    48人      1辆基础车                    1辆
    72人      48 + 24 = 72, 够加车门槛    2辆
    75人      48 + 27 = 75, 27≥24 ✓      2辆
    100人     48 + 48 + 4,               3辆
              第一次剩余 52≥24 → +1辆=2辆
              第二次剩余 4<24  → 不加了

    【参数】total: 总乘车人数
    【返回】需要的车辆数（0 表示不需要发车）
    """
    # 人数≤0 → 不需要车
    if total <= 0:
        return 0

    # 至少 1 辆基础车
    vehicles = 1

    # remaining = 超出第一辆车容量之后还剩多少人
    # 例：total=72 → remaining = 72-48 = 24
    remaining = total - VEHICLE_CAPACITY

    # 循环加车：只要剩余人数≥24，就再加一辆
    # 注意：每次加车后，remaining 减去 48（新加的这辆车的容量）
    # 这模拟了"每加一辆车就能多装48人"的逻辑
    while remaining >= EXTRA_VEHICLE_THRESHOLD:
        vehicles += 1                    # 加一辆车
        remaining -= VEHICLE_CAPACITY    # 新加的这辆车又装了48人

    return vehicles


def _is_holiday(target_date: str) -> bool:
    """
    判断给定日期是否是中国法定节假日。

    【为什么需要这个判断？】
    节假日工厂停工，不需要班车。所以：
    - 节假日 → 17:15 固定车全部取消
    - 工作日 → 17:15 固定车正常发车

    【技术实现】
    使用 chinese_calendar 这个第三方库（中国节假日库）。
    但如果库没安装、或者年份数据没覆盖，就默认当"非节假日"处理。
    ——宁可多发一班车，也不错过一个需要上班的日子。

    【参数】target_date: 日期字符串，如 "2026-06-01"
    【返回】True=节假日, False=非节假日
    """
    try:
        # 尝试导入中国节假日库
        from chinese_calendar import is_holiday
        # 把字符串 "2026-06-01" 转成 Python 的 date 对象
        d = datetime.strptime(target_date, "%Y-%m-%d").date()
        # 调用库函数判断
        return is_holiday(d)
    except (ImportError, ValueError, NotImplementedError):
        # ImportError: 库没安装
        # ValueError: 日期格式不对
        # NotImplementedError: 库的数据没覆盖到这一年
        # 无论如何，默认返回 False（不取消班车）
        return False


def _group_by_route(entries: list[dict]) -> dict:
    """
    把上报条目按「线路」分组，每组内人数求和。

    【使用场景】
    输入是分散的上报记录，比如：
      [{"route":"茶园","passenger_count":30},
       {"route":"茶园","passenger_count":20},
       {"route":"木耳","passenger_count":50}]
    输出是按线路汇总：
      {"茶园": 50, "木耳": 50}

    【参数】entries: 上报条目列表，每条包含 route 和 passenger_count
    【返回】{线路名: 总人数} 的字典
    """
    groups: dict[str, int] = {}
    for e in entries:
        route = e["route"]
        # dict.get(key, default) 是字典的安全取值方法
        # groups.get("茶园", 0) → 如果"茶园"不存在就返回 0
        groups[route] = groups.get(route, 0) + e["passenger_count"]
    return groups


# =============================================================================
# 第三部分：规则A — 17:15 固定班次（最高优先级）
# =============================================================================

def rule_a_1715(db: Session, target_date: str, workshop_entries: list[dict]) -> list[dict]:
    """
    【规则A】17:15 固定班次 — 每天雷打不动的 6 条线路。

    【业务背景】
    工厂每天 17:15 有一批固定班车，覆盖 6 条主要线路。
    这是"保底"服务 —— 即使没有车间上报，这 6 条线路也至少各发 1 辆车。

    两条子规则：
      A1. 职能固定基础车：每条线路至少 1 辆（节假日取消）
      A2. 车间加车：如果某线路有车间上报 ≥20 人，额外加车

    【为什么固定车只在白班下班？】
    17:15 是白班下班时间，夜班员工不需要这个时间的车。
    所以 run_scheduler() 里只在 shift_type=="白班下班" 时才调用本函数。

    【参数】
    db:               数据库会话
    target_date:      目标日期，如 "2026-06-01"
    workshop_entries: 该日17:15的工艺车间上报数据

    【返回】
    排程结果列表，每条包含：发车时间、线路、车辆数、人数、规则类型
    """
    results = []                          # 存放最终排程结果
    is_hol = _is_holiday(target_date)     # 先判断是不是节假日

    # 遍历 6 条固定线路：茶园、大石坝、西区、双龙、木耳、石坪
    for route in ROUTES_1715:
        total_vehicles = 0                # 该线路的总车辆数，从 0 开始累加

        # ─── A1：职能固定基础车 ───
        # 查 FixedVehicle1715 表：调度员可能手动取消了该日该线路的固定车
        # .first() 取第一条匹配记录，没有则返回 None
        fixed = db.query(FixedVehicle1715).filter(
            FixedVehicle1715.target_date == target_date,
            FixedVehicle1715.route == route,
        ).first()

        base_vehicle = 0
        # 不是节假日 且 固定车没有被取消 → 分配 1 辆基础车
        # is_hol == True  → 节假日，不发车
        # fixed is None   → 数据库中没有该日记录，默认正常发车
        # fixed.is_cancelled == False → 调度员没有取消该车
        if not is_hol:
            if fixed is None or not fixed.is_cancelled:
                base_vehicle = 1

        total_vehicles += base_vehicle

        # ─── A2：车间加车 ───
        # 从车间上报中筛选出"同线路"的数据，把人 数加起来
        # 例：总装车间报茶园30人 + 焊接车间报茶园20人 → route_passengers = 50
        route_passengers = sum(
            e["passenger_count"] for e in workshop_entries
            if e["route"] == route           # ← 关键过滤：只看这条线路的
        )

        extra_vehicles = 0
        if route_passengers >= 20:           # 触发门槛：≥20人才加车
            extra_vehicles = _calc_vehicles(route_passengers)

        total_vehicles += extra_vehicles

        # ─── 生成排程条目 ───
        # 只有至少需要 1 辆车时才生成排程
        if total_vehicles > 0:
            results.append({
                # source_name 区分"只有固定车"还是"固定车+车间加车"
                "source_name": "数智工厂固定车" if extra_vehicles == 0
                               else "数智工厂固定车 + 车间加车",
                "departure_time": "17:15",   # 固定发车时间，万年不变
                "route": route,
                "vehicle_count": total_vehicles,
                "total_passengers": route_passengers,
                # rule_type 用于区分排程来源，方便后续追踪和展示
                "rule_type": "fixed_1715_base" if extra_vehicles == 0
                             else "fixed_1715_extra",
            })

    return results


# =============================================================================
# 第四部分：规则B — 时间合并（中优先级）
# =============================================================================

def rule_b_merge_times(entries: list[dict], merge_threshold: int = 15) -> list[dict]:
    """
    【规则B】时间合并：同线路 + 下班时间相差≤15分钟 → 合并到一起发车。

    【为什么需要合并？】
    假设三个车间都去茶园线，下班时间分别是 18:00、18:08、18:10。
    如果各发各的车 → 3 趟，每趟人都不多 → 浪费！
    合并后 → 1 趟 18:10 发车（取最晚时间），三个车间的人一起走 → 高效！

    【合并策略：贪心算法】
    "贪心"的意思是：在当前这一步做最好的选择，不求全局最优。
    具体做法：按时间排序后，检查相邻的两个时间：
      - 如果差距 ≤ 15 分钟 → 合并到同一组
      - 如果差距 > 15 分钟 → 切断，新开一组

    【为什么取"最晚时间"？】
    因为要确保所有人都能赶上。如果合并组里有 18:00 和 18:10，
    18:10 发车意味着 18:00 下班的人要等 10 分钟，
    但 18:00 发车的话 18:10 下班的人就赶不上了。

    【参数】
    entries:         非17:15的车间上报条目
    merge_threshold: 合并时间阈值（分钟），默认 15

    【返回】
    合并后的组列表，每组包含：线路、合并后发车时间、总人数、来源车间列表
    """
    # ─── 第1步：按线路分组 ───
    # 先把所有上报按线路分开，不同线路的数据永远不会合并
    by_route: dict[str, list[dict]] = {}
    for e in entries:
        route = e["route"]
        # setdefault 是字典的便捷方法：
        # 如果 key 不存在，先创建一个空列表；然后追加元素
        by_route.setdefault(route, []).append(e)

    merged = []  # 存放合并结果

    # ─── 第2步：每条线路内部做贪心合并 ───
    for route, items in by_route.items():
        # 2.1 按下班时间从早到晚排序
        items.sort(key=lambda x: _time_to_minutes(x["off_duty_time"]))

        # 2.2 贪心算法：遍历排序后的列表，相邻时间差≤阈值就合并
        groups = []
        current_group = [items[0]]  # 当前组从第一条开始

        # 从第二条开始遍历（items[1:] 表示跳过第一个元素）
        for item in items[1:]:
            # 当前组最后一条的时间（转成分钟数）
            last_time = _time_to_minutes(current_group[-1]["off_duty_time"])
            # 新来的这条的时间（转成分钟数）
            this_time = _time_to_minutes(item["off_duty_time"])

            if this_time - last_time <= merge_threshold:
                # 差距 ≤ 15 分钟 → 合并进当前组
                current_group.append(item)
            else:
                # 差距 > 15 分钟 → 当前组关闭，新开一组
                groups.append(current_group)
                current_group = [item]

        # 最后别忘了把当前组也加进去
        groups.append(current_group)

        # 2.3 每组生成一条合并结果
        for g in groups:
            # 取组内最晚的下班时间作为发车时间
            # max 函数的 key 参数：按时间分钟数比较，找出最晚的
            latest = max(g, key=lambda x: _time_to_minutes(x["off_duty_time"]))

            merged.append({
                "route": route,
                "merged_time": latest["off_duty_time"],     # 发车时间 = 组内最晚
                "total_passengers": sum(e["passenger_count"] for e in g),  # 总人数
                "source_names": [e["source_name"] for e in g],            # 来源车间
            })

    return merged


# =============================================================================
# 第五部分：规则C — 发车门槛 + 强制合并 + 兜底（最低优先级）
# =============================================================================

def rule_c_departure(merged_groups: list[dict], production_mode: str) -> list[dict]:
    """
    【规则C】发车判断 — 决定合并后的每组"到底发不发车"。

    【三个子逻辑】
    1. 正常发车：人数 ≥ 门槛 → 直接发车
    2. 强制合并：人数不足，但相邻组可以凑够 → 两组合并发车
    3. 兜底合并：实在凑不够 → 合并到其他线路（如茶园+大石坝→全球通）

    【什么是"门槛"？】
    不是有人就发车，要够一定人数才发，否则太浪费。
    - 单班模式 + ≤21:00：36 人
    - 单班模式 + >21:00：20 人（夜间人少，降低标准）
    - 双班模式：一律 20 人（双班时每班人数本来就少）

    【什么是"兜底"？】
    有些线路之间有重叠，比如去茶园和去大石坝的车可以顺路经过全球通。
    如果两条线路各只有 10 人，都不够门槛，那就合并成一条"全球通"线。
    兜底映射在 config.py 中定义：
      茶园+大石坝 → 全球通
      双龙+汉渝   → 双龙

    【参数】
    merged_groups:  规则B合并后的组列表
    production_mode: "single"（单班）或 "double"（双班）

    【返回】
    (排程结果列表, 告警列表) — 一个元组，包含两项
    """
    results = []                              # 最终排程结果
    fallback_pool: dict[str, dict] = {}       # 兜底池：{兜底线路: 池数据}
    forced_merge_alerts = []                  # 强制合并产生的告警（提醒调度员）

    # ─── 按线路重新分组（规则B的输出可能多条同一线路）───
    by_route: dict[str, list[dict]] = {}
    for g in merged_groups:
        by_route.setdefault(g["route"], []).append(g)

    # ─── 逐线路处理 ───
    for route, groups in by_route.items():
        # 按时间从早到晚排序
        groups.sort(key=lambda g: _time_to_minutes(g["merged_time"]))

        i = 0  # 数组下标（while 循环手动控制前进步数）
        while i < len(groups):
            g = groups[i]
            total = g["total_passengers"]                         # 改组总人数
            time_min = _time_to_minutes(g["merged_time"])         # 发车时间（分钟）
            threshold = _get_threshold(time_min, production_mode) # 发车门槛

            # ─── 情况1：人数达标 → 正常发车 ───
            if total >= threshold:
                vehicles = _calc_vehicles(total)
                results.append({
                    "source_name": _dedup_join(g["source_names"]),
                    "departure_time": g["merged_time"],
                    "route": route,
                    "vehicle_count": vehicles,
                    "total_passengers": total,
                    "rule_type": "merged_normal",    # 标记：正常合并发车
                })
                i += 1  # 处理下一组

            # ─── 情况2+3：人数不足门槛 ───
            else:
                # 尝试向后一组"伸手"合并
                if i + 1 < len(groups):   # 如果后面还有组可以合并
                    next_g = groups[i + 1]
                    combined_total = total + next_g["total_passengers"]
                    # 取较晚的时间作为合并后的发车时间
                    combined_time = next_g["merged_time"]
                    combined_time_min = _time_to_minutes(combined_time)
                    combined_threshold = _get_threshold(combined_time_min, production_mode)

                    if combined_total >= combined_threshold:
                        # ─── 情况2：强制合并成功！ ───
                        vehicles = _calc_vehicles(combined_total)
                        results.append({
                            "source_name": _dedup_join(
                                g["source_names"] + next_g["source_names"]
                            ),
                            "departure_time": combined_time,
                            "route": route,
                            "vehicle_count": vehicles,
                            "total_passengers": combined_total,
                            "rule_type": "merged_forced",  # 标记：强制合并
                        })
                        # 记一条告警，告诉调度员这里做了强制合并
                        forced_merge_alerts.append({
                            "level": "info",
                            "message": (
                                f"{route}线自动强制合并: "
                                f"{g['merged_time']}({total}人) + "
                                f"{next_g['merged_time']}({next_g['total_passengers']}人)"
                            ),
                            "detail": (
                                f"时间差超过15分钟但凑够{combined_threshold}人门槛，"
                                f"自动以{combined_time}发车。"
                                f"合并车间: {', '.join(g['source_names'] + next_g['source_names'])}"
                            )
                        })
                        i += 2      # 跳两组！因为两组都处理了
                        continue    # 跳过本次循环末尾的 i+=1
                    else:
                        # 合并了也不够门槛 → 进入兜底池
                        merged_route = _get_fallback_route(route)
                        if merged_route:
                            # setdefault：如果兜底线路还不存在，先创建池条目
                            pool = fallback_pool.setdefault(merged_route, {
                                "route": merged_route,
                                "departure_time": g["merged_time"],
                                "total_passengers": 0,
                                "source_names": [],
                                "rule_type": "merged_fallback",
                            })
                            pool["total_passengers"] += total
                            # 如果当前时间晚于池里记录的时间，更新时间
                            if time_min > _time_to_minutes(pool["departure_time"]):
                                pool["departure_time"] = g["merged_time"]
                            pool["source_names"].extend(g["source_names"])
                        i += 1
                else:
                    # ─── 情况3：最后一组，没得合并 → 兜底 ───
                    merged_route = _get_fallback_route(route)
                    if merged_route:
                        pool = fallback_pool.setdefault(merged_route, {
                            "route": merged_route,
                            "departure_time": g["merged_time"],
                            "total_passengers": 0,
                            "source_names": [],
                            "rule_type": "merged_fallback",
                        })
                        pool["total_passengers"] += total
                        if time_min > _time_to_minutes(pool["departure_time"]):
                            pool["departure_time"] = g["merged_time"]
                        pool["source_names"].extend(g["source_names"])
                    i += 1

    # ─── 处理兜底池 ───
    # 兜底池里的数据，尝试挂到已有排程上，或者新建排程
    for merged_route, pool in fallback_pool.items():
        # 先找是否已经有该兜底线路的排程
        existing = None
        for r in results:
            if r["route"] == merged_route:
                existing = r
                break

        if existing:
            # 情况A：目标线路已经发了车 → 把兜底的人并进去
            existing["total_passengers"] += pool["total_passengers"]
            # 重新计算车辆数（人多了可能需要加车）
            existing["vehicle_count"] = _calc_vehicles(existing["total_passengers"])
            # 更新来源车间名
            existing["source_name"] = _dedup_join(
                existing["source_name"].split("、") + pool["source_names"]
            )
            # 标记规则类型（如果原来是正常合并，降级为兜底）
            if existing["rule_type"] == "merged_normal":
                existing["rule_type"] = "merged_fallback"
            # 如果兜底池的时间更晚，更新时间
            if _time_to_minutes(pool["departure_time"]) > \
               _time_to_minutes(existing["departure_time"]):
                existing["departure_time"] = pool["departure_time"]
        else:
            # 情况B：目标线路还没发车 → 为兜底池新建一条排程
            total = pool["total_passengers"]
            time_min = _time_to_minutes(pool["departure_time"])
            threshold = _get_threshold(time_min, production_mode)
            if total >= threshold:         # 还要再判断一次门槛
                vehicles = _calc_vehicles(total)
                results.append({
                    "source_name": _dedup_join(pool["source_names"]),
                    "departure_time": pool["departure_time"],
                    "route": merged_route,
                    "vehicle_count": vehicles,
                    "total_passengers": total,
                    "rule_type": "merged_fallback",
                })

    # ─── 收集告警：哪些组最终都没排上 ───
    failed_groups = []
    # 建立"已被排程"的 (车间名, 线路) 集合，用于快速判断
    dispatched_pairs = set()
    for r in results:
        for name in r["source_name"].split("、"):
            dispatched_pairs.add((name, r["route"]))

    # 检查每个上报组：组里的每个车间是否都被排程了
    for route_key, groups in by_route.items():
        for g in groups:
            all_dispatched = all(
                (name, route_key) in dispatched_pairs
                for name in g["source_names"]
            )
            # 如果有车间没有被排程 → 记录为告警
            if not all_dispatched:
                total = g["total_passengers"]
                time_min = _time_to_minutes(g["merged_time"])
                threshold = _get_threshold(time_min, production_mode)
                fallback = _get_fallback_route(route_key)
                failed_groups.append({
                    "level": "warning",     # warning 级别：需要调度员关注
                    "message": f"{g['merged_time']} 班次人数不足",
                    "detail": (
                        f"{', '.join(g['source_names'])} 共 {total} 人，"
                        f"不满足{threshold}人发车门槛，且无法通过强制合并凑够。"
                        f"{'已尝试兜底到' + fallback if fallback else '无兜底线路'}。"
                        f"请调度员手动决策。"
                    ),
                    "route": route_key,
                })

    # 返回两个值：排程列表 和 告警列表（强制合并提醒 + 失败告警）
    return results, forced_merge_alerts + failed_groups


# =============================================================================
# 第六部分：规则C的辅助函数
# =============================================================================

def _get_threshold(time_min: int, production_mode: str) -> int:
    """
    根据发车时间和生产模式，返回发车人数门槛。

    【门槛设计逻辑】
    - 双班模式：每班人少，放宽到 20 人即可发车
    - 单班模式 + ≤21:00：36 人（白天人多，标准高）
    - 单班模式 + >21:00：20 人（夜间人少，放宽）

    【参数】
    time_min:       发车时间的分钟数（如 21:00 = 1260）
    production_mode: "single" 或 "double"
    """
    if production_mode == "double":
        return 20                        # 双班：一律 20 人
    # 单班：21:00 是分界线（21*60 = 1260 分钟）
    return 36 if time_min <= 21 * 60 else 20


def _get_fallback_route(route: str) -> str | None:
    """
    查找某条线路的"兜底合并目标线路"。

    【兜底映射表】（定义在 config.py）
    茶园  + 大石坝 → 全球通
    双龙  + 汉渝   → 双龙
    其他线路 → 无兜底（返回 None）

    【参数】route: 线路名，如 "茶园"
    【返回】兜底目标线路名，或 None
    """
    # FALLBACK_MERGE = {("茶园","大石坝"): "全球通", ("双龙","汉渝"): "双龙"}
    for (r1, r2), target in FALLBACK_MERGE.items():
        if route in (r1, r2):
            return target
    return None


# =============================================================================
# 第七部分：冲突检测（辅助）
# =============================================================================

def _detect_conflicts(entries: list[dict], production_mode: str) -> list[dict]:
    """
    检测"同线路、时间差>15分钟、各自都不足门槛"的冲突场景。

    【什么是冲突？】
    同一条线路，有两个时间段的上报，时间差超过 15 分钟无法合并，
    且各自的人数都不够发车门槛 —— 这就尴尬了，系统需要调度员来决定。

    返回告警列表，供调度员手动决策（合并/取消）。

    【参数】
    entries:         上报条目
    production_mode: 生产模式
    """
    alerts = []

    # 按线路分组
    by_route: dict[str, list[dict]] = {}
    for e in entries:
        by_route.setdefault(e["route"], []).append(e)

    for route, items in by_route.items():
        if len(items) < 2:
            continue  # 只有一条上报，不可能有冲突

        # 按时间排序
        items.sort(key=lambda x: _time_to_minutes(x["off_duty_time"]))

        # 以 15 分钟为界切割成组
        groups = []
        current = [items[0]]
        for item in items[1:]:
            last_t = _time_to_minutes(current[-1]["off_duty_time"])
            this_t = _time_to_minutes(item["off_duty_time"])
            if this_t - last_t <= 15:
                current.append(item)
            else:
                groups.append(current)
                current = [item]
        groups.append(current)

        if len(groups) < 2:
            continue  # 只有一组（全都能合并），无冲突

        # 每组判断是否满足发车门槛
        for g in groups:
            total = sum(e["passenger_count"] for e in g)
            t = _time_to_minutes(g[-1]["off_duty_time"])
            threshold = 20 if (production_mode == "double" or t > 21 * 60) else 36

            if total < threshold:
                # 查找兜底目标
                fallback_target = None
                for (r1, r2), target in FALLBACK_MERGE.items():
                    if route in (r1, r2):
                        fallback_target = target
                        break

                alerts.append({
                    "level": "warning",
                    "message": f"{route}线 {g[-1]['off_duty_time']} 班次人数不足",
                    "route": route,
                    "dep_time": g[-1]['off_duty_time'],
                    "detail": (
                        f"{', '.join(e['source_name'] for e in g)} 共 {total} 人，"
                        f"不满足{threshold}人发车门槛。"
                        f"时间差过大无法与其他车间合并。"
                        f"{'已尝试兜底合并到' + fallback_target if fallback_target else '无兜底规则'}。"
                        f"请调度员手动决策：合并到相邻班次 / 取消发车。"
                    )
                })

    return alerts


# =============================================================================
# 第八部分：主入口 — 完整排程流程
# =============================================================================

def run_scheduler(
    db: Session,
    target_date: str,
    shift_type: str,
    production_mode: str = "single",
    merge_threshold: int = 15,
) -> dict:
    """
    🔥 排程引擎主入口 — 调度员点击「运行排程」时执行的就是这个函数。

    【执行流程（6步）】
    ① 收集上报：从数据库查出该日期+班次的所有有效上报
    ② 分类分离：17:15/非17:15 × 车间/职能
    ③ 规则A：白班时执行17:15固定车（夜班跳过）
    ④ 规则B：时间合并（贪心算法）
    ⑤ 规则C：门槛判断 + 强制合并 + 兜底
    ⑥ 写入数据库：先清旧排程，再写入新排程

    【参数】
    db:              数据库会话
    target_date:     排程日期，如 "2026-06-01"
    shift_type:      班次类型，"白班下班" 或 "夜班下班"
    production_mode: 生产模式，"single" 或 "double"
    merge_threshold: 规则B的合并时间阈值（分钟），默认 15

    【返回】
    {
      schedules_created: 生成了多少条排程,
      total_vehicles:    总共需要多少辆车,
      total_passengers:  总共服务多少人,
      alerts:            告警列表,
      results:           详细排程列表
    }
    """
    # ─── 第1步：收集该日期该班次所有有效上报 ───
    # 查询 Report 表，过滤条件：
    #   - target_date 匹配（如 "2026-06-01"）
    #   - shift_type 匹配（如 "白班下班"）
    #   - is_active == True（未被删除）
    #   - confirmed == True（已确认的，草稿不算）
    all_reports = db.query(Report).filter(
        Report.target_date == target_date,
        Report.shift_type == shift_type,
        Report.is_active == True,
        Report.confirmed == True,
    ).all()

    # ─── 第2步：分类分离 ───
    # 为什么要把上报分成三组？因为每组走不同的规则！
    #   entries_1715_workshop   → 规则A（17:15 + 车间上报 → 可能加车）
    #   entries_non1715         → 规则B+C（非17:15 → 合并 → 门槛判断）
    #   entries_1715_functional → 仅用于信息参考（职能部门不触发排程）
    entries_1715_workshop = []       # 17:15 工艺车间上报
    entries_non1715 = []             # 非17:15 工艺车间上报
    entries_1715_functional = []     # 17:15 职能部门上报

    for r in all_reports:
        # 把ORM对象转成普通字典，方便后续处理
        entry = {
            "source_type": r.source_type,       # "workshop" 或 "functional"
            "source_name": r.source_name,       # 车间名，如 "总装车间"
            "route": r.route,                   # 线路名，如 "茶园"
            "off_duty_time": r.off_duty_time,   # 下班时间，如 "17:15"
            "passenger_count": r.passenger_count, # 乘车人数
        }

        # 分类逻辑：
        if r.off_duty_time == "17:15" and r.route in ROUTES_1715:
            # 17:15 + 固定线路覆盖范围内 → 走规则A
            if r.source_type == "workshop":
                entries_1715_workshop.append(entry)
            else:
                entries_1715_functional.append(entry)
        else:
            # 非17:15 / 或17:15但在固定线路外 → 走规则B+C
            if r.source_type == "workshop":
                entries_non1715.append(entry)
            # 职能部门的非17:15上报在这里被忽略（不参与排程）

    # ─── 第3步：执行规则A ───
    # 关键：仅白班下班才生成17:15固定车！
    # 夜班不需要17:15的车——这是之前修复过的一个bug。
    all_results = []
    if shift_type == "白班下班":
        # extend 把列表的每个元素追加到 all_results
        all_results.extend(rule_a_1715(db, target_date, entries_1715_workshop))

    # ─── 第4-5步：执行规则B+C ───
    forced_merge_alerts = []
    if entries_non1715:
        # 规则B：时间合并
        merged = rule_b_merge_times(entries_non1715, merge_threshold)
        # 规则C：发车判断（返回排程列表 + 告警列表）
        c_results, c_alerts = rule_c_departure(merged, production_mode)
        all_results.extend(c_results)
        forced_merge_alerts.extend(c_alerts)

    # ─── 第6步：写入数据库 ───
    # 6.1 先清除旧排程
    # 为什么先删？因为排程要完全重新生成，不能残留旧数据。
    # is_manual_override == False：只删自动生成的，手动创建的保留。
    db.query(Schedule).filter(
        Schedule.target_date == target_date,
        Schedule.shift_type == shift_type,
        Schedule.is_manual_override == False,
    ).delete()

    # 6.2 写入新排程
    for r in all_results:
        # Schedule(...) 创建一个新的排程记录对象
        # db.add(...) 把它加入数据库会话（此时还没写入磁盘）
        db.add(Schedule(
            target_date=target_date,
            shift_type=shift_type,
            source_name=r["source_name"],
            departure_time=r["departure_time"],
            route=r["route"],
            vehicle_count=r["vehicle_count"],
            total_passengers=r["total_passengers"],
            rule_type=r["rule_type"],
            production_mode=production_mode,
            status="auto_generated",       # 标记为自动生成（vs 手动创建）
        ))

    # 6.3 提交事务 — 此时才真正写入磁盘
    # 如果这里出错，前面所有的操作都会回滚（不会出现半截数据）
    db.commit()

    # ─── 第7步：汇总返回 ───
    total_vehicles = sum(r["vehicle_count"] for r in all_results)
    total_passengers = sum(r["total_passengers"] for r in all_results)

    return {
        "target_date": target_date,
        "shift_type": shift_type,
        "schedules_created": len(all_results),   # 生成了几条排程
        "total_vehicles": total_vehicles,         # 总共几辆车
        "total_passengers": total_passengers,     # 总共多少人
        "alerts": forced_merge_alerts,                # 告警信息
        "results": all_results,                   # 详细排程
    }


# =============================================================================
# 第九部分：预览 — 车间主管提交前的"模拟排程"
# =============================================================================

def preview_for_workshop(
    db: Session,
    target_date: str,
    shift_type: str,
    production_mode: str,
    new_entries: list[dict],
    source_name: str,
    off_duty_time: str | None = None,
) -> dict:
    """
    预览功能：车间主管在提交前，可以预览"如果我提交这个需求，排程会变成什么样"。

    【与 run_scheduler 的区别】
    - run_scheduler：真正写入数据库
    - preview：只模拟计算，不写入任何数据

    【参数】
    new_entries:   车间主管本次要提交的上报数据
    source_name:   车间名（用于从"已有数据"中排除该车间自己的旧数据）
    off_duty_time: 当前编辑批次的下班时间（只排除该批次旧数据，保留本车间其他批次）

    【返回】
    预览结果：预估行程数、预估车辆数、按线路的汇总对比、排程明细
    """
    # ─── 获取已有上报（排除该车间同一日期+班次+下班时间的旧数据）───
    # 使用 off_duty_time 精确排除：同车间同班次但不同下班时间的批次互不影响
    if off_duty_time:
        existing = db.query(Report).filter(
            Report.target_date == target_date,
            Report.shift_type == shift_type,
            Report.is_active == True,
            Report.confirmed == True,
            # 排除该车间同一日期+班次+下班时间的数据（新数据会覆盖这批）
            ~((Report.source_name == source_name) &
              (Report.shift_type == shift_type) &
              (Report.off_duty_time == off_duty_time)),
        ).all()
    else:
        # 兼容旧调用：如果没有传递 off_duty_time，按原逻辑排除整个班次
        existing = db.query(Report).filter(
            Report.target_date == target_date,
            Report.shift_type == shift_type,
            Report.is_active == True,
            Report.confirmed == True,
            ~((Report.source_name == source_name) &
              (Report.shift_type == shift_type)),
        ).all()

    # ─── 汇总其他车间已上报人数 ───
    other_submissions: dict[str, list[dict]] = {}
    for r in existing:
        if r.route not in other_submissions:
            other_submissions[r.route] = []
        other_submissions[r.route].append({
            "source_name": r.source_name,
            "passenger_count": r.passenger_count,
            "off_duty_time": r.off_duty_time,
        })

    # ─── 汇总本次上报人数 ───
    my_summary: dict[str, int] = {}
    for e in new_entries:
        my_summary[e["route"]] = my_summary.get(e["route"], 0) + e["passenger_count"]

    # ─── 构建合并后的全部数据 ───
    all_entries = []
    for r in existing:
        all_entries.append({
            "source_type": r.source_type,
            "source_name": r.source_name,
            "route": r.route,
            "off_duty_time": r.off_duty_time,
            "passenger_count": r.passenger_count,
        })
    for e in new_entries:
        all_entries.append({
            "source_type": e["source_type"],
            "source_name": e["source_name"],
            "route": e["route"],
            "off_duty_time": e["off_duty_time"],
            "passenger_count": e["passenger_count"],
        })

    # ─── 模拟排程（逻辑与 run_scheduler 一致，但不写数据库）───
    entries_1715_w = [
        e for e in all_entries
        if e["off_duty_time"] == "17:15" and e["source_type"] == "workshop"
    ]
    entries_non = [
        e for e in all_entries
        if e["off_duty_time"] != "17:15" and e["source_type"] == "workshop"
    ]

    results = []
    if shift_type == "白班下班":
        results.extend(rule_a_1715(db, target_date, entries_1715_w))
    if entries_non:
        merged = rule_b_merge_times(entries_non)
        c_results, _ = rule_c_departure(merged, production_mode)
        results.extend(c_results)

    # ─── 按线路汇总：本次 vs 其他人 ───
    route_summary = []
    seen_routes = set()
    for route in set(list(my_summary.keys()) + list(other_submissions.keys())):
        if route in seen_routes:
            continue
        seen_routes.add(route)
        mine = my_summary.get(route, 0)
        others_list = other_submissions.get(route, [])
        others = sum(s["passenger_count"] for s in others_list)
        other_sources = list(set(s["source_name"] for s in others_list))
        route_summary.append({
            "route": route,
            "my_count": mine,              # 我报了多少人
            "others_count": others,         # 其他车间报了多少人
            "total_after": mine + others,   # 加起来多少人
            "other_sources": other_sources,  # 哪些其他车间报了
        })

    return {
        "target_date": target_date,
        "shift_type": shift_type,
        "preview": True,                      # 标记：这只是预览
        "estimated_trips": len(results),
        "estimated_vehicles": sum(r["vehicle_count"] for r in results),
        "route_summary": route_summary,
        "results": results,
    }

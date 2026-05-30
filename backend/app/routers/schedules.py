"""排程结果 + PDF 生成"""
from datetime import datetime

from fastapi import APIRouter, Depends, Query, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.auth import require_auth, require_role
from app.database import get_db
from app.models import Schedule, User, FixedVehicle1715
from app.schemas import ScheduleMatrixResponse, ScheduleMatrixRow
from app.config import ALL_ROUTES, ROUTES_1715
from app.services.scheduler import _is_holiday as _holiday_check

router = APIRouter(prefix="/api/schedules", tags=["排程"])


@router.get("")
def get_schedules(
    date: str = Query(...),
    shift: str = Query(None),
    user: User = Depends(require_auth),
    db: Session = Depends(get_db),
):
    """查看排程结果（矩阵格式，对齐 Excel）"""
    query = db.query(Schedule).filter(Schedule.target_date == date)
    if shift:
        query = query.filter(Schedule.shift_type == shift)
        # 夜班不展示17:15固定车（即使数据库有脏数据也过滤掉）
        if shift != "白班下班":
            query = query.filter(Schedule.departure_time != "17:15")

    schedules = query.order_by(Schedule.departure_time, Schedule.route).all()

    # 注入 17:15 固定车（始终显示，除非节假日或被取消）
    is_hol = _holiday_check(date)
    if not is_hol and (not shift or shift == "白班下班"):
        existing_1715 = set()
        for s in schedules:
            if s.departure_time == "17:15" and s.route in ROUTES_1715:
                existing_1715.add(s.route)
        for route in ROUTES_1715:
            if route not in existing_1715:
                fixed = db.query(FixedVehicle1715).filter(
                    FixedVehicle1715.target_date == date,
                    FixedVehicle1715.route == route,
                ).first()
                if fixed is None or not fixed.is_cancelled:
                    # 创建虚拟 Schedule 对象（不写入数据库）
                    class _VirtualSchedule:
                        pass
                    vs = _VirtualSchedule()
                    vs.target_date = date
                    vs.shift_type = "白班下班"
                    vs.source_name = "数智工厂固定车"
                    vs.departure_time = "17:15"
                    vs.route = route
                    vs.vehicle_count = 1
                    vs.total_passengers = 0
                    vs.rule_type = "fixed_1715_base"
                    vs.production_mode = "single"
                    schedules.append(vs)

    if not schedules:
        return {"target_date": date, "shift_type": shift, "routes": ALL_ROUTES, "rows": []}

    # 按班次分组
    shift_types = list(set(s.shift_type for s in schedules))

    result = {}
    for st in shift_types:
        st_schedules = [s for s in schedules if s.shift_type == st]
        production_mode = st_schedules[0].production_mode if st_schedules else "single"

        # 构建行：按发车时间分组（同时间多车间合并为一行）
        from collections import defaultdict
        rows_by_time: dict[str, dict] = defaultdict(lambda: {"sources": [], "vehicles": defaultdict(int), "passengers": 0})
        for s in st_schedules:
            t = s.departure_time
            if s.source_name not in rows_by_time[t]["sources"]:
                rows_by_time[t]["sources"].append(s.source_name)
            rows_by_time[t]["vehicles"][s.route] = max(
                rows_by_time[t]["vehicles"].get(s.route, 0), s.vehicle_count
            )
            rows_by_time[t]["passengers"] += (s.total_passengers or 0)

        rows = []
        for dep_time in sorted(rows_by_time.keys()):
            data = rows_by_time[dep_time]
            # 去重：逐个车间名拆分排重
            all_names = []
            for src in data["sources"]:
                for name in src.split("、") if src else [src]:
                    name = name.strip()
                    if name and name not in all_names:
                        all_names.append(name)
            rows.append(ScheduleMatrixRow(
                source_name="、".join(all_names),
                departure_time=dep_time,
                vehicles=dict(data["vehicles"]),
                total_passengers=data["passengers"],
            ))

        result[st] = ScheduleMatrixResponse(
            target_date=date,
            shift_type=st,
            production_mode=production_mode,
            routes=ALL_ROUTES,
            rows=rows,
        )

    # 如果只查一个班次，直接返回
    if shift and shift in result:
        return result[shift]

    return result


def _register_chinese_fonts():
    """注册中文字体"""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    import os

    font_paths = [
        ("SimHei", "C:/Windows/Fonts/simhei.ttf"),
        ("SimSun", "C:/Windows/Fonts/simsun.ttc"),
    ]
    for name, path in font_paths:
        if os.path.exists(path):
            try:
                pdfmetrics.registerFont(TTFont(name, path))
            except Exception:
                pass


def _chinese_str(c, x, y, text, font="SimHei", size=10):
    """安全绘制中文字符串"""
    try:
        c.setFont(font, size)
    except Exception:
        c.setFont("Helvetica", size)
    c.drawString(x, y, text)


@router.get("/pdf")
def download_pdf(
    date: str = Query(...),
    user: User = Depends(require_role("dispatcher")),
    db: Session = Depends(get_db),
):
    """下载 PDF 车辆需求单"""
    schedules = db.query(Schedule).filter(
        Schedule.target_date == date
    ).order_by(Schedule.departure_time, Schedule.route).all()

    if not schedules:
        raise HTTPException(status_code=404, detail="该日期无排程数据")

    _register_chinese_fonts()

    from io import BytesIO
    from reportlab.pdfgen import canvas
    from reportlab.lib.pagesizes import A4, landscape

    buffer = BytesIO()
    c = canvas.Canvas(buffer, pagesize=landscape(A4))
    w, h = landscape(A4)

    # 标题
    _chinese_str(c, 40, h - 40, "数智工厂交通车需求单", size=18)
    _chinese_str(c, 40, h - 65, f"日期: {date}       生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M')}", size=11)
    _chinese_str(c, 40, h - 85, "（请交通车外包公司按以下需求安排车辆）", size=9)

    shift_types = list(set(s.shift_type for s in schedules))

    y = h - 115
    col_widths = [35, 55, 55, 120, 50, 50, 60]
    headers = ["序号", "发车时间", "线路", "服务车间", "车辆数", "乘车人数", "备注"]

    for st in shift_types:
        st_schedules = [s for s in schedules if s.shift_type == st]

        # 班次标题
        _chinese_str(c, 40, y, f"班次: {st}", size=12)
        y -= 22

        # 表头
        x = 40
        for hdr, cw in zip(headers, col_widths):
            _chinese_str(c, x, y, hdr, size=9)
            x += cw
        y -= 18

        # 数据行
        for idx, s in enumerate(st_schedules, 1):
            x = 40
            rule_label = {"fixed_1715_base": "17:15固定车", "fixed_1715_extra": "17:15加车",
                          "merged_normal": "合并后发车", "merged_fallback": "兜底合并"}.get(s.rule_type, s.rule_type)
            values = [
                str(idx), s.departure_time, s.route,
                s.source_name[:18], str(s.vehicle_count),
                str(s.total_passengers), rule_label
            ]
            for val, cw in zip(values, col_widths):
                _chinese_str(c, x, y, val, size=9)
                x += cw
            y -= 16
            if y < 60:
                c.showPage()
                y = h - 40

        y -= 14

    # 底部
    total_v = sum(s.vehicle_count for s in schedules)
    total_p = sum(s.total_passengers for s in schedules)
    _chinese_str(c, 40, y, f"合计: {len(schedules)} 趟行程, {total_v} 辆车, 预计 {total_p} 人", size=11)
    y -= 30
    _chinese_str(c, 40, y, f"签发人: ___________    日期: ___________", size=11)

    c.save()
    buffer.seek(0)

    return StreamingResponse(
        buffer,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=shuttle_{date}.pdf"}
    )

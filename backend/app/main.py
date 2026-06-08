"""FastAPI 入口"""
import os
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.database import engine, Base
from app.routers import auth, reports, schedules, dispatcher, employee, driver

# 建表
Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="数智工厂交通车自动排程助手",
    description="工厂下班通勤班车自动排程系统",
    version="0.1.0",
)

# CORS — 允许前端跨域
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 注册路由
app.include_router(auth.router)
app.include_router(reports.router)
app.include_router(schedules.router)
app.include_router(dispatcher.router)
app.include_router(employee.router)
app.include_router(driver.router)


@app.get("/api/health")
def health_check():
    """健康检查"""
    return {"status": "ok", "service": "shuttle-scheduler"}


# 托管前端静态文件（dist 目录）
# __file__ = backend/app/main.py → 上溯3层到项目根目录
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DIST_DIR = os.path.join(_PROJECT_ROOT, "frontend", "dist")
if os.path.isdir(DIST_DIR):
    # 先挂载静态资源（JS/CSS/图片等）
    assets_dir = os.path.join(DIST_DIR, "assets")
    if os.path.isdir(assets_dir):
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")
    # SPA 回退：所有非 API 路径返回 index.html
    from starlette.responses import FileResponse

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str):
        """所有非 API 路径返回前端 SPA 入口"""
        file_path = os.path.join(DIST_DIR, full_path)
        if full_path and os.path.isfile(file_path):
            return FileResponse(file_path)
        return FileResponse(os.path.join(DIST_DIR, "index.html"))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)

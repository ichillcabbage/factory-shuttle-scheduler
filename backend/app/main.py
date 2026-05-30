"""FastAPI 入口"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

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


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)

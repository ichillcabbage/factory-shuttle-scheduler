# 数智工厂交通车自动排程助手

工厂下班通勤班车自动排程系统。车间主管上报各线路乘车人数 → 系统自动根据排程规则算出车辆需求 → 生成车辆需求单给外包公司。

## 快速开始

### 环境要求
- Python 3.10+
- Node.js 18+

### 1. 启动后端

```bash
cd backend
pip install -r requirements.txt
python -m app.seed          # 初始化种子数据（仅首次）
uvicorn app.main:app --reload --port 8000
```

API 文档自动生成在 http://localhost:8000/docs

### 2. 启动前端

```bash
cd frontend
npm install
npm run dev                 # http://localhost:3000
```

### 3. 演示账号

| 角色 | 用户名 | 密码 |
|------|--------|------|
| 车间主管 | zongzhuang | 123456 |
| 车间主管 | tuzhuang | 123456 |
| 调度员 | diaodu | 123456 |
| 员工 | employee1 | 123456 |
| 司机 | driver1 | 123456 |

所有账号密码均为 `123456`。

## 排程规则

### 规则优先级

1. **17:15 固定班次** — 6条线路各1辆固定车，仅节假日自动取消；车间上报满20人触发加车
2. **非17:15时间合并** — 同线路下班时间差≤15分钟自动合并
3. **通用发车/兜底** — 常规≥36人/夜间≥20人发车；不足时按规则合并或取消

### 车辆计算

- 单车载客48人
- 超出48人后每多出≥24人加1辆
- 例：72人=2辆，120人=3辆

## 项目结构

```
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI 入口
│   │   ├── models.py            # 数据模型（6张表）
│   │   ├── schemas.py           # Pydantic 模型
│   │   ├── auth.py              # JWT 认证
│   │   ├── seed.py              # 种子数据
│   │   ├── routers/             # API 路由
│   │   │   ├── auth.py          # 登录
│   │   │   ├── reports.py       # 上报
│   │   │   ├── schedules.py     # 排程结果 + PDF
│   │   │   ├── dispatcher.py    # 调度员
│   │   │   ├── employee.py      # 员工
│   │   │   └── driver.py        # 司机
│   │   └── services/
│   │       └── scheduler.py     # 排程规则引擎
│   └── tests/
│       └── test_scheduler.py    # 算法测试
├── frontend/
│   └── src/
│       ├── pages/               # 按角色分页面
│       ├── hooks/               # useAuth
│       └── App.tsx
└── README.md
```

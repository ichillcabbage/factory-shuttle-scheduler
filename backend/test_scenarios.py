# -*- coding: utf-8 -*-
"""测试场景数据生成 | python test_scenarios.py"""
import requests

BASE = "http://localhost:8000"

def login(user, pwd="123456"):
    r = requests.post(f"{BASE}/api/auth/login", json={"username": user, "password": pwd})
    return r.json()["access_token"]

def api(token, method, path, **kwargs):
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    if method == "GET":
        return requests.get(f"{BASE}{path}", headers=headers, params=kwargs).json()
    elif method == "DELETE":
        return requests.delete(f"{BASE}{path}", headers=headers, params=kwargs).json()
    else:
        return requests.post(f"{BASE}{path}", headers=headers, json=kwargs).json()

def submit_report(token, date, shift, off_time, mode, routes_dict):
    routes = [{"route": k, "passenger_count": v} for k, v in routes_dict.items() if v > 0]
    return api(token, "POST", "/api/reports/submit",
               target_date=date, shift_type=shift, off_duty_time=off_time,
               production_mode=mode, routes=routes, notes="")

def schedules(token, date, shift):
    return api(token, "GET", "/api/schedules", date=date, shift=shift)

# ============================================================
print("Generating test data...")

d_token = login("diaodu")
z_token = login("zongzhuang")
h_token = login("hanjie")
t_token = login("tuzhuang")
c_token = login("chongya")

DATE = "2026-06-01"
WHITE = "白班下班"
NIGHT = "夜班下班"

# Clean
for d in ["2026-05-30", "2026-05-31", "2026-06-01"]:
    for s in [WHITE, NIGHT]:
        api(d_token, "DELETE", "/api/dispatcher/reports", date=d, shift=s)
        api(d_token, "DELETE", "/api/dispatcher/schedules", date=d, shift=s)
        api(d_token, "DELETE", "/api/dispatcher/schedule-lock", date=d, shift=s)
api(d_token, "PUT", "/api/dispatcher/production-mode", target_date=DATE, mode="single")
print("[OK] Cleaned old data, set single mode")

# Scenario 1
print("[S1] zongzhuang: WHITE 18:00 Chayuan 50")
submit_report(z_token, DATE, WHITE, "18:00", "single", {"茶园": 50})

# Scenario 2
print("[S2] hanjie: WHITE 18:10 Chayuan 30")
submit_report(h_token, DATE, WHITE, "18:10", "single", {"茶园": 30})
print("[S2] tuzhuang: WHITE 18:08 Chayuan 20")
submit_report(t_token, DATE, WHITE, "18:08", "single", {"茶园": 20})

# Scenario 3
print("[S3] chongya: WHITE 20:30 Chayuan 10 (below threshold)")
submit_report(c_token, DATE, WHITE, "20:30", "single", {"茶园": 10})

# Scenario 5 prep
print("[S5] zongzhuang: NIGHT 08:00 Shiping 50 + Muer 30")
submit_report(z_token, DATE, NIGHT, "08:00", "single", {"石坪": 50, "木耳": 30})

print("\n[DONE] All test data generated!")
print("=" * 60)
print()
print("Now open http://localhost:3000 and verify step by step:")
print()
print("--" * 30)
print("SCENARIO 1: Single workshop -> basic schedule")
print("--" * 30)
print("  [Employee] login: employee1 / 123456")
print(f"  date={DATE}, shift={WHITE}")
print("  EXPECT:")
print("    17:15: 6 fixed routes (Chayuan/Dashiba/Xiqu/Shuanglong/Muer/Shiping, 1 car each)")
print("    18:00: Chayuan 1 car, source=zongzhuang, 50 ppl")
print()
print("--" * 30)
print("SCENARIO 2: Multi-workshop time-merge (Rule B)")
print("--" * 30)
print("  [Employee] same query (refresh)")
print("  EXPECT: ONE row at 18:00 Chayuan")
print("    source = 3 workshops merged")
print("    50+30+20 = 100 ppl, 3 cars (ceil(100/48))")
print()
print("--" * 30)
print("SCENARIO 3: Insufficient passengers -> alert")
print("--" * 30)
print("  [Dispatcher] login: diaodu / 123456")
print(f"  date={DATE}, shift={WHITE}")
print("  EXPECT: alert panel shows Chayuan 10ppl < 36 threshold")
print("  [Employee] chongya 20:30 may NOT appear (below threshold)")
print()
print("--" * 30)
print("SCENARIO 4: Dispatcher deletes report -> schedule auto-updates")
print("--" * 30)
print("  [Dispatcher] Reports tab -> delete chongya's report")
print("  [Employee] refresh -> chongya-related rows gone")
print()
print("--" * 30)
print("SCENARIO 5: Supervisor self-deletes from history")
print("--" * 30)
print("  [Supervisor] login: zongzhuang / 123456")
print(f"  History tab -> {DATE} {NIGHT} -> DELETE")
print("  [Verify] Click Query again -> row disappears")
print("  [Employee] NIGHT query -> Shiping/Muer gone (only 17:15 fixed remain)")
print()
print("--" * 30)
print("SCENARIO 6: Clear all schedules")
print("--" * 30)
print("  [Dispatcher] click Clear Schedules for WHITE")
print("  [Employee] WHITE query -> only 6 rows of 17:15 fixed")
print()
print("=" * 60)
print("Verification steps above. Take your time checking each one.")

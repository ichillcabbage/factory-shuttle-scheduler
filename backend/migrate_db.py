"""
数据库迁移脚本：更新 reports 表的唯一约束
=============================================
将唯一约束从 (source_type, source_name, shift_type, route, target_date)
改为 (source_type, source_name, shift_type, route, target_date, off_duty_time)

支持同一班次多次申报（不同下班时间互不覆盖）
"""

import sqlite3
import os
import shutil
import sys
from datetime import datetime

# Fix Windows console encoding
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shuttle.db")


def migrate():
    # 1. Backup database
    backup_path = DB_PATH + f".backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    shutil.copy2(DB_PATH, backup_path)
    print(f"[OK] Database backed up to: {backup_path}")

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    # 2. Check current constraint
    cursor.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='reports'")
    old_sql = cursor.fetchone()[0]
    print(f"\nCurrent reports table:\n{old_sql}")

    # 3. Start transaction
    cursor.execute("BEGIN TRANSACTION")

    try:
        # 4. Create new table with updated constraint
        cursor.execute("""
            CREATE TABLE reports_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_type VARCHAR(20) NOT NULL,
                source_name VARCHAR(100) NOT NULL,
                shift_type VARCHAR(30) NOT NULL,
                route VARCHAR(50) NOT NULL,
                off_duty_time VARCHAR(10) NOT NULL,
                passenger_count INTEGER NOT NULL DEFAULT 0,
                target_date VARCHAR(20) NOT NULL,
                production_mode VARCHAR(20) NOT NULL DEFAULT 'single',
                submitted_by INTEGER NOT NULL REFERENCES users(id),
                confirmed BOOLEAN DEFAULT 0,
                is_active BOOLEAN DEFAULT 1,
                submitted_at VARCHAR(30),
                notes TEXT DEFAULT '',
                UNIQUE(source_type, source_name, shift_type, route, target_date, off_duty_time)
            )
        """)

        # 5. Create indexes
        cursor.execute("CREATE INDEX IF NOT EXISTS ix_reports_source_type ON reports_new(source_type)")
        cursor.execute("CREATE INDEX IF NOT EXISTS ix_reports_shift_type ON reports_new(shift_type)")
        cursor.execute("CREATE INDEX IF NOT EXISTS ix_reports_route ON reports_new(route)")
        cursor.execute("CREATE INDEX IF NOT EXISTS ix_reports_target_date ON reports_new(target_date)")

        # 6. Copy data
        cursor.execute("""
            INSERT INTO reports_new (
                id, source_type, source_name, shift_type, route, off_duty_time,
                passenger_count, target_date, production_mode, submitted_by,
                confirmed, is_active, submitted_at, notes
            )
            SELECT
                id, source_type, source_name, shift_type, route, off_duty_time,
                passenger_count, target_date, production_mode, submitted_by,
                confirmed, is_active, submitted_at, notes
            FROM reports
        """)

        # 7. Drop old table
        cursor.execute("DROP TABLE reports")

        # 8. Rename new table
        cursor.execute("ALTER TABLE reports_new RENAME TO reports")

        # 9. Commit
        conn.commit()
        print("[OK] Migration successful! Unique constraint now includes off_duty_time.")

    except Exception as e:
        conn.rollback()
        print(f"[FAIL] Migration failed: {e}")
        print(f"       Database unchanged, backup at: {backup_path}")
        raise
    finally:
        conn.close()

    # 10. Verify
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='reports'")
    new_sql = cursor.fetchone()[0]
    print(f"\nNew reports table:\n{new_sql}")
    conn.close()


if __name__ == "__main__":
    migrate()

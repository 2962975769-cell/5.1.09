import sqlite3
import os
from datetime import datetime, timedelta
import json
from typing import List, Dict, Optional, Tuple


class DatabaseManager:
    def __init__(self, db_path: str = None):
        if db_path is None:
            db_path = os.path.join(os.path.dirname(__file__), 'smart_workspace.db')
        self.db_path = db_path
        self.init_database()

    def get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def init_database(self):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS workstations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                floor INTEGER NOT NULL,
                zone TEXT NOT NULL,
                x_pos INTEGER NOT NULL,
                y_pos INTEGER NOT NULL,
                has_monitor INTEGER DEFAULT 1,
                has_keyboard INTEGER DEFAULT 1,
                has_mouse INTEGER DEFAULT 1,
                is_available INTEGER DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                email TEXT,
                department TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS reservations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                workstation_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                start_time TIMESTAMP NOT NULL,
                end_time TIMESTAMP NOT NULL,
                status TEXT DEFAULT 'active',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (workstation_id) REFERENCES workstations (id),
                FOREIGN KEY (user_id) REFERENCES users (id)
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS environment_data (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                workstation_id INTEGER NOT NULL,
                temperature REAL NOT NULL,
                humidity REAL NOT NULL,
                noise_level REAL DEFAULT 0,
                brightness REAL DEFAULT 0,
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (workstation_id) REFERENCES workstations (id)
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS usage_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                workstation_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                date DATE NOT NULL,
                hour INTEGER NOT NULL,
                duration_minutes INTEGER DEFAULT 0,
                FOREIGN KEY (workstation_id) REFERENCES workstations (id),
                FOREIGN KEY (user_id) REFERENCES users (id)
            )
        ''')

        conn.commit()

        cursor.execute('SELECT COUNT(*) FROM workstations')
        if cursor.fetchone()[0] == 0:
            self._init_sample_workstations(cursor)

        cursor.execute('SELECT COUNT(*) FROM users')
        if cursor.fetchone()[0] == 0:
            self._init_sample_users(cursor)

        conn.commit()
        conn.close()

    def _init_sample_workstations(self, cursor):
        workstations = [
            ('A-01', 1, 'A区', 1, 1), ('A-02', 1, 'A区', 2, 1), ('A-03', 1, 'A区', 3, 1),
            ('A-04', 1, 'A区', 1, 2), ('A-05', 1, 'A区', 2, 2), ('A-06', 1, 'A区', 3, 2),
            ('B-01', 1, 'B区', 1, 4), ('B-02', 1, 'B区', 2, 4), ('B-03', 1, 'B区', 3, 4),
            ('B-04', 1, 'B区', 1, 5), ('B-05', 1, 'B区', 2, 5), ('B-06', 1, 'B区', 3, 5),
            ('C-01', 2, 'C区', 1, 1), ('C-02', 2, 'C区', 2, 1), ('C-03', 2, 'C区', 3, 1),
            ('C-04', 2, 'C区', 1, 2), ('C-05', 2, 'C区', 2, 2), ('C-06', 2, 'C区', 3, 2),
        ]
        for ws in workstations:
            cursor.execute('''
                INSERT INTO workstations (name, floor, zone, x_pos, y_pos)
                VALUES (?, ?, ?, ?, ?)
            ''', ws)

    def _init_sample_users(self, cursor):
        users = [
            ('admin', '管理员', 'admin@company.com', 'IT部'),
            ('zhangsan', '张三', 'zhangsan@company.com', '研发部'),
            ('lisi', '李四', 'lisi@company.com', '产品部'),
            ('wangwu', '王五', 'wangwu@company.com', '市场部'),
            ('zhaoliu', '赵六', 'zhaoliu@company.com', '财务部'),
        ]
        for user in users:
            cursor.execute('''
                INSERT INTO users (username, name, email, department)
                VALUES (?, ?, ?, ?)
            ''', user)

    def get_all_workstations(self) -> List[Dict]:
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM workstations ORDER BY floor, name')
        workstations = [dict(row) for row in cursor.fetchall()]
        conn.close()
        return workstations

    def get_workstation_by_id(self, ws_id: int) -> Optional[Dict]:
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM workstations WHERE id = ?', (ws_id,))
        row = cursor.fetchone()
        conn.close()
        return dict(row) if row else None

    def get_workstation_by_name(self, name: str) -> Optional[Dict]:
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM workstations WHERE name = ?', (name,))
        row = cursor.fetchone()
        conn.close()
        return dict(row) if row else None

    def update_workstation_status(self, ws_id: int, is_available: bool):
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('UPDATE workstations SET is_available = ? WHERE id = ?',
                       (1 if is_available else 0, ws_id))
        conn.commit()
        conn.close()

    def get_all_users(self) -> List[Dict]:
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM users ORDER BY name')
        users = [dict(row) for row in cursor.fetchall()]
        conn.close()
        return users

    def get_user_by_id(self, user_id: int) -> Optional[Dict]:
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM users WHERE id = ?', (user_id,))
        row = cursor.fetchone()
        conn.close()
        return dict(row) if row else None

    def get_user_by_username(self, username: str) -> Optional[Dict]:
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM users WHERE username = ?', (username,))
        row = cursor.fetchone()
        conn.close()
        return dict(row) if row else None

    def create_reservation(self, workstation_id: int, user_id: int,
                            start_time: datetime, end_time: datetime) -> int:
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO reservations (workstation_id, user_id, start_time, end_time, status)
            VALUES (?, ?, ?, ?, 'active')
        ''', (workstation_id, user_id, start_time.isoformat(), end_time.isoformat()))
        reservation_id = cursor.lastrowid
        
        cursor.execute('UPDATE workstations SET is_available = 0 WHERE id = ?', (workstation_id,))
        
        conn.commit()
        conn.close()
        return reservation_id

    def cancel_reservation(self, reservation_id: int):
        conn = self.get_connection()
        cursor = conn.cursor()
        
        cursor.execute('SELECT workstation_id FROM reservations WHERE id = ?', (reservation_id,))
        row = cursor.fetchone()
        if row:
            ws_id = row[0]
            cursor.execute('UPDATE reservations SET status = "cancelled" WHERE id = ?', (reservation_id,))
            cursor.execute('UPDATE workstations SET is_available = 1 WHERE id = ?', (ws_id,))
        
        conn.commit()
        conn.close()

    def get_active_reservations(self) -> List[Dict]:
        conn = self.get_connection()
        cursor = conn.cursor()
        now = datetime.now().isoformat()
        cursor.execute('''
            SELECT r.*, w.name as workstation_name, u.name as user_name
            FROM reservations r
            JOIN workstations w ON r.workstation_id = w.id
            JOIN users u ON r.user_id = u.id
            WHERE r.status = 'active' AND r.end_time > ?
            ORDER BY r.start_time
        ''', (now,))
        reservations = [dict(row) for row in cursor.fetchall()]
        conn.close()
        return reservations

    def get_reservation_by_workstation(self, ws_id: int) -> Optional[Dict]:
        conn = self.get_connection()
        cursor = conn.cursor()
        now = datetime.now().isoformat()
        cursor.execute('''
            SELECT r.*, w.name as workstation_name, u.name as user_name
            FROM reservations r
            JOIN workstations w ON r.workstation_id = w.id
            JOIN users u ON r.user_id = u.id
            WHERE r.workstation_id = ? AND r.status = 'active' AND r.end_time > ?
            ORDER BY r.start_time DESC
            LIMIT 1
        ''', (ws_id, now))
        row = cursor.fetchone()
        conn.close()
        return dict(row) if row else None

    def add_environment_data(self, workstation_id: int, temperature: float,
                              humidity: float, noise_level: float = 0, brightness: float = 0):
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO environment_data (workstation_id, temperature, humidity, noise_level, brightness)
            VALUES (?, ?, ?, ?, ?)
        ''', (workstation_id, temperature, humidity, noise_level, brightness))
        conn.commit()
        conn.close()

    def get_latest_environment_data(self, workstation_id: int) -> Optional[Dict]:
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('''
            SELECT * FROM environment_data
            WHERE workstation_id = ?
            ORDER BY timestamp DESC
            LIMIT 1
        ''', (workstation_id,))
        row = cursor.fetchone()
        conn.close()
        return dict(row) if row else None

    def get_environment_history(self, workstation_id: int, hours: int = 24) -> List[Dict]:
        conn = self.get_connection()
        cursor = conn.cursor()
        since = (datetime.now() - timedelta(hours=hours)).isoformat()
        cursor.execute('''
            SELECT * FROM environment_data
            WHERE workstation_id = ? AND timestamp > ?
            ORDER BY timestamp
        ''', (workstation_id, since))
        data = [dict(row) for row in cursor.fetchall()]
        conn.close()
        return data

    def add_usage_history(self, workstation_id: int, user_id: int,
                          date: datetime.date, hour: int, duration_minutes: int):
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO usage_history (workstation_id, user_id, date, hour, duration_minutes)
            VALUES (?, ?, ?, ?, ?)
        ''', (workstation_id, user_id, date.isoformat(), hour, duration_minutes))
        conn.commit()
        conn.close()

    def get_usage_statistics(self, days: int = 30) -> Dict:
        conn = self.get_connection()
        cursor = conn.cursor()
        since = (datetime.now() - timedelta(days=days)).date().isoformat()
        
        cursor.execute('''
            SELECT w.name, COUNT(*) as usage_count, SUM(uh.duration_minutes) as total_minutes
            FROM usage_history uh
            JOIN workstations w ON uh.workstation_id = w.id
            WHERE uh.date >= ?
            GROUP BY w.id
            ORDER BY usage_count DESC
        ''', (since,))
        workstation_stats = [dict(row) for row in cursor.fetchall()]
        
        cursor.execute('''
            SELECT hour, SUM(duration_minutes) as total_minutes
            FROM usage_history
            WHERE date >= ?
            GROUP BY hour
            ORDER BY hour
        ''', (since,))
        hourly_stats = {row[0]: row[1] for row in cursor.fetchall()}
        
        cursor.execute('''
            SELECT strftime('%w', date) as day_of_week, SUM(duration_minutes) as total_minutes
            FROM usage_history
            WHERE date >= ?
            GROUP BY day_of_week
            ORDER BY day_of_week
        ''', (since,))
        daily_stats = {int(row[0]): row[1] for row in cursor.fetchall()}
        
        conn.close()
        
        return {
            'workstation_stats': workstation_stats,
            'hourly_stats': hourly_stats,
            'daily_stats': daily_stats
        }

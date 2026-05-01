import os
from typing import Dict, Tuple, List


class DatabaseConfig:
    DB_NAME = 'smart_workspace.db'
    
    @classmethod
    def get_db_path(cls) -> str:
        return os.path.join(os.path.dirname(__file__), cls.DB_NAME)
    
    TABLES = {
        'workstations': '''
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
        ''',
        'users': '''
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                email TEXT,
                department TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''',
        'reservations': '''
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
        ''',
        'environment_data': '''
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
        ''',
        'usage_history': '''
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
        '''
    }


class SampleDataConfig:
    DEFAULT_WORKSTATIONS = [
        {'name': 'A-01', 'floor': 1, 'zone': 'A区', 'x': 1, 'y': 1},
        {'name': 'A-02', 'floor': 1, 'zone': 'A区', 'x': 2, 'y': 1},
        {'name': 'A-03', 'floor': 1, 'zone': 'A区', 'x': 3, 'y': 1},
        {'name': 'A-04', 'floor': 1, 'zone': 'A区', 'x': 1, 'y': 2},
        {'name': 'A-05', 'floor': 1, 'zone': 'A区', 'x': 2, 'y': 2},
        {'name': 'A-06', 'floor': 1, 'zone': 'A区', 'x': 3, 'y': 2},
        {'name': 'B-01', 'floor': 1, 'zone': 'B区', 'x': 1, 'y': 4},
        {'name': 'B-02', 'floor': 1, 'zone': 'B区', 'x': 2, 'y': 4},
        {'name': 'B-03', 'floor': 1, 'zone': 'B区', 'x': 3, 'y': 4},
        {'name': 'B-04', 'floor': 1, 'zone': 'B区', 'x': 1, 'y': 5},
        {'name': 'B-05', 'floor': 1, 'zone': 'B区', 'x': 2, 'y': 5},
        {'name': 'B-06', 'floor': 1, 'zone': 'B区', 'x': 3, 'y': 5},
        {'name': 'C-01', 'floor': 2, 'zone': 'C区', 'x': 1, 'y': 1},
        {'name': 'C-02', 'floor': 2, 'zone': 'C区', 'x': 2, 'y': 1},
        {'name': 'C-03', 'floor': 2, 'zone': 'C区', 'x': 3, 'y': 1},
        {'name': 'C-04', 'floor': 2, 'zone': 'C区', 'x': 1, 'y': 2},
        {'name': 'C-05', 'floor': 2, 'zone': 'C区', 'x': 2, 'y': 2},
        {'name': 'C-06', 'floor': 2, 'zone': 'C区', 'x': 3, 'y': 2},
    ]
    
    DEFAULT_USERS = [
        {'username': 'admin', 'name': '管理员', 'email': 'admin@company.com', 'department': 'IT部'},
        {'username': 'zhangsan', 'name': '张三', 'email': 'zhangsan@company.com', 'department': '研发部'},
        {'username': 'lisi', 'name': '李四', 'email': 'lisi@company.com', 'department': '产品部'},
        {'username': 'wangwu', 'name': '王五', 'email': 'wangwu@company.com', 'department': '市场部'},
        {'username': 'zhaoliu', 'name': '赵六', 'email': 'zhaoliu@company.com', 'department': '财务部'},
    ]


class SensorConfig:
    BASE_VALUES = {
        'temperature': 24.0,
        'humidity': 50.0,
        'noise': 30.0,
        'brightness': 500.0
    }
    
    VARIATION_RANGES = {
        'temperature': (-2.0, 2.0),
        'humidity': (-10.0, 10.0),
        'noise': (-5.0, 5.0),
        'brightness': (-100.0, 100.0)
    }
    
    RANDOM_NOISE_RANGES = {
        'temperature': (-0.3, 0.3),
        'humidity': (-2.0, 2.0),
        'noise': (-3.0, 3.0),
        'brightness': (-50.0, 50.0)
    }
    
    VALUE_LIMITS = {
        'temperature': (18.0, 30.0),
        'humidity': (30.0, 80.0),
        'noise': (20.0, 80.0),
        'brightness': (50.0, 1000.0)
    }
    
    UPDATE_INTERVAL_MS = 5000


class ComfortConfig:
    WEIGHTS = {
        'temperature': 0.35,
        'humidity': 0.25,
        'noise': 0.25,
        'brightness': 0.15
    }
    
    OPTIMAL_RANGES = {
        'temperature': (22.0, 25.0),
        'humidity': (45.0, 65.0),
        'noise': (0.0, 35.0),
        'brightness': (300.0, 700.0)
    }
    
    ACCEPTABLE_RANGES = {
        'temperature': (20.0, 27.0),
        'humidity': (35.0, 75.0),
        'noise': (0.0, 50.0),
        'brightness': (100.0, 900.0)
    }


class PeakPredictionConfig:
    HOURLY_PATTERN_WEEKDAY = {
        0: 0.05, 1: 0.05, 2: 0.05, 3: 0.05, 4: 0.05, 5: 0.08,
        6: 0.1, 7: 0.2, 8: 0.5, 9: 1.0, 10: 1.0, 11: 1.0,
        12: 0.6, 13: 0.6, 14: 0.9, 15: 0.9, 16: 0.9, 17: 0.6,
        18: 0.4, 19: 0.2, 20: 0.1, 21: 0.05, 22: 0.05, 23: 0.05
    }
    
    DAILY_FACTORS = {
        0: 1.0,
        1: 0.95,
        2: 0.9,
        3: 0.85,
        4: 0.8,
        5: 0.3,
        6: 0.15
    }
    
    PEAK_THRESHOLD = 0.6
    HIGH_INTENSITY_THRESHOLD = 0.8
    MEDIUM_INTENSITY_THRESHOLD = 0.5


class RecommendationConfig:
    SCORE_WEIGHTS = {
        'comfort': 0.4,
        'preference': 0.3,
        'peak': 0.15,
        'equipment': 0.15
    }
    
    PREFERENCE_TEMPERATURE = {
        'cool': (20.0, 23.0),
        'normal': (22.0, 25.0),
        'warm': (24.0, 27.0)
    }
    
    PREFERENCE_NOISE = {
        'low': 30.0,
        'medium': 40.0,
        'high': 55.0
    }
    
    PREFERENCE_BRIGHTNESS = {
        'dark': (100.0, 400.0),
        'medium': (300.0, 600.0),
        'bright': (500.0, 900.0)
    }
    
    EQUIPMENT_PENALTY = 33.0


class UIConfig:
    WINDOW_MIN_SIZE = (1200, 800)
    
    WORKSTATION_WIDGET_SIZE = {
        'min': (100, 80),
        'max': (120, 100)
    }
    
    COLORS = {
        'status_available_high': (34, 197, 94),
        'status_available_medium': (162, 238, 145),
        'status_available_low': (255, 193, 7),
        'status_available_poor': (220, 53, 69),
        'status_occupied': (220, 53, 69),
        'text_white': (255, 255, 255),
        'border': (50, 50, 50),
        'success': (76, 175, 80),
        'warning': (255, 193, 7),
        'error': (220, 53, 69),
        'info': (25, 118, 210),
        'primary': (25, 118, 210)
    }
    
    COMFORT_LEVELS = [
        (80, '非常舒适', 'success'),
        (60, '比较舒适', 'success'),
        (40, '一般', 'warning'),
        (0, '不太舒适', 'error')
    ]
    
    STYLESHEET = """
        QMainWindow {
            background-color: #f5f5f5;
        }
        QTabWidget::pane {
            border: 1px solid #ddd;
            border-radius: 4px;
        }
        QTabBar::tab {
            background-color: #e0e0e0;
            padding: 8px 16px;
            margin-right: 2px;
            border-top-left-radius: 4px;
            border-top-right-radius: 4px;
        }
        QTabBar::tab:selected {
            background-color: #1976d2;
            color: white;
        }
        QTabBar::tab:hover:!selected {
            background-color: #bdbdbd;
        }
        QPushButton {
            background-color: #1976d2;
            color: white;
            border: none;
            padding: 8px 16px;
            border-radius: 4px;
            min-width: 80px;
        }
        QPushButton:hover {
            background-color: #1565c0;
        }
        QPushButton:pressed {
            background-color: #0d47a1;
        }
        QPushButton:disabled {
            background-color: #9e9e9e;
            color: #e0e0e0;
        }
        QGroupBox {
            font-weight: bold;
            border: 1px solid #ddd;
            border-radius: 4px;
            margin-top: 10px;
            padding-top: 10px;
        }
        QGroupBox::title {
            subcontrol-origin: margin;
            left: 10px;
            padding: 0 5px;
        }
        QTableWidget {
            border: 1px solid #ddd;
            gridline-color: #e0e0e0;
            selection-background-color: #bbdefb;
        }
        QTableWidget::item {
            padding: 5px;
        }
        QHeaderView::section {
            background-color: #f5f5f5;
            padding: 5px;
            border: 1px solid #ddd;
            font-weight: bold;
        }
        QComboBox, QSpinBox, QDateTimeEdit {
            padding: 5px;
            border: 1px solid #ddd;
            border-radius: 4px;
            min-width: 100px;
        }
        QComboBox:focus, QSpinBox:focus, QDateTimeEdit:focus {
            border-color: #1976d2;
        }
        QMenuBar {
            background-color: #1976d2;
            color: white;
        }
        QMenuBar::item {
            padding: 5px 10px;
            background-color: transparent;
        }
        QMenuBar::item:selected {
            background-color: #1565c0;
        }
        QMenu {
            background-color: white;
            border: 1px solid #ddd;
        }
        QMenu::item {
            padding: 5px 30px;
        }
        QMenu::item:selected {
            background-color: #bbdefb;
        }
        QStatusBar {
            background-color: #e0e0e0;
            color: #424242;
        }
        QToolBar {
            background-color: #f5f5f5;
            border-bottom: 1px solid #ddd;
            spacing: 5px;
            padding: 5px;
        }
        QSplitter::handle {
            background-color: #ddd;
        }
    """


class ErrorMessages:
    DB_CONNECTION_ERROR = "数据库连接失败: {error}"
    DB_QUERY_ERROR = "数据库查询失败: {error}"
    DB_INSERT_ERROR = "数据插入失败: {error}"
    DB_UPDATE_ERROR = "数据更新失败: {error}"
    DB_DELETE_ERROR = "数据删除失败: {error}"
    
    WORKSTATION_NOT_FOUND = "未找到指定的工位"
    USER_NOT_FOUND = "未找到指定的用户"
    RESERVATION_NOT_FOUND = "未找到指定的预约"
    
    RESERVATION_CONFLICT = "该工位已被预约"
    INVALID_TIME_RANGE = "结束时间必须晚于开始时间"
    INVALID_DATE = "日期格式无效"
    
    SENSOR_READ_ERROR = "传感器数据读取失败: {error}"
    AI_PREDICTION_ERROR = "AI预测失败: {error}"
    
    CONFIG_ERROR = "配置加载失败: {error}"
    GENERAL_ERROR = "操作失败: {error}"


class ExceptionPolicyConfig:
    DB_RETRY_MAX_ATTEMPTS = 3
    DB_RETRY_DELAY_MS = 500
    DB_RETRY_BACKOFF_MULTIPLIER = 2
    
    SENSOR_RETRY_MAX_ATTEMPTS = 2
    SENSOR_RETRY_DELAY_MS = 1000
    
    AI_FALLBACK_ENABLED = True
    AI_CACHE_TTL_SECONDS = 300
    
    UI_FALLBACK_COLOR = (128, 128, 128)
    UI_FALLBACK_TEXT = "加载中..."
    
    CIRCUIT_BREAKER_FAILURE_THRESHOLD = 5
    CIRCUIT_BREAKER_RESET_TIMEOUT_MS = 30000


class UILayoutConfig:
    WORKSTATION_WIDGET_PADDING = 5
    WORKSTATION_INFO_OFFSET_Y = 20
    WORKSTATION_BORDER_WIDTH = 2
    WORKSTATION_BORDER_RADIUS = 8
    
    LEGEND_COLOR_LABEL_SIZE = (20, 20)
    LEGEND_SPACING = 20
    
    DIALOG_MIN_WIDTH = 400
    
    TABLE_HEADER_HEIGHT = 30
    TABLE_ROW_HEIGHT = 28
    
    GROUP_BOX_TITLE_OFFSET_X = 10
    GROUP_BOX_TITLE_PADDING = 5
    
    FONT_SIZE_TITLE = 18
    FONT_SIZE_SUBTITLE = 12
    FONT_SIZE_NORMAL = 10
    FONT_SIZE_SMALL = 7
    
    SPACING_HORIZONTAL = 5
    SPACING_VERTICAL = 5
    
    ENV_PANEL_MIN_WIDTH = 280
    MAIN_SPLITTER_LEFT_RATIO = 700
    MAIN_SPLITTER_RIGHT_RATIO = 300
    
    TITLE_FONT_SIZE = 18
    STATUS_INDICATOR_SIZE = 10


class LoggingConfig:
    LOG_LEVEL = 'INFO'
    LOG_FORMAT = '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    LOG_DATE_FORMAT = '%Y-%m-%d %H:%M:%S'


class DependencyInjectionConfig:
    USE_CONSTRUCTOR_INJECTION = True
    ALLOW_OPTIONAL_DEPENDENCIES = True


def clamp_value(value: float, min_val: float, max_val: float) -> float:
    return max(min_val, min(max_val, value))

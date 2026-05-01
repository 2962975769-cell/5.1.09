import sys
from datetime import datetime, timedelta
from typing import Dict, List, Optional

from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QTabWidget, QLabel, QPushButton, QTableWidget, QTableWidgetItem,
    QHeaderView, QGroupBox, QComboBox, QSpinBox, QDateTimeEdit,
    QMessageBox, QSplitter, QFrame, QScrollArea, QGridLayout,
    QDialog, QDialogButtonBox, QFormLayout, QRadioButton, QButtonGroup
)
from PyQt5.QtCore import Qt, QTimer, pyqtSignal, QSize
from PyQt5.QtGui import QFont, QColor, QPainter, QPen, QBrush

from config import (
    UIConfig, ErrorMessages, PeakPredictionConfig,
    RecommendationConfig, SensorConfig, UILayoutConfig
)
from workspace_service import (
    ServiceManager, ServiceResult,
    WorkstationService, ReservationService, UserService,
    IWorkstationService, IReservationService, IUserService
)
from database import DatabaseException
from sensor_simulator import SensorException
from ai_module import AIException
from exception_handler import LoggerProvider, GracefulDegradationManager, UIFallbackProvider


logger = LoggerProvider().get_logger(__name__)
_ui_fallback = UIFallbackProvider()


def safe_color(rgb_tuple: tuple) -> QColor:
    try:
        return QColor(*rgb_tuple)
    except Exception:
        fallback_color = _ui_fallback.get_fallback('safe_color')
        return QColor(*fallback_color)


class WorkstationWidget(QWidget):
    clicked = pyqtSignal(int)
    
    def __init__(self, workstation: Dict, parent=None):
        super().__init__(parent)
        self.workstation = workstation
        self.is_available = workstation.get('is_available', 1)
        self.environment_data = None
        
        min_size = UIConfig.WORKSTATION_WIDGET_SIZE['min']
        max_size = UIConfig.WORKSTATION_WIDGET_SIZE['max']
        self.setMinimumSize(*min_size)
        self.setMaximumSize(*max_size)
        self.setCursor(Qt.PointingHandCursor)
        
    def mousePressEvent(self, event):
        try:
            ws_id = self.workstation.get('id')
            if ws_id:
                self.clicked.emit(ws_id)
        except Exception as e:
            logger.error(f"处理工位点击事件失败: {str(e)}")
        
    def update_status(self, is_available: bool):
        self.is_available = is_available
        self.update()
        
    def update_environment(self, env_data: Dict):
        self.environment_data = env_data
        self.update()
        
    def paintEvent(self, event):
        try:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.Antialiasing)
            
            padding = UILayoutConfig.WORKSTATION_WIDGET_PADDING
            rect = self.rect().adjusted(padding, padding, -padding, -padding)
            
            if self.is_available:
                color = self._get_status_color()
            else:
                color = safe_color(UIConfig.COLORS['status_occupied'])
            
            painter.setBrush(QBrush(color))
            border_width = UILayoutConfig.WORKSTATION_BORDER_WIDTH
            painter.setPen(QPen(safe_color(UIConfig.COLORS['border']), border_width))
            border_radius = UILayoutConfig.WORKSTATION_BORDER_RADIUS
            painter.drawRoundedRect(rect, border_radius, border_radius)
            
            painter.setPen(Qt.white)
            font_size = UILayoutConfig.FONT_SIZE_NORMAL
            font = QFont('Microsoft YaHei', font_size, QFont.Bold)
            painter.setFont(font)
            
            ws_name = self.workstation.get('name', '?')
            painter.drawText(rect, Qt.AlignCenter, ws_name)
            
            if self.environment_data:
                temp = self.environment_data.get('temperature', '--')
                hum = self.environment_data.get('humidity', '--')
                comfort = self.environment_data.get('comfort_score', '--')
                
                info_font_size = UILayoutConfig.FONT_SIZE_SMALL
                info_font = QFont('Microsoft YaHei', info_font_size)
                painter.setFont(info_font)
                info_offset = UILayoutConfig.WORKSTATION_INFO_OFFSET_Y
                info_rect = rect.adjusted(0, info_offset, 0, 0)
                info_text = f"{temp}°C | {humidity}%\n舒适度: {comfort}"
                painter.drawText(info_rect, Qt.AlignHCenter | Qt.TextWordWrap, info_text)
                
        except Exception as e:
            logger.error(f"绘制工位控件失败: {str(e)}")
    
    def _get_status_color(self) -> QColor:
        try:
            if not self.environment_data:
                return safe_color(UIConfig.COLORS['status_available_high'])
            
            comfort = self.environment_data.get('comfort_score', 50)
            
            for threshold, _, _ in UIConfig.COMFORT_LEVELS:
                if comfort >= threshold:
                    if threshold >= 80:
                        return safe_color(UIConfig.COLORS['status_available_high'])
                    elif threshold >= 60:
                        return safe_color(UIConfig.COLORS['status_available_medium'])
                    elif threshold >= 40:
                        return safe_color(UIConfig.COLORS['status_available_low'])
            
            return safe_color(UIConfig.COLORS['status_available_poor'])
        except Exception as e:
            logger.error(f"获取状态颜色失败: {str(e)}")
            return safe_color(UIConfig.COLORS['status_available_high'])


class WorkstationMapWidget(QWidget):
    workstation_clicked = pyqtSignal(int)
    
    def __init__(self, 
                 workstation_service: IWorkstationService,
                 reservation_service: IReservationService,
                 parent=None):
        super().__init__(parent)
        self.ws_service = workstation_service
        self.res_service = reservation_service
        self.workstations = {}
        self.environment_data = {}
        
        self.init_ui()
        
    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(UILayoutConfig.SPACING_VERTICAL)
        
        floor_layout = QHBoxLayout()
        floor_layout.setSpacing(UILayoutConfig.SPACING_HORIZONTAL)
        floor_label = QLabel("选择楼层:")
        self.floor_combo = QComboBox()
        self.floor_combo.addItems(["1楼", "2楼"])
        self.floor_combo.currentIndexChanged.connect(self.refresh_map)
        floor_layout.addWidget(floor_label)
        floor_layout.addWidget(self.floor_combo)
        floor_layout.addStretch()
        layout.addLayout(floor_layout)
        
        legend_layout = QHBoxLayout()
        legend_layout.setSpacing(UILayoutConfig.SPACING_HORIZONTAL)
        
        legend_items = [
            ("空闲(舒适)", safe_color(UIConfig.COLORS['status_available_high'])),
            ("空闲(一般)", safe_color(UIConfig.COLORS['status_available_low'])),
            ("占用", safe_color(UIConfig.COLORS['status_occupied'])),
        ]
        
        legend_label_size = UILayoutConfig.LEGEND_COLOR_LABEL_SIZE
        legend_spacing = UILayoutConfig.LEGEND_SPACING
        
        for label, color in legend_items:
            color_label = QLabel()
            color_label.setFixedSize(*legend_label_size)
            color_label.setStyleSheet(f"background-color: {color.name()}; border-radius: 4px;")
            legend_layout.addWidget(color_label)
            legend_layout.addWidget(QLabel(label))
            legend_layout.addSpacing(legend_spacing)
        
        legend_layout.addStretch()
        layout.addLayout(legend_layout)
        
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.map_container = QWidget()
        self.map_layout = QVBoxLayout(self.map_container)
        self.map_layout.setSpacing(UILayoutConfig.SPACING_VERTICAL)
        self.scroll_area.setWidget(self.map_container)
        layout.addWidget(self.scroll_area)
        
        self.refresh_map()
        
    def refresh_map(self):
        try:
            for i in reversed(range(self.map_layout.count())): 
                widget = self.map_layout.itemAt(i).widget()
                if widget:
                    widget.setParent(None)
            
            floor = self.floor_combo.currentIndex() + 1
            
            ws_result = self.ws_service.get_all_workstations()
            if not ws_result:
                logger.warning(f"获取工位列表失败: {ws_result.message if hasattr(ws_result, 'message') else '未知错误'}")
                return
            
            all_workstations = ws_result.data
            floor_workstations = [ws for ws in all_workstations if ws.get('floor') == floor]
            
            zones = {}
            for ws in floor_workstations:
                zone = ws.get('zone', '未分区')
                if zone not in zones:
                    zones[zone] = []
                zones[zone].append(ws)
            
            for zone_name, workstations in zones.items():
                zone_group = QGroupBox(zone_name)
                zone_layout = QGridLayout(zone_group)
                zone_layout.setSpacing(UILayoutConfig.SPACING_HORIZONTAL)
                
                if not workstations:
                    continue
                
                try:
                    max_x = max(ws.get('x_pos', 1) for ws in workstations)
                    max_y = max(ws.get('y_pos', 1) for ws in workstations)
                except Exception as e:
                    logger.error(f"计算工位布局失败: {str(e)}")
                    max_x = 3
                    max_y = 2
                
                for ws in workstations:
                    try:
                        ws_widget = WorkstationWidget(ws)
                        ws_widget.clicked.connect(self.on_workstation_clicked)
                        ws_id = ws.get('id')
                        
                        if ws_id:
                            self.workstations[ws_id] = ws_widget
                            
                            if ws_id in self.environment_data:
                                ws_widget.update_environment(self.environment_data[ws_id])
                            
                            res_result = self.res_service.get_reservation_by_workstation(ws_id)
                            is_available = res_result.data is None if res_result else True
                            ws_widget.update_status(is_available)
                        
                        x_pos = ws.get('x_pos', 1) - 1
                        y_pos = ws.get('y_pos', 1) - 1
                        zone_layout.addWidget(ws_widget, y_pos, x_pos)
                        
                    except Exception as e:
                        logger.error(f"添加工位控件失败: {str(e)}")
                        continue
                
                self.map_layout.addWidget(zone_group)
                
        except DatabaseException as e:
            logger.error(f"数据库操作失败: {e.message}", exc_info=True)
            QMessageBox.warning(self, "提示", f"加载工位地图失败: {e.message}")
        except Exception as e:
            logger.error(f"刷新工位地图失败: {str(e)}", exc_info=True)
            QMessageBox.warning(self, "提示", f"加载工位地图失败: {ErrorMessages.GENERAL_ERROR.format(error=str(e))}")
        
    def on_workstation_clicked(self, ws_id: int):
        try:
            self.workstation_clicked.emit(ws_id)
        except Exception as e:
            logger.error(f"处理工位点击事件失败: {str(e)}")
        
    def update_environment_data(self, env_data: Dict[int, Dict]):
        try:
            self.environment_data = env_data
            for ws_id, ws_widget in self.workstations.items():
                if ws_id in env_data:
                    ws_widget.update_environment(env_data[ws_id])
        except Exception as e:
            logger.error(f"更新环境数据失败: {str(e)}")


class EnvironmentPanel(QWidget):
    def __init__(self, 
                 workstation_service: IWorkstationService,
                 parent=None):
        super().__init__(parent)
        self.ws_service = workstation_service
        self.current_ws_id = None
        self.init_ui()
        
    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(UILayoutConfig.SPACING_VERTICAL)
        
        font_title_size = UILayoutConfig.FONT_SIZE_SUBTITLE
        self.title_label = QLabel("环境参数详情")
        self.title_label.setFont(QFont('Microsoft YaHei', font_title_size, QFont.Bold))
        layout.addWidget(self.title_label)
        
        font_normal_size = UILayoutConfig.FONT_SIZE_NORMAL
        self.ws_name_label = QLabel("选择工位查看详情")
        self.ws_name_label.setFont(QFont('Microsoft YaHei', font_normal_size))
        layout.addWidget(self.ws_name_label)
        
        self.env_group = QGroupBox("实时环境数据")
        env_layout = QGridLayout(self.env_group)
        env_layout.setSpacing(UILayoutConfig.SPACING_VERTICAL)
        
        labels = [
            ("温度:", "temp_label", "-- °C"),
            ("湿度:", "hum_label", "-- %"),
            ("噪音:", "noise_label", "-- dB"),
            ("亮度:", "bright_label", "-- lux"),
            ("舒适度评分:", "comfort_label", "-- 分"),
        ]
        
        for i, (text, attr, default) in enumerate(labels):
            label = QLabel(text)
            value_label = QLabel(default)
            font_bold_size = UILayoutConfig.FONT_SIZE_NORMAL
            value_label.setFont(QFont('Microsoft YaHei', font_bold_size, QFont.Bold))
            setattr(self, attr, value_label)
            
            env_layout.addWidget(label, i, 0)
            env_layout.addWidget(value_label, i, 1)
        
        layout.addWidget(self.env_group)
        
        self.eval_group = QGroupBox("舒适度评价")
        eval_layout = QVBoxLayout(self.eval_group)
        
        eval_font_size = UILayoutConfig.FONT_SIZE_SUBTITLE
        self.eval_label = QLabel("请选择工位")
        self.eval_label.setAlignment(Qt.AlignCenter)
        self.eval_label.setFont(QFont('Microsoft YaHei', eval_font_size))
        eval_layout.addWidget(self.eval_label)
        
        layout.addWidget(self.eval_group)
        
        layout.addStretch()
        
    def update_for_workstation(self, ws_id: int, env_data: Dict = None):
        try:
            self.current_ws_id = ws_id
            
            ws_result = self.ws_service.get_workstation_by_id(ws_id)
            if ws_result:
                workstation = ws_result.data
                if workstation:
                    self.ws_name_label.setText(
                        f"工位: {workstation.get('name', '?')} "
                        f"({workstation.get('zone', '?')}, {workstation.get('floor', '?')}楼)"
                    )
            
            if env_data:
                self.update_environment(env_data)
                
        except Exception as e:
            logger.error(f"更新工位详情失败: {str(e)}")
            
    def update_environment(self, env_data: Dict):
        try:
            temp = env_data.get('temperature', '--')
            hum = env_data.get('humidity', '--')
            noise = env_data.get('noise_level', '--')
            bright = env_data.get('brightness', '--')
            comfort = env_data.get('comfort_score', '--')
            
            self.temp_label.setText(f"{temp} °C")
            self.hum_label.setText(f"{hum} %")
            self.noise_label.setText(f"{noise} dB")
            self.bright_label.setText(f"{bright} lux")
            self.comfort_label.setText(f"{comfort} 分")
            
            if isinstance(comfort, (int, float)):
                eval_text = None
                color = ""
                
                for threshold, text, color_name in UIConfig.COMFORT_LEVELS:
                    if comfort >= threshold:
                        eval_text = text
                        if color_name in UIConfig.COLORS:
                            color_rgb = UIConfig.COLORS[color_name]
                            color = f"color: rgb({color_rgb[0]}, {color_rgb[1]}, {color_rgb[2]});"
                        break
                
                if eval_text:
                    self.eval_label.setText(eval_text)
                    if color:
                        self.eval_label.setStyleSheet(color)
                    
        except Exception as e:
            logger.error(f"更新环境数据显示失败: {str(e)}")


class ReservationDialog(QDialog):
    def __init__(self, 
                 workstation: Dict, 
                 user_service: IUserService,
                 parent=None):
        super().__init__(parent)
        self.workstation = workstation
        self.user_service = user_service
        self.setWindowTitle(f"预约工位 - {workstation.get('name', '?')}")
        dialog_min_width = UILayoutConfig.DIALOG_MIN_WIDTH
        self.setMinimumWidth(dialog_min_width)
        self.init_ui()
        
    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(UILayoutConfig.SPACING_VERTICAL)
        form_layout = QFormLayout()
        form_layout.setSpacing(UILayoutConfig.SPACING_VERTICAL)
        
        self.user_combo = QComboBox()
        
        try:
            users_result = self.user_service.get_all_users()
            if users_result:
                users = users_result.data
                for user in users:
                    user_name = user.get('name', '?')
                    username = user.get('username', '?')
                    user_id = user.get('id')
                    if user_id:
                        self.user_combo.addItem(f"{user_name} ({username})", user_id)
        except Exception as e:
            logger.error(f"加载用户列表失败: {str(e)}")
            QMessageBox.warning(self, "提示", "加载用户列表失败")
            
        form_layout.addRow("选择用户:", self.user_combo)
        
        now = datetime.now()
        self.start_time = QDateTimeEdit(now)
        self.start_time.setCalendarPopup(True)
        self.start_time.setDisplayFormat("yyyy-MM-dd HH:mm")
        form_layout.addRow("开始时间:", self.start_time)
        
        default_end = now + timedelta(hours=2)
        self.end_time = QDateTimeEdit(default_end)
        self.end_time.setCalendarPopup(True)
        self.end_time.setDisplayFormat("yyyy-MM-dd HH:mm")
        form_layout.addRow("结束时间:", self.end_time)
        
        layout.addLayout(form_layout)
        
        ws_name = self.workstation.get('name', '?')
        ws_floor = self.workstation.get('floor', '?')
        ws_zone = self.workstation.get('zone', '?')
        info_label = QLabel(
            f"工位信息: {ws_name}\n"
            f"楼层: {ws_floor}楼\n"
            f"区域: {ws_zone}"
        )
        layout.addWidget(info_label)
        
        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        
    def get_reservation_data(self) -> Dict:
        try:
            return {
                'workstation_id': self.workstation.get('id'),
                'user_id': self.user_combo.currentData(),
                'start_time': self.start_time.dateTime().toPyDateTime(),
                'end_time': self.end_time.dateTime().toPyDateTime()
            }
        except Exception as e:
            logger.error(f"获取预约数据失败: {str(e)}")
            return {}


class ReservationPanel(QWidget):
    def __init__(self, 
                 reservation_service: IReservationService,
                 parent=None):
        super().__init__(parent)
        self.res_service = reservation_service
        self.init_ui()
        
    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(UILayoutConfig.SPACING_VERTICAL)
        
        font_title_size = UILayoutConfig.FONT_SIZE_SUBTITLE
        title = QLabel("预约管理")
        title.setFont(QFont('Microsoft YaHei', font_title_size, QFont.Bold))
        layout.addWidget(title)
        
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(UILayoutConfig.SPACING_HORIZONTAL)
        self.refresh_btn = QPushButton("刷新列表")
        self.refresh_btn.clicked.connect(self.refresh_reservations)
        btn_layout.addWidget(self.refresh_btn)
        btn_layout.addStretch()
        layout.addLayout(btn_layout)
        
        self.res_table = QTableWidget()
        self.res_table.setColumnCount(5)
        self.res_table.setHorizontalHeaderLabels(["工位", "用户", "开始时间", "结束时间", "状态"])
        self.res_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.res_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.res_table.setSelectionMode(QTableWidget.SingleSelection)
        layout.addWidget(self.res_table)
        
        action_layout = QHBoxLayout()
        action_layout.setSpacing(UILayoutConfig.SPACING_HORIZONTAL)
        self.cancel_btn = QPushButton("取消预约")
        self.cancel_btn.clicked.connect(self.cancel_selected_reservation)
        action_layout.addWidget(self.cancel_btn)
        action_layout.addStretch()
        layout.addLayout(action_layout)

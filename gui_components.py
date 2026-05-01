import sys
import logging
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
    RecommendationConfig, SensorConfig
)
from workspace_service import (
    ServiceManager, ServiceResult,
    WorkstationService, ReservationService, UserService,
    IWorkstationService, IReservationService, IUserService
)
from database import DatabaseException
from sensor_simulator import SensorException
from ai_module import AIException


logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def safe_color(rgb_tuple: tuple) -> QColor:
    try:
        return QColor(*rgb_tuple)
    except Exception:
        return QColor(128, 128, 128)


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
            
            rect = self.rect().adjusted(5, 5, -5, -5)
            
            if self.is_available:
                color = self._get_status_color()
            else:
                color = safe_color(UIConfig.COLORS['status_occupied'])
            
            painter.setBrush(QBrush(color))
            painter.setPen(QPen(safe_color(UIConfig.COLORS['border']), 2))
            painter.drawRoundedRect(rect, 8, 8)
            
            painter.setPen(Qt.white)
            font = QFont('Microsoft YaHei', 10, QFont.Bold)
            painter.setFont(font)
            
            ws_name = self.workstation.get('name', '?')
            painter.drawText(rect, Qt.AlignCenter, ws_name)
            
            if self.environment_data:
                temp = self.environment_data.get('temperature', '--')
                hum = self.environment_data.get('humidity', '--')
                comfort = self.environment_data.get('comfort_score', '--')
                
                info_font = QFont('Microsoft YaHei', 7)
                painter.setFont(info_font)
                info_rect = rect.adjusted(0, 20, 0, 0)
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
        
        floor_layout = QHBoxLayout()
        floor_label = QLabel("选择楼层:")
        self.floor_combo = QComboBox()
        self.floor_combo.addItems(["1楼", "2楼"])
        self.floor_combo.currentIndexChanged.connect(self.refresh_map)
        floor_layout.addWidget(floor_label)
        floor_layout.addWidget(self.floor_combo)
        floor_layout.addStretch()
        layout.addLayout(floor_layout)
        
        legend_layout = QHBoxLayout()
        
        legend_items = [
            ("空闲(舒适)", safe_color(UIConfig.COLORS['status_available_high'])),
            ("空闲(一般)", safe_color(UIConfig.COLORS['status_available_low'])),
            ("占用", safe_color(UIConfig.COLORS['status_occupied'])),
        ]
        
        for label, color in legend_items:
            color_label = QLabel()
            color_label.setFixedSize(20, 20)
            color_label.setStyleSheet(f"background-color: {color.name()}; border-radius: 4px;")
            legend_layout.addWidget(color_label)
            legend_layout.addWidget(QLabel(label))
            legend_layout.addSpacing(20)
        
        legend_layout.addStretch()
        layout.addLayout(legend_layout)
        
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.map_container = QWidget()
        self.map_layout = QVBoxLayout(self.map_container)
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
        
        self.title_label = QLabel("环境参数详情")
        self.title_label.setFont(QFont('Microsoft YaHei', 12, QFont.Bold))
        layout.addWidget(self.title_label)
        
        self.ws_name_label = QLabel("选择工位查看详情")
        self.ws_name_label.setFont(QFont('Microsoft YaHei', 10))
        layout.addWidget(self.ws_name_label)
        
        self.env_group = QGroupBox("实时环境数据")
        env_layout = QGridLayout(self.env_group)
        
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
            value_label.setFont(QFont('Microsoft YaHei', 10, QFont.Bold))
            setattr(self, attr, value_label)
            
            env_layout.addWidget(label, i, 0)
            env_layout.addWidget(value_label, i, 1)
        
        layout.addWidget(self.env_group)
        
        self.eval_group = QGroupBox("舒适度评价")
        eval_layout = QVBoxLayout(self.eval_group)
        
        self.eval_label = QLabel("请选择工位")
        self.eval_label.setAlignment(Qt.AlignCenter)
        self.eval_label.setFont(QFont('Microsoft YaHei', 11))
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
        self.setMinimumWidth(400)
        self.init_ui()
        
    def init_ui(self):
        layout = QVBoxLayout(self)
        form_layout = QFormLayout()
        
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
        
        title = QLabel("预约管理")
        title.setFont(QFont('Microsoft YaHei', 12, QFont.Bold))
        layout.addWidget(title)
        
        btn_layout = QHBoxLayout()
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
        self.cancel_btn = QPushButton("取消预约")
        self.cancel_btn.clicked.connect(self.cancel_selected_reservation)
        action_layout.addWidget(self.cancel_btn)
        action_layout.addStretch()
        layout.addLayout(action_layout)
        
        self.refresh_reservations()
        
    def refresh_reservations(self):
        try:
            res_result = self.res_service.get_active_reservations()
            if not res_result:
                logger.warning(f"获取预约列表失败: {res_result.message if hasattr(res_result, 'message') else '未知错误'}")
                self.res_table.setRowCount(0)
                return
            
            reservations = res_result.data
            self.res_table.setRowCount(len(reservations))
            
            for row, res in enumerate(reservations):
                try:
                    ws_name = res.get('workstation_name', '?')
                    user_name = res.get('user_name', '?')
                    start_time = res.get('start_time', '--')
                    end_time = res.get('end_time', '--')
                    res_id = res.get('id')
                    
                    self.res_table.setItem(row, 0, QTableWidgetItem(ws_name))
                    self.res_table.setItem(row, 1, QTableWidgetItem(user_name))
                    self.res_table.setItem(row, 2, QTableWidgetItem(start_time))
                    self.res_table.setItem(row, 3, QTableWidgetItem(end_time))
                    
                    status_item = QTableWidgetItem("进行中")
                    status_item.setForeground(safe_color(UIConfig.COLORS['success']))
                    self.res_table.setItem(row, 4, status_item)
                    
                    if res_id:
                        self.res_table.item(row, 0).setData(Qt.UserRole, res_id)
                        
                except Exception as e:
                    logger.error(f"处理预约数据失败: {str(e)}")
                    continue
                    
        except DatabaseException as e:
            logger.error(f"数据库操作失败: {e.message}", exc_info=True)
            QMessageBox.warning(self, "提示", f"加载预约列表失败: {e.message}")
        except Exception as e:
            logger.error(f"刷新预约列表失败: {str(e)}", exc_info=True)
            QMessageBox.warning(self, "提示", f"加载预约列表失败: {ErrorMessages.GENERAL_ERROR.format(error=str(e))}")
            
    def cancel_selected_reservation(self):
        try:
            selected = self.res_table.selectedItems()
            if not selected:
                QMessageBox.warning(self, "提示", "请先选择要取消的预约")
                return
                
            row = selected[0].row()
            item = self.res_table.item(row, 0)
            if not item:
                QMessageBox.warning(self, "提示", "无法获取预约ID")
                return
                
            res_id = item.data(Qt.UserRole)
            if res_id is None:
                QMessageBox.warning(self, "提示", "无效的预约ID")
                return
            
            reply = QMessageBox.question(
                self, "确认", "确定要取消这个预约吗？",
                QMessageBox.Yes | QMessageBox.No
            )
            
            if reply == QMessageBox.Yes:
                cancel_result = self.res_service.cancel_reservation(res_id)
                if cancel_result:
                    self.refresh_reservations()
                    QMessageBox.information(self, "成功", "预约已取消")
                else:
                    QMessageBox.warning(self, "失败", f"取消预约失败: {cancel_result.message if hasattr(cancel_result, 'message') else '未知错误'}")
                    
        except DatabaseException as e:
            logger.error(f"取消预约失败: {e.message}", exc_info=True)
            QMessageBox.warning(self, "提示", f"取消预约失败: {e.message}")
        except Exception as e:
            logger.error(f"取消预约失败: {str(e)}", exc_info=True)
            QMessageBox.warning(self, "提示", f"取消预约失败: {ErrorMessages.GENERAL_ERROR.format(error=str(e))}")


class AIPanel(QWidget):
    def __init__(self, 
                 workstation_service: IWorkstationService,
                 reservation_service: IReservationService,
                 peak_predictor,
                 recommender,
                 parent=None):
        super().__init__(parent)
        self.ws_service = workstation_service
        self.res_service = reservation_service
        self.peak_predictor = peak_predictor
        self.recommender = recommender
        self.environment_data = {}
        self.init_ui()
        
    def init_ui(self):
        layout = QVBoxLayout(self)
        
        tabs = QTabWidget()
        
        peak_tab = QWidget()
        peak_layout = QVBoxLayout(peak_tab)
        
        peak_title = QLabel("高峰时段预测")
        peak_title.setFont(QFont('Microsoft YaHei', 12, QFont.Bold))
        peak_layout.addWidget(peak_title)
        
        predict_layout = QHBoxLayout()
        predict_layout.addWidget(QLabel("预测日期:"))
        self.predict_date = QDateTimeEdit(datetime.now())
        self.predict_date.setCalendarPopup(True)
        self.predict_date.setDisplayFormat("yyyy-MM-dd")
        predict_layout.addWidget(self.predict_date)
        
        self.predict_btn = QPushButton("执行预测")
        self.predict_btn.clicked.connect(self.run_prediction)
        predict_layout.addWidget(self.predict_btn)
        predict_layout.addStretch()
        peak_layout.addLayout(predict_layout)
        
        self.peak_summary = QLabel("点击\"执行预测\"查看高峰时段")
        self.peak_summary.setFont(QFont('Microsoft YaHei', 10))
        self.peak_summary.setStyleSheet("background-color: #f8f9fa; padding: 10px; border-radius: 5px;")
        peak_layout.addWidget(self.peak_summary)
        
        self.peak_table = QTableWidget()
        self.peak_table.setColumnCount(4)
        self.peak_table.setHorizontalHeaderLabels(["时段", "高峰概率", "是否高峰", "强度"])
        self.peak_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        peak_layout.addWidget(self.peak_table)
        
        tabs.addTab(peak_tab, "高峰预测")
        
        rec_tab = QWidget()
        rec_layout = QVBoxLayout(rec_tab)
        
        rec_title = QLabel("智能工位推荐")
        rec_title.setFont(QFont('Microsoft YaHei', 12, QFont.Bold))
        rec_layout.addWidget(rec_title)
        
        pref_group = QGroupBox("用户偏好设置")
        pref_layout = QFormLayout(pref_group)
        
        temp_group = QButtonGroup(self)
        self.temp_cool = QRadioButton("偏凉")
        self.temp_normal = QRadioButton("适中(推荐)")
        self.temp_warm = QRadioButton("偏暖")
        self.temp_normal.setChecked(True)
        temp_group.addButton(self.temp_cool)
        temp_group.addButton(self.temp_normal)
        temp_group.addButton(self.temp_warm)
        temp_layout = QHBoxLayout()
        temp_layout.addWidget(self.temp_cool)
        temp_layout.addWidget(self.temp_normal)
        temp_layout.addWidget(self.temp_warm)
        temp_layout.addStretch()
        pref_layout.addRow("温度偏好:", temp_layout)
        
        noise_group = QButtonGroup(self)
        self.noise_low = QRadioButton("安静")
        self.noise_medium = QRadioButton("一般(推荐)")
        self.noise_high = QRadioButton("可接受噪音")
        self.noise_medium.setChecked(True)
        noise_group.addButton(self.noise_low)
        noise_group.addButton(self.noise_medium)
        noise_group.addButton(self.noise_high)
        noise_layout = QHBoxLayout()
        noise_layout.addWidget(self.noise_low)
        noise_layout.addWidget(self.noise_medium)
        noise_layout.addWidget(self.noise_high)
        noise_layout.addStretch()
        pref_layout.addRow("噪音容忍:", noise_layout)
        
        rec_layout.addWidget(pref_group)
        
        rec_btn_layout = QHBoxLayout()
        self.rec_btn = QPushButton("获取推荐")
        self.rec_btn.clicked.connect(self.run_recommendation)
        rec_btn_layout.addWidget(self.rec_btn)
        rec_btn_layout.addStretch()
        rec_layout.addLayout(rec_btn_layout)
        
        self.best_rec_label = QLabel("点击\"获取推荐\"查看最佳工位")
        self.best_rec_label.setFont(QFont('Microsoft YaHei', 11))
        self.best_rec_label.setStyleSheet("""
            background-color: #e8f5e9; 
            padding: 15px; 
            border-radius: 8px;
            border: 2px solid #4caf50;
        """)
        rec_layout.addWidget(self.best_rec_label)
        
        self.rec_table = QTableWidget()
        self.rec_table.setColumnCount(6)
        self.rec_table.setHorizontalHeaderLabels(["工位", "综合评分", "舒适度", "偏好匹配", "高峰因素", "设备"])
        self.rec_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        rec_layout.addWidget(self.rec_table)
        
        tabs.addTab(rec_tab, "工位推荐")
        
        layout.addWidget(tabs)
        
    def run_prediction(self):
        try:
            target_date = self.predict_date.date().toPyDate()
            
            try:
                predictions = self.peak_predictor.predict_peak_hours(target_date)
                summary = self.peak_predictor.get_peak_summary(predictions)
            except AIException as e:
                logger.error(f"AI预测失败: {e.message}", exc_info=True)
                QMessageBox.warning(self, "提示", f"预测失败: {e.message}")
                return
            except Exception as e:
                logger.error(f"预测高峰时段失败: {str(e)}", exc_info=True)
                QMessageBox.warning(self, "提示", f"预测失败: {ErrorMessages.AI_PREDICTION_ERROR.format(error=str(e))}")
                return
            
            if summary.get('has_peak', False):
                peak_hours = ", ".join([f"{h}:00" for h in summary.get('all_peak_hours', [])])
                summary_text = f"""
<b>预测结果:</b><br>
- 预计有 <span style="color: #dc3545; font-weight: bold;">{summary.get('peak_count', 0)}</span> 个高峰时段<br>
- 高强度高峰: <span style="color: #dc3545;">{summary.get('high_intensity_count', 0)}</span> 个<br>
- 高峰时段: {peak_hours}<br>
- 最高概率: {summary.get('max_probability', 0):.1%}
                """
            else:
                summary_text = "<b>预测结果:</b><br>当日预计无明显高峰时段"
            
            self.peak_summary.setText(summary_text)
            self.peak_summary.setTextFormat(Qt.RichText)
            
            self.peak_table.setRowCount(len(predictions))
            for row, pred in enumerate(predictions):
                try:
                    hour_item = QTableWidgetItem(f"{pred['hour']}:00 - {pred['hour']+1}:00")
                    prob_item = QTableWidgetItem(f"{pred['peak_probability']:.1%}")
                    
                    is_peak_item = QTableWidgetItem("是" if pred['is_peak'] else "否")
                    if pred['is_peak']:
                        is_peak_item.setForeground(safe_color(UIConfig.COLORS['error']))
                        is_peak_item.setFont(QFont('Microsoft YaHei', weight=QFont.Bold))
                    
                    intensity_map = {'high': '高', 'medium': '中', 'low': '低'}
                    intensity_item = QTableWidgetItem(intensity_map.get(pred['intensity'], '-'))
                    if pred['intensity'] == 'high':
                        intensity_item.setForeground(safe_color(UIConfig.COLORS['error']))
                    
                    self.peak_table.setItem(row, 0, hour_item)
                    self.peak_table.setItem(row, 1, prob_item)
                    self.peak_table.setItem(row, 2, is_peak_item)
                    self.peak_table.setItem(row, 3, intensity_item)
                except Exception as e:
                    logger.error(f"填充预测表格失败: {str(e)}")
                    continue
                    
        except Exception as e:
            logger.error(f"执行预测失败: {str(e)}", exc_info=True)
            QMessageBox.warning(self, "提示", f"执行预测失败: {ErrorMessages.GENERAL_ERROR.format(error=str(e))}")
            
    def run_recommendation(self):
        try:
            if self.temp_cool.isChecked():
                temp_pref = 'cool'
            elif self.temp_warm.isChecked():
                temp_pref = 'warm'
            else:
                temp_pref = 'normal'
                
            if self.noise_low.isChecked():
                noise_tol = 'low'
            elif self.noise_high.isChecked():
                noise_tol = 'high'
            else:
                noise_tol = 'medium'
            
            preferences = {
                'temperature_preference': temp_pref,
                'noise_tolerance': noise_tol,
                'brightness_preference': 'medium',
                'equipment_needs': []
            }
            
            ws_result = self.ws_service.get_all_workstations()
            if not ws_result:
                QMessageBox.warning(self, "提示", "无法获取工位列表")
                return
                
            all_workstations = ws_result.data
            
            available_workstations = []
            for ws in all_workstations:
                try:
                    ws_id = ws.get('id')
                    if ws_id:
                        res_result = self.res_service.get_reservation_by_workstation(ws_id)
                        if res_result.data is None:
                            available_workstations.append(ws)
                except Exception as e:
                    logger.error(f"检查工状态位失败: {str(e)}")
                    continue
            
            if not available_workstations:
                QMessageBox.warning(self, "提示", "当前没有可用的工位")
                return
            
            try:
                recommendations = self.recommender.recommend_workstations(
                    available_workstations, self.environment_data, preferences
                )
                summary = self.recommender.get_recommendation_summary(recommendations)
            except AIException as e:
                logger.error(f"AI推荐失败: {e.message}", exc_info=True)
                QMessageBox.warning(self, "提示", f"推荐失败: {e.message}")
                return
            except Exception as e:
                logger.error(f"获取推荐失败: {str(e)}", exc_info=True)
                QMessageBox.warning(self, "提示", f"推荐失败: {ErrorMessages.AI_PREDICTION_ERROR.format(error=str(e))}")
                return
            
            best_choice = summary.get('best_choice')
            if best_choice:
                try:
                    best = best_choice
                    ws = best.get('workstation', {})
                    scores = best.get('scores', {})
                    env = best.get('environment', {})
                    
                    best_text = f"""
<b>🌟 推荐工位: {ws.get('name', '?')}</b><br>
楼层: {ws.get('floor', '?')}楼 | 区域: {ws.get('zone', '?')}<br>
<br>
综合评分: <span style="color: #4caf50; font-size: 16px; font-weight: bold;">{scores.get('final', '?')}分</span><br>
舒适度: {scores.get('comfort', '?')}分 | 偏好匹配: {scores.get('preference', '?')}分<br>
<br>
环境参数: {env.get('temperature', '--')}°C | {env.get('humidity', '--')}% 湿度
                    """
                    self.best_rec_label.setText(best_text)
                    self.best_rec_label.setTextFormat(Qt.RichText)
                except Exception as e:
                    logger.error(f"设置最佳推荐显示失败: {str(e)}")
            
            self.rec_table.setRowCount(len(recommendations))
            for row, rec in enumerate(recommendations):
                try:
                    ws = rec.get('workstation', {})
                    scores = rec.get('scores', {})
                    
                    ws_item = QTableWidgetItem(ws.get('name', '?'))
                    
                    final_item = QTableWidgetItem(f"{scores.get('final', '?')}")
                    final_item.setForeground(safe_color(UIConfig.COLORS['success']))
                    final_item.setFont(QFont('Microsoft YaHei', weight=QFont.Bold))
                    
                    self.rec_table.setItem(row, 0, ws_item)
                    self.rec_table.setItem(row, 1, final_item)
                    self.rec_table.setItem(row, 2, QTableWidgetItem(f"{scores.get('comfort', '?')}"))
                    self.rec_table.setItem(row, 3, QTableWidgetItem(f"{scores.get('preference', '?')}"))
                    self.rec_table.setItem(row, 4, QTableWidgetItem(f"{scores.get('peak', '?')}"))
                    self.rec_table.setItem(row, 5, QTableWidgetItem(f"{scores.get('equipment', '?')}"))
                except Exception as e:
                    logger.error(f"填充推荐表格失败: {str(e)}")
                    continue
                    
        except Exception as e:
            logger.error(f"执行推荐失败: {str(e)}", exc_info=True)
            QMessageBox.warning(self, "提示", f"执行推荐失败: {ErrorMessages.GENERAL_ERROR.format(error=str(e))}")
            
    def update_environment_data(self, env_data: Dict[int, Dict]):
        try:
            self.environment_data = env_data
        except Exception as e:
            logger.error(f"更新环境数据失败: {str(e)}")


class StatisticsPanel(QWidget):
    def __init__(self, 
                 db_manager,
                 parent=None):
        super().__init__(parent)
        self.db_manager = db_manager
        self.init_ui()
        
    def init_ui(self):
        layout = QVBoxLayout(self)
        
        title = QLabel("数据统计报表")
        title.setFont(QFont('Microsoft YaHei', 12, QFont.Bold))
        layout.addWidget(title)
        
        control_layout = QHBoxLayout()
        control_layout.addWidget(QLabel("统计天数:"))
        self.days_spin = QSpinBox()
        self.days_spin.setRange(7, 90)
        self.days_spin.setValue(30)
        control_layout.addWidget(self.days_spin)
        
        self.refresh_stat_btn = QPushButton("刷新统计")
        self.refresh_stat_btn.clicked.connect(self.refresh_statistics)
        control_layout.addWidget(self.refresh_stat_btn)
        control_layout.addStretch()
        layout.addLayout(control_layout)
        
        self.summary_group = QGroupBox("使用概览")
        summary_layout = QGridLayout(self.summary_group)
        
        self.total_usage_label = QLabel("总使用时长: -- 分钟")
        self.peak_hour_label = QLabel("高峰时段: --")
        self.most_used_label = QLabel("最常用工位: --")
        
        summary_layout.addWidget(self.total_usage_label, 0, 0)
        summary_layout.addWidget(self.peak_hour_label, 0, 1)
        summary_layout.addWidget(self.most_used_label, 1, 0)
        
        layout.addWidget(self.summary_group)
        
        tabs = QTabWidget()
        
        ws_tab = QWidget()
        ws_layout = QVBoxLayout(ws_tab)
        self.ws_stat_table = QTableWidget()
        self.ws_stat_table.setColumnCount(4)
        self.ws_stat_table.setHorizontalHeaderLabels(["工位", "使用次数", "总时长(分钟)", "排名"])
        self.ws_stat_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        ws_layout.addWidget(self.ws_stat_table)
        tabs.addTab(ws_tab, "工位使用统计")
        
        hourly_tab = QWidget()
        hourly_layout = QVBoxLayout(hourly_tab)
        self.hourly_table = QTableWidget()
        self.hourly_table.setColumnCount(3)
        self.hourly_table.setHorizontalHeaderLabels(["时段", "总使用时长(分钟)", "占比"])
        self.hourly_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        hourly_layout.addWidget(self.hourly_table)
        tabs.addTab(hourly_tab, "时段统计")
        
        layout.addWidget(tabs)
        
        self.refresh_statistics()
        
    def refresh_statistics(self):
        try:
            days = self.days_spin.value()
            
            stats = self.db_manager.get_usage_statistics(days)
            
            ws_stats = stats.get('workstation_stats', [])
            hourly_stats = stats.get('hourly_stats', {})
            
            total_minutes = sum(ws.get('total_minutes', 0) for ws in ws_stats)
            self.total_usage_label.setText(f"总使用时长: {total_minutes} 分钟")
            
            if hourly_stats:
                peak_hour = max(hourly_stats.items(), key=lambda x: x[1])[0]
                self.peak_hour_label.setText(f"高峰时段: {peak_hour}:00")
            
            if ws_stats:
                most_used = ws_stats[0].get('name', '?')
                self.most_used_label.setText(f"最常用工位: {most_used}")
            
            self.ws_stat_table.setRowCount(len(ws_stats))
            for row, ws in enumerate(ws_stats):
                try:
                    self.ws_stat_table.setItem(row, 0, QTableWidgetItem(ws.get('name', '?')))
                    self.ws_stat_table.setItem(row, 1, QTableWidgetItem(str(ws.get('usage_count', 0))))
                    self.ws_stat_table.setItem(row, 2, QTableWidgetItem(str(ws.get('total_minutes', 0))))
                    
                    rank_item = QTableWidgetItem(f"第 {row+1} 名")
                    if row == 0:
                        rank_item.setForeground(safe_color(UIConfig.COLORS['warning']))
                    self.ws_stat_table.setItem(row, 3, rank_item)
                except Exception as e:
                    logger.error(f"填充工位统计表格失败: {str(e)}")
                    continue
            
            sorted_hours = sorted(hourly_stats.items(), key=lambda x: x[1], reverse=True)
            total_hourly = sum(hourly_stats.values()) if hourly_stats else 1
            
            self.hourly_table.setRowCount(len(sorted_hours))
            for row, (hour, minutes) in enumerate(sorted_hours):
                try:
                    percentage = (minutes / total_hourly * 100) if total_hourly > 0 else 0
                    self.hourly_table.setItem(row, 0, QTableWidgetItem(f"{hour}:00 - {hour+1}:00"))
                    self.hourly_table.setItem(row, 1, QTableWidgetItem(str(minutes)))
                    self.hourly_table.setItem(row, 2, QTableWidgetItem(f"{percentage:.1f}%"))
                except Exception as e:
                    logger.error(f"填充时段统计表格失败: {str(e)}")
                    continue
                    
        except DatabaseException as e:
            logger.error(f"获取统计数据失败: {e.message}", exc_info=True)
            QMessageBox.warning(self, "提示", f"加载统计数据失败: {e.message}")
        except Exception as e:
            logger.error(f"刷新统计数据失败: {str(e)}", exc_info=True)
            QMessageBox.warning(self, "提示", f"加载统计数据失败: {ErrorMessages.GENERAL_ERROR.format(error=str(e))}")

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

from database import DatabaseManager
from sensor_simulator import EnvironmentSimulator, SensorUpdateThread
from ai_module import PeakPredictor, WorkstationRecommender


class WorkstationWidget(QWidget):
    clicked = pyqtSignal(int)
    
    def __init__(self, workstation: Dict, parent=None):
        super().__init__(parent)
        self.workstation = workstation
        self.is_available = workstation.get('is_available', 1)
        self.environment_data = None
        self.setMinimumSize(100, 80)
        self.setMaximumSize(120, 100)
        self.setCursor(Qt.PointingHandCursor)
        
    def mousePressEvent(self, event):
        self.clicked.emit(self.workstation['id'])
        
    def update_status(self, is_available: bool):
        self.is_available = is_available
        self.update()
        
    def update_environment(self, env_data: Dict):
        self.environment_data = env_data
        self.update()
        
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        
        rect = self.rect().adjusted(5, 5, -5, -5)
        
        if self.is_available:
            if self.environment_data:
                comfort = self.environment_data.get('comfort_score', 50)
                if comfort >= 80:
                    color = QColor(34, 197, 94)
                elif comfort >= 60:
                    color = QColor(162, 238, 145)
                elif comfort >= 40:
                    color = QColor(255, 193, 7)
                else:
                    color = QColor(220, 53, 69)
            else:
                color = QColor(34, 197, 94)
        else:
            color = QColor(220, 53, 69)
        
        painter.setBrush(QBrush(color))
        painter.setPen(QPen(QColor(50, 50, 50), 2))
        painter.drawRoundedRect(rect, 8, 8)
        
        painter.setPen(Qt.white)
        font = QFont('Microsoft YaHei', 10, QFont.Bold)
        painter.setFont(font)
        painter.drawText(rect, Qt.AlignCenter, self.workstation['name'])
        
        if self.environment_data:
            temp = self.environment_data.get('temperature', '--')
            hum = self.environment_data.get('humidity', '--')
            comfort = self.environment_data.get('comfort_score', '--')
            
            info_font = QFont('Microsoft YaHei', 7)
            painter.setFont(info_font)
            info_rect = rect.adjusted(0, 20, 0, 0)
            info_text = f"{temp}°C | {humidity}%\n舒适度: {comfort}"
            painter.drawText(info_rect, Qt.AlignHCenter | Qt.TextWordWrap, info_text)


class WorkstationMapWidget(QWidget):
    workstation_clicked = pyqtSignal(int)
    
    def __init__(self, db_manager: DatabaseManager, parent=None):
        super().__init__(parent)
        self.db_manager = db_manager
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
            ("空闲(舒适)", QColor(34, 197, 94)),
            ("空闲(一般)", QColor(255, 193, 7)),
            ("占用", QColor(220, 53, 69)),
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
        for i in reversed(range(self.map_layout.count())): 
            self.map_layout.itemAt(i).widget().setParent(None)
        
        floor = self.floor_combo.currentIndex() + 1
        all_workstations = self.db_manager.get_all_workstations()
        floor_workstations = [ws for ws in all_workstations if ws['floor'] == floor]
        
        zones = {}
        for ws in floor_workstations:
            zone = ws['zone']
            if zone not in zones:
                zones[zone] = []
            zones[zone].append(ws)
        
        for zone_name, workstations in zones.items():
            zone_group = QGroupBox(zone_name)
            zone_layout = QGridLayout(zone_group)
            
            max_x = max(ws['x_pos'] for ws in workstations)
            max_y = max(ws['y_pos'] for ws in workstations)
            
            for ws in workstations:
                ws_widget = WorkstationWidget(ws)
                ws_widget.clicked.connect(self.on_workstation_clicked)
                ws_id = ws['id']
                self.workstations[ws_id] = ws_widget
                
                if ws_id in self.environment_data:
                    ws_widget.update_environment(self.environment_data[ws_id])
                
                reservation = self.db_manager.get_reservation_by_workstation(ws_id)
                is_available = reservation is None
                ws_widget.update_status(is_available)
                
                zone_layout.addWidget(ws_widget, ws['y_pos'] - 1, ws['x_pos'] - 1)
            
            self.map_layout.addWidget(zone_group)
        
    def on_workstation_clicked(self, ws_id: int):
        self.workstation_clicked.emit(ws_id)
        
    def update_environment_data(self, env_data: Dict[int, Dict]):
        self.environment_data = env_data
        for ws_id, ws_widget in self.workstations.items():
            if ws_id in env_data:
                ws_widget.update_environment(env_data[ws_id])


class EnvironmentPanel(QWidget):
    def __init__(self, db_manager: DatabaseManager, parent=None):
        super().__init__(parent)
        self.db_manager = db_manager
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
        self.current_ws_id = ws_id
        workstation = self.db_manager.get_workstation_by_id(ws_id)
        
        if workstation:
            self.ws_name_label.setText(f"工位: {workstation['name']} ({workstation['zone']}, {workstation['floor']}楼)")
        
        if env_data:
            self.update_environment(env_data)
            
    def update_environment(self, env_data: Dict):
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
            if comfort >= 80:
                eval_text = "非常舒适"
                color = "color: #22c55e;"
            elif comfort >= 60:
                eval_text = "比较舒适"
                color = "color: #16a34a;"
            elif comfort >= 40:
                eval_text = "一般"
                color = "color: #eab308;"
            else:
                eval_text = "不太舒适"
                color = "color: #dc3545;"
            
            self.eval_label.setText(eval_text)
            self.eval_label.setStyleSheet(color)


class ReservationDialog(QDialog):
    def __init__(self, workstation: Dict, db_manager: DatabaseManager, parent=None):
        super().__init__(parent)
        self.workstation = workstation
        self.db_manager = db_manager
        self.setWindowTitle(f"预约工位 - {workstation['name']}")
        self.setMinimumWidth(400)
        self.init_ui()
        
    def init_ui(self):
        layout = QVBoxLayout(self)
        form_layout = QFormLayout()
        
        self.user_combo = QComboBox()
        users = self.db_manager.get_all_users()
        for user in users:
            self.user_combo.addItem(f"{user['name']} ({user['username']})", user['id'])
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
        
        info_label = QLabel(f"工位信息: {self.workstation['name']}\n"
                           f"楼层: {self.workstation['floor']}楼\n"
                           f"区域: {self.workstation['zone']}")
        layout.addWidget(info_label)
        
        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        
    def get_reservation_data(self) -> Dict:
        return {
            'workstation_id': self.workstation['id'],
            'user_id': self.user_combo.currentData(),
            'start_time': self.start_time.dateTime().toPyDateTime(),
            'end_time': self.end_time.dateTime().toPyDateTime()
        }


class ReservationPanel(QWidget):
    def __init__(self, db_manager: DatabaseManager, parent=None):
        super().__init__(parent)
        self.db_manager = db_manager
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
        reservations = self.db_manager.get_active_reservations()
        self.res_table.setRowCount(len(reservations))
        
        for row, res in enumerate(reservations):
            self.res_table.setItem(row, 0, QTableWidgetItem(res['workstation_name']))
            self.res_table.setItem(row, 1, QTableWidgetItem(res['user_name']))
            self.res_table.setItem(row, 2, QTableWidgetItem(res['start_time']))
            self.res_table.setItem(row, 3, QTableWidgetItem(res['end_time']))
            
            status_item = QTableWidgetItem("进行中")
            status_item.setForeground(QColor(22, 163, 74))
            self.res_table.setItem(row, 4, status_item)
            
            self.res_table.item(row, 0).setData(Qt.UserRole, res['id'])
            
    def cancel_selected_reservation(self):
        selected = self.res_table.selectedItems()
        if not selected:
            QMessageBox.warning(self, "提示", "请先选择要取消的预约")
            return
            
        row = selected[0].row()
        res_id = self.res_table.item(row, 0).data(Qt.UserRole)
        
        reply = QMessageBox.question(self, "确认", "确定要取消这个预约吗？",
                                    QMessageBox.Yes | QMessageBox.No)
        
        if reply == QMessageBox.Yes:
            self.db_manager.cancel_reservation(res_id)
            self.refresh_reservations()
            QMessageBox.information(self, "成功", "预约已取消")


class AIPanel(QWidget):
    def __init__(self, db_manager: DatabaseManager, 
                 peak_predictor: PeakPredictor,
                 recommender: WorkstationRecommender,
                 parent=None):
        super().__init__(parent)
        self.db_manager = db_manager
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
        target_date = self.predict_date.date().toPyDate()
        predictions = self.peak_predictor.predict_peak_hours(target_date)
        summary = self.peak_predictor.get_peak_summary(predictions)
        
        if summary['has_peak']:
            peak_hours = ", ".join([f"{h}:00" for h in summary['all_peak_hours']])
            summary_text = f"""
<b>预测结果:</b><br>
- 预计有 <span style="color: #dc3545; font-weight: bold;">{summary['peak_count']}</span> 个高峰时段<br>
- 高强度高峰: <span style="color: #dc3545;">{summary['high_intensity_count']}</span> 个<br>
- 高峰时段: {peak_hours}<br>
- 最高概率: {summary['max_probability']:.1%}
            """
        else:
            summary_text = "<b>预测结果:</b><br>当日预计无明显高峰时段"
        
        self.peak_summary.setText(summary_text)
        self.peak_summary.setTextFormat(Qt.RichText)
        
        self.peak_table.setRowCount(len(predictions))
        for row, pred in enumerate(predictions):
            hour_item = QTableWidgetItem(f"{pred['hour']}:00 - {pred['hour']+1}:00")
            prob_item = QTableWidgetItem(f"{pred['peak_probability']:.1%}")
            
            is_peak_item = QTableWidgetItem("是" if pred['is_peak'] else "否")
            if pred['is_peak']:
                is_peak_item.setForeground(QColor(220, 53, 69))
                is_peak_item.setFont(QFont('Microsoft YaHei', weight=QFont.Bold))
            
            intensity_map = {'high': '高', 'medium': '中', 'low': '低'}
            intensity_item = QTableWidgetItem(intensity_map.get(pred['intensity'], '-'))
            if pred['intensity'] == 'high':
                intensity_item.setForeground(QColor(220, 53, 69))
            
            self.peak_table.setItem(row, 0, hour_item)
            self.peak_table.setItem(row, 1, prob_item)
            self.peak_table.setItem(row, 2, is_peak_item)
            self.peak_table.setItem(row, 3, intensity_item)
            
    def run_recommendation(self):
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
        
        all_workstations = self.db_manager.get_all_workstations()
        
        available_workstations = []
        for ws in all_workstations:
            reservation = self.db_manager.get_reservation_by_workstation(ws['id'])
            if reservation is None:
                available_workstations.append(ws)
        
        if not available_workstations:
            QMessageBox.warning(self, "提示", "当前没有可用的工位")
            return
        
        recommendations = self.recommender.recommend_workstations(
            available_workstations, self.environment_data, preferences
        )
        
        summary = self.recommender.get_recommendation_summary(recommendations)
        
        if summary['best_choice']:
            best = summary['best_choice']
            ws = best['workstation']
            scores = best['scores']
            env = best.get('environment', {})
            
            best_text = f"""
<b>🌟 推荐工位: {ws['name']}</b><br>
楼层: {ws['floor']}楼 | 区域: {ws['zone']}<br>
<br>
综合评分: <span style="color: #4caf50; font-size: 16px; font-weight: bold;">{scores['final']}分</span><br>
舒适度: {scores['comfort']}分 | 偏好匹配: {scores['preference']}分<br>
<br>
环境参数: {env.get('temperature', '--')}°C | {env.get('humidity', '--')}% 湿度
            """
            self.best_rec_label.setText(best_text)
            self.best_rec_label.setTextFormat(Qt.RichText)
        
        self.rec_table.setRowCount(len(recommendations))
        for row, rec in enumerate(recommendations):
            ws = rec['workstation']
            scores = rec['scores']
            
            ws_item = QTableWidgetItem(ws['name'])
            
            final_item = QTableWidgetItem(f"{scores['final']}")
            final_item.setForeground(QColor(76, 175, 80))
            final_item.setFont(QFont('Microsoft YaHei', weight=QFont.Bold))
            
            self.rec_table.setItem(row, 0, ws_item)
            self.rec_table.setItem(row, 1, final_item)
            self.rec_table.setItem(row, 2, QTableWidgetItem(f"{scores['comfort']}"))
            self.rec_table.setItem(row, 3, QTableWidgetItem(f"{scores['preference']}"))
            self.rec_table.setItem(row, 4, QTableWidgetItem(f"{scores['peak']}"))
            self.rec_table.setItem(row, 5, QTableWidgetItem(f"{scores['equipment']}"))
            
    def update_environment_data(self, env_data: Dict[int, Dict]):
        self.environment_data = env_data


class StatisticsPanel(QWidget):
    def __init__(self, db_manager: DatabaseManager, parent=None):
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
        days = self.days_spin.value()
        stats = self.db_manager.get_usage_statistics(days)
        
        ws_stats = stats.get('workstation_stats', [])
        hourly_stats = stats.get('hourly_stats', {})
        daily_stats = stats.get('daily_stats', {})
        
        total_minutes = sum(ws.get('total_minutes', 0) for ws in ws_stats)
        self.total_usage_label.setText(f"总使用时长: {total_minutes} 分钟")
        
        if hourly_stats:
            peak_hour = max(hourly_stats.items(), key=lambda x: x[1])[0]
            self.peak_hour_label.setText(f"高峰时段: {peak_hour}:00")
        
        if ws_stats:
            most_used = ws_stats[0]['name']
            self.most_used_label.setText(f"最常用工位: {most_used}")
        
        self.ws_stat_table.setRowCount(len(ws_stats))
        for row, ws in enumerate(ws_stats):
            self.ws_stat_table.setItem(row, 0, QTableWidgetItem(ws['name']))
            self.ws_stat_table.setItem(row, 1, QTableWidgetItem(str(ws['usage_count'])))
            self.ws_stat_table.setItem(row, 2, QTableWidgetItem(str(ws['total_minutes'])))
            
            rank_item = QTableWidgetItem(f"第 {row+1} 名")
            if row == 0:
                rank_item.setForeground(QColor(255, 193, 7))
            self.ws_stat_table.setItem(row, 3, rank_item)
        
        sorted_hours = sorted(hourly_stats.items(), key=lambda x: x[1], reverse=True)
        total_hourly = sum(hourly_stats.values()) if hourly_stats else 1
        
        self.hourly_table.setRowCount(len(sorted_hours))
        for row, (hour, minutes) in enumerate(sorted_hours):
            percentage = (minutes / total_hourly * 100) if total_hourly > 0 else 0
            self.hourly_table.setItem(row, 0, QTableWidgetItem(f"{hour}:00 - {hour+1}:00"))
            self.hourly_table.setItem(row, 1, QTableWidgetItem(str(minutes)))
            self.hourly_table.setItem(row, 2, QTableWidgetItem(f"{percentage:.1f}%"))

import sys
from datetime import datetime, timedelta
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QTabWidget, QLabel, QPushButton, QMessageBox, QStatusBar,
    QToolBar, QAction, QMenu
)
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QFont, QIcon, QColor

from database import DatabaseManager
from sensor_simulator import EnvironmentSimulator, SensorUpdateThread
from ai_module import PeakPredictor, WorkstationRecommender
from gui_components import (
    WorkstationMapWidget, EnvironmentPanel, ReservationPanel,
    AIPanel, StatisticsPanel, ReservationDialog
)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        
        self.db_manager = DatabaseManager()
        self.env_simulator = EnvironmentSimulator()
        self.peak_predictor = PeakPredictor()
        self.recommender = WorkstationRecommender()
        
        self.sensor_thread = None
        self.current_workstation_id = None
        
        self.init_ui()
        self.init_menu_bar()
        self.init_toolbar()
        self.init_status_bar()
        self.start_sensor_updates()
        
        self.setWindowTitle("智享工位 - 智能工位管理系统")
        self.setMinimumSize(1200, 800)
        self.show()
        
    def init_ui(self):
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        
        main_layout = QVBoxLayout(central_widget)
        
        header_layout = QHBoxLayout()
        
        title_label = QLabel("🏢 智享工位")
        title_label.setFont(QFont('Microsoft YaHei', 18, QFont.Bold))
        title_label.setStyleSheet("color: #1976d2;")
        header_layout.addWidget(title_label)
        
        header_layout.addStretch()
        
        self.time_label = QLabel()
        self.time_label.setFont(QFont('Microsoft YaHei', 10))
        header_layout.addWidget(self.time_label)
        
        self.status_indicator = QLabel("● 系统运行中")
        self.status_indicator.setStyleSheet("color: #4caf50; font-weight: bold;")
        header_layout.addWidget(self.status_indicator)
        
        main_layout.addLayout(header_layout)
        
        main_splitter = QSplitter(Qt.Horizontal)
        
        left_widget = QWidget()
        left_layout = QVBoxLayout(left_widget)
        left_layout.setContentsMargins(0, 0, 0, 0)
        
        self.tabs = QTabWidget()
        
        self.map_tab = QWidget()
        map_layout = QVBoxLayout(self.map_tab)
        self.workstation_map = WorkstationMapWidget(self.db_manager)
        self.workstation_map.workstation_clicked.connect(self.on_workstation_selected)
        map_layout.addWidget(self.workstation_map)
        
        map_btn_layout = QHBoxLayout()
        self.reserve_btn = QPushButton("预约当前工位")
        self.reserve_btn.clicked.connect(self.reserve_current_workstation)
        self.reserve_btn.setEnabled(False)
        map_btn_layout.addWidget(self.reserve_btn)
        
        self.release_btn = QPushButton("释放当前工位")
        self.release_btn.clicked.connect(self.release_current_workstation)
        self.release_btn.setEnabled(False)
        map_btn_layout.addWidget(self.release_btn)
        
        map_btn_layout.addStretch()
        map_layout.addLayout(map_btn_layout)
        
        self.tabs.addTab(self.map_tab, "📍 工位地图")
        
        self.reservation_tab = ReservationPanel(self.db_manager)
        self.tabs.addTab(self.reservation_tab, "📋 预约管理")
        
        self.ai_tab = AIPanel(self.db_manager, self.peak_predictor, self.recommender)
        self.tabs.addTab(self.ai_tab, "🤖 AI智能推荐")
        
        self.stats_tab = StatisticsPanel(self.db_manager)
        self.tabs.addTab(self.stats_tab, "📊 数据统计")
        
        left_layout.addWidget(self.tabs)
        main_splitter.addWidget(left_widget)
        
        self.env_panel = EnvironmentPanel(self.db_manager)
        self.env_panel.setMinimumWidth(280)
        main_splitter.addWidget(self.env_panel)
        
        main_splitter.setSizes([900, 300])
        main_layout.addWidget(main_splitter)
        
        self.time_timer = QTimer()
        self.time_timer.timeout.connect(self.update_time)
        self.time_timer.start(1000)
        self.update_time()
        
    def init_menu_bar(self):
        menubar = self.menuBar()
        
        file_menu = menubar.addMenu("文件(&F)")
        
        refresh_action = QAction("刷新数据", self)
        refresh_action.setShortcut("F5")
        refresh_action.triggered.connect(self.refresh_all_data)
        file_menu.addAction(refresh_action)
        
        file_menu.addSeparator()
        
        exit_action = QAction("退出", self)
        exit_action.setShortcut("Ctrl+Q")
        exit_action.triggered.connect(self.close)
        file_menu.addAction(exit_action)
        
        tools_menu = menubar.addMenu("工具(&T)")
        
        simulate_peak_action = QAction("模拟高峰时段", self)
        simulate_peak_action.triggered.connect(self.simulate_peak_hour)
        tools_menu.addAction(simulate_peak_action)
        
        help_menu = menubar.addMenu("帮助(&H)")
        
        about_action = QAction("关于", self)
        about_action.triggered.connect(self.show_about)
        help_menu.addAction(about_action)
        
    def init_toolbar(self):
        toolbar = self.addToolBar("主工具栏")
        toolbar.setMovable(False)
        
        refresh_action = QAction("🔄 刷新", self)
        refresh_action.triggered.connect(self.refresh_all_data)
        toolbar.addAction(refresh_action)
        
        toolbar.addSeparator()
        
        reserve_action = QAction("📅 预约工位", self)
        reserve_action.triggered.connect(self.show_reservation_dialog_for_selected)
        toolbar.addAction(reserve_action)
        
        toolbar.addSeparator()
        
        predict_action = QAction("🔮 高峰预测", self)
        predict_action.triggered.connect(lambda: self.tabs.setCurrentIndex(2))
        toolbar.addAction(predict_action)
        
    def init_status_bar(self):
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        
        self.status_bar.showMessage("就绪 | 智享工位系统已启动")
        
        self.available_count_label = QLabel()
        self.status_bar.addPermanentWidget(self.available_count_label)
        
        self.total_count_label = QLabel()
        self.status_bar.addPermanentWidget(self.total_count_label)
        
        self.update_workstation_counts()
        
    def update_time(self):
        now = datetime.now()
        self.time_label.setText(now.strftime("当前时间: %Y-%m-%d %H:%M:%S"))
        
    def update_workstation_counts(self):
        all_workstations = self.db_manager.get_all_workstations()
        total = len(all_workstations)
        
        available = 0
        for ws in all_workstations:
            reservation = self.db_manager.get_reservation_by_workstation(ws['id'])
            if reservation is None:
                available += 1
        
        self.available_count_label.setText(f"可用: {available}/{total} ")
        self.total_count_label.setText(f"总工位数: {total}")
        
    def start_sensor_updates(self):
        all_workstations = self.db_manager.get_all_workstations()
        ws_ids = [ws['id'] for ws in all_workstations]
        
        self.sensor_thread = SensorUpdateThread(self.env_simulator, ws_ids, 5000)
        self.sensor_thread.data_updated.connect(self.on_sensor_data_updated)
        self.sensor_thread.start()
        
    def on_sensor_data_updated(self, env_data: dict):
        self.workstation_map.update_environment_data(env_data)
        self.ai_tab.update_environment_data(env_data)
        
        if self.current_workstation_id and self.current_workstation_id in env_data:
            self.env_panel.update_environment(env_data[self.current_workstation_id])
            
    def on_workstation_selected(self, ws_id: int):
        self.current_workstation_id = ws_id
        
        workstation = self.db_manager.get_workstation_by_id(ws_id)
        env_data = self.sensor_thread.simulator.get_environment_data(ws_id)
        comfort_score = self.sensor_thread.simulator.calculate_comfort_score(env_data)
        env_data['comfort_score'] = comfort_score
        
        self.env_panel.update_for_workstation(ws_id, env_data)
        
        reservation = self.db_manager.get_reservation_by_workstation(ws_id)
        self.reserve_btn.setEnabled(reservation is None)
        self.release_btn.setEnabled(reservation is not None)
        
        if reservation:
            self.status_bar.showMessage(f"已选择工位 {workstation['name']} - 当前被 {reservation['user_name']} 占用")
        else:
            self.status_bar.showMessage(f"已选择工位 {workstation['name']} - 空闲可用")
            
    def reserve_current_workstation(self):
        if not self.current_workstation_id:
            QMessageBox.warning(self, "提示", "请先选择一个工位")
            return
            
        workstation = self.db_manager.get_workstation_by_id(self.current_workstation_id)
        if not workstation:
            return
            
        reservation = self.db_manager.get_reservation_by_workstation(self.current_workstation_id)
        if reservation:
            QMessageBox.warning(self, "提示", "该工位已被占用")
            return
            
        self.show_reservation_dialog(workstation)
        
    def show_reservation_dialog_for_selected(self):
        if not self.current_workstation_id:
            QMessageBox.warning(self, "提示", "请先在工位地图中选择一个工位")
            return
            
        workstation = self.db_manager.get_workstation_by_id(self.current_workstation_id)
        if workstation:
            self.show_reservation_dialog(workstation)
            
    def show_reservation_dialog(self, workstation: dict):
        dialog = ReservationDialog(workstation, self.db_manager, self)
        if dialog.exec_() == dialog.Accepted:
            res_data = dialog.get_reservation_data()
            
            try:
                if res_data['end_time'] <= res_data['start_time']:
                    QMessageBox.warning(self, "错误", "结束时间必须晚于开始时间")
                    return
                    
                res_id = self.db_manager.create_reservation(
                    res_data['workstation_id'],
                    res_data['user_id'],
                    res_data['start_time'],
                    res_data['end_time']
                )
                
                self.refresh_all_data()
                QMessageBox.information(self, "成功", f"工位预约成功！\n预约ID: {res_id}")
                
            except Exception as e:
                QMessageBox.critical(self, "错误", f"预约失败: {str(e)}")
                
    def release_current_workstation(self):
        if not self.current_workstation_id:
            QMessageBox.warning(self, "提示", "请先选择一个工位")
            return
            
        reservation = self.db_manager.get_reservation_by_workstation(self.current_workstation_id)
        if not reservation:
            QMessageBox.warning(self, "提示", "该工位未被预约")
            return
            
        reply = QMessageBox.question(
            self, "确认释放",
            f"确定要释放工位 {reservation['workstation_name']} 吗？\n"
            f"当前预约用户: {reservation['user_name']}",
            QMessageBox.Yes | QMessageBox.No
        )
        
        if reply == QMessageBox.Yes:
            self.db_manager.cancel_reservation(reservation['id'])
            self.refresh_all_data()
            QMessageBox.information(self, "成功", "工位已释放")
            
    def refresh_all_data(self):
        self.workstation_map.refresh_map()
        self.reservation_tab.refresh_reservations()
        self.stats_tab.refresh_statistics()
        self.update_workstation_counts()
        
        if self.current_workstation_id:
            workstation = self.db_manager.get_workstation_by_id(self.current_workstation_id)
            reservation = self.db_manager.get_reservation_by_workstation(self.current_workstation_id)
            self.reserve_btn.setEnabled(reservation is None)
            self.release_btn.setEnabled(reservation is not None)
            
    def simulate_peak_hour(self):
        reply = QMessageBox.question(
            self, "模拟高峰",
            "此操作将模拟高峰时段，随机占用多个工位。\n是否继续？",
            QMessageBox.Yes | QMessageBox.No
        )
        
        if reply == QMessageBox.Yes:
            all_workstations = self.db_manager.get_all_workstations()
            users = self.db_manager.get_all_users()
            
            from random import sample, choice
            num_to_reserve = min(8, len(all_workstations))
            selected_workstations = sample(all_workstations, num_to_reserve)
            
            now = datetime.now()
            end_time = now + timedelta(hours=2)
            
            for ws in selected_workstations:
                reservation = self.db_manager.get_reservation_by_workstation(ws['id'])
                if reservation is None:
                    user = choice(users)
                    self.db_manager.create_reservation(ws['id'], user['id'], now, end_time)
                    
            self.refresh_all_data()
            QMessageBox.information(self, "完成", f"已模拟高峰时段，占用了 {num_to_reserve} 个工位")
            
    def show_about(self):
        QMessageBox.about(
            self, "关于智享工位",
            """
            <h3>智享工位 v1.0</h3>
            <p>智能工位管理系统</p>
            <p>功能特性:</p>
            <ul>
            <li>实时工位状态可视化</li>
            <li>环境参数模拟与展示</li>
            <li>工位预约与释放管理</li>
            <li>AI高峰时段预测</li>
            <li>智能工位推荐</li>
            <li>数据统计报表</li>
            </ul>
            <p>使用 Python + PyQt5 开发</p>
            """
        )
        
    def closeEvent(self, event):
        if self.sensor_thread:
            self.sensor_thread.stop()
            
        event.accept()


def main():
    app = QApplication(sys.argv)
    app.setStyle('Fusion')
    
    app.setStyleSheet("""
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
    """)
    
    window = MainWindow()
    sys.exit(app.exec_())


if __name__ == '__main__':
    main()

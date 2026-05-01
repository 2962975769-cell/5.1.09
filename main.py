import sys
import logging
from datetime import datetime, timedelta
from random import sample, choice

from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QTabWidget, QLabel, QPushButton, QMessageBox, QStatusBar,
    QToolBar, QAction, QMenu, QSplitter
)
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QFont, QColor

from config import UIConfig, SensorConfig, ErrorMessages
from database import DatabaseManager, DatabaseException
from sensor_simulator import EnvironmentSimulator, SensorUpdateThread, SensorException
from ai_module import PeakPredictor, WorkstationRecommender, AIException
from workspace_service import (
    ServiceManager, ServiceResult,
    WorkstationService, ReservationService, UserService
)
from gui_components import (
    WorkstationMapWidget, EnvironmentPanel, ReservationPanel,
    AIPanel, StatisticsPanel, ReservationDialog
)


logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        
        try:
            self.db_manager = DatabaseManager()
            self.service_manager = ServiceManager(self.db_manager)
            
            self.env_simulator = EnvironmentSimulator()
            self.peak_predictor = PeakPredictor()
            self.recommender = WorkstationRecommender()
        except DatabaseException as e:
            logger.critical(f"数据库初始化失败: {e.message}", exc_info=True)
            QMessageBox.critical(None, "系统错误", f"数据库初始化失败:\n{e.message}")
            sys.exit(1)
        except SensorException as e:
            logger.critical(f"传感器模拟器初始化失败: {e.message}", exc_info=True)
            QMessageBox.critical(None, "系统错误", f"传感器模拟器初始化失败:\n{e.message}")
            sys.exit(1)
        except AIException as e:
            logger.critical(f"AI模块初始化失败: {e.message}", exc_info=True)
            QMessageBox.critical(None, "系统错误", f"AI模块初始化失败:\n{e.message}")
            sys.exit(1)
        except Exception as e:
            logger.critical(f"系统初始化失败: {str(e)}", exc_info=True)
            QMessageBox.critical(None, "系统错误", f"系统初始化失败:\n{str(e)}")
            sys.exit(1)
        
        self.sensor_thread = None
        self.current_workstation_id = None
        
        try:
            self.init_ui()
            self.init_menu_bar()
            self.init_toolbar()
            self.init_status_bar()
            self.start_sensor_updates()
        except Exception as e:
            logger.critical(f"UI初始化失败: {str(e)}", exc_info=True)
            QMessageBox.critical(None, "系统错误", f"UI初始化失败:\n{str(e)}")
            sys.exit(1)
        
        self.setWindowTitle("智享工位 - 智能工位管理系统")
        self.setMinimumSize(*UIConfig.WINDOW_MIN_SIZE)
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
        self.workstation_map = WorkstationMapWidget(
            self.service_manager.workstation_service,
            self.service_manager.reservation_service
        )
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
        
        self.reservation_tab = ReservationPanel(self.service_manager.reservation_service)
        self.tabs.addTab(self.reservation_tab, "📋 预约管理")
        
        self.ai_tab = AIPanel(
            self.service_manager.workstation_service,
            self.service_manager.reservation_service,
            self.peak_predictor,
            self.recommender
        )
        self.tabs.addTab(self.ai_tab, "🤖 AI智能推荐")
        
        self.stats_tab = StatisticsPanel(self.db_manager)
        self.tabs.addTab(self.stats_tab, "📊 数据统计")
        
        left_layout.addWidget(self.tabs)
        main_splitter.addWidget(left_widget)
        
        self.env_panel = EnvironmentPanel(self.service_manager.workstation_service)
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
        try:
            now = datetime.now()
            self.time_label.setText(now.strftime("当前时间: %Y-%m-%d %H:%M:%S"))
        except Exception as e:
            logger.error(f"更新时间失败: {str(e)}")
        
    def update_workstation_counts(self):
        try:
            ws_result = self.service_manager.workstation_service.get_workstation_counts()
            if not ws_result:
                logger.warning(f"获取工位统计失败: {ws_result.message if hasattr(ws_result, 'message') else '未知错误'}")
                return
            
            counts = ws_result.data
            total = counts.get('total', 0)
            available = counts.get('available', 0)
            
            self.available_count_label.setText(f"可用: {available}/{total} ")
            self.total_count_label.setText(f"总工位数: {total}")
        except DatabaseException as e:
            logger.error(f"获取工位统计失败: {e.message}", exc_info=True)
        except Exception as e:
            logger.error(f"更新工位统计失败: {str(e)}", exc_info=True)
        
    def start_sensor_updates(self):
        try:
            ws_result = self.service_manager.workstation_service.get_all_workstations()
            if not ws_result:
                logger.warning(f"获取工位列表失败: {ws_result.message if hasattr(ws_result, 'message') else '未知错误'}")
                return
            
            all_workstations = ws_result.data
            ws_ids = [ws['id'] for ws in all_workstations]
            
            self.sensor_thread = SensorUpdateThread(
                self.env_simulator, 
                ws_ids, 
                SensorConfig.UPDATE_INTERVAL_MS
            )
            self.sensor_thread.data_updated.connect(self.on_sensor_data_updated)
            self.sensor_thread.error_occurred.connect(self.on_sensor_error)
            self.sensor_thread.start()
            
            logger.info("传感器更新线程已启动")
        except SensorException as e:
            logger.error(f"启动传感器线程失败: {e.message}", exc_info=True)
            self.status_bar.showMessage(f"传感器启动失败: {e.message}")
        except Exception as e:
            logger.error(f"启动传感器线程失败: {str(e)}", exc_info=True)
            self.status_bar.showMessage(f"传感器启动失败: {ErrorMessages.GENERAL_ERROR.format(error=str(e))}")
        
    def on_sensor_error(self, error_msg: str):
        try:
            logger.error(f"传感器错误: {error_msg}")
            self.status_indicator.setText("● 系统运行中 (传感器警告)")
            self.status_indicator.setStyleSheet("color: #ff9800; font-weight: bold;")
        except Exception as e:
            logger.error(f"处理传感器错误失败: {str(e)}")
        
    def on_sensor_data_updated(self, env_data: dict):
        try:
            self.workstation_map.update_environment_data(env_data)
            self.ai_tab.update_environment_data(env_data)
            
            if self.current_workstation_id and self.current_workstation_id in env_data:
                self.env_panel.update_environment(env_data[self.current_workstation_id])
        except Exception as e:
            logger.error(f"处理传感器数据更新失败: {str(e)}")
            
    def on_workstation_selected(self, ws_id: int):
        try:
            self.current_workstation_id = ws_id
            
            ws_result = self.service_manager.workstation_service.get_workstation_by_id(ws_id)
            if not ws_result:
                logger.warning(f"获取工位 {ws_id} 失败: {ws_result.message if hasattr(ws_result, 'message') else '未知错误'}")
                return
            
            workstation = ws_result.data
            
            try:
                env_data = self.sensor_thread.simulator.get_environment_data(ws_id)
                comfort_score = self.sensor_thread.simulator.calculate_comfort_score(env_data)
                env_data['comfort_score'] = comfort_score
            except SensorException as e:
                logger.error(f"获取环境数据失败: {e.message}", exc_info=True)
                env_data = {}
            
            self.env_panel.update_for_workstation(ws_id, env_data)
            
            res_result = self.service_manager.reservation_service.get_reservation_by_workstation(ws_id)
            is_available = res_result.data is None
            
            self.reserve_btn.setEnabled(is_available)
            self.release_btn.setEnabled(not is_available)
            
            ws_name = workstation.get('name', '?')
            if res_result.data:
                user_name = res_result.data.get('user_name', '?')
                self.status_bar.showMessage(f"已选择工位 {ws_name} - 当前被 {user_name} 占用")
            else:
                self.status_bar.showMessage(f"已选择工位 {ws_name} - 空闲可用")
        except DatabaseException as e:
            logger.error(f"选择工位失败: {e.message}", exc_info=True)
            QMessageBox.warning(self, "提示", f"选择工位失败: {e.message}")
        except Exception as e:
            logger.error(f"选择工位失败: {str(e)}", exc_info=True)
            
    def reserve_current_workstation(self):
        try:
            if not self.current_workstation_id:
                QMessageBox.warning(self, "提示", "请先选择一个工位")
                return
            
            ws_result = self.service_manager.workstation_service.get_workstation_by_id(
                self.current_workstation_id
            )
            if not ws_result:
                QMessageBox.warning(self, "提示", "无法获取工位信息")
                return
            
            workstation = ws_result.data
            
            res_result = self.service_manager.reservation_service.get_reservation_by_workstation(
                self.current_workstation_id
            )
            if res_result.data is not None:
                QMessageBox.warning(self, "提示", "该工位已被占用")
                return
            
            self.show_reservation_dialog(workstation)
        except DatabaseException as e:
            logger.error(f"准备预约工位失败: {e.message}", exc_info=True)
            QMessageBox.warning(self, "提示", f"准备预约工位失败: {e.message}")
        except Exception as e:
            logger.error(f"准备预约工位失败: {str(e)}", exc_info=True)
            
    def show_reservation_dialog_for_selected(self):
        try:
            if not self.current_workstation_id:
                QMessageBox.warning(self, "提示", "请先在工位地图中选择一个工位")
                return
            
            ws_result = self.service_manager.workstation_service.get_workstation_by_id(
                self.current_workstation_id
            )
            if ws_result:
                self.show_reservation_dialog(ws_result.data)
        except DatabaseException as e:
            logger.error(f"准备预约失败: {e.message}", exc_info=True)
            QMessageBox.warning(self, "提示", f"准备预约失败: {e.message}")
        except Exception as e:
            logger.error(f"准备预约失败: {str(e)}", exc_info=True)
            
    def show_reservation_dialog(self, workstation: dict):
        try:
            dialog = ReservationDialog(
                workstation, 
                self.service_manager.user_service, 
                self
            )
            if dialog.exec_() == dialog.Accepted:
                res_data = dialog.get_reservation_data()
                
                try:
                    if not res_data:
                        QMessageBox.warning(self, "错误", "无法获取预约数据")
                        return
                    
                    start_time = res_data.get('start_time')
                    end_time = res_data.get('end_time')
                    workstation_id = res_data.get('workstation_id')
                    user_id = res_data.get('user_id')
                    
                    if not all([start_time, end_time, workstation_id, user_id]):
                        QMessageBox.warning(self, "错误", "预约数据不完整")
                        return
                    
                    valid, message = self.service_manager.reservation_service.validate_reservation_time(
                        start_time, end_time
                    )
                    if not valid:
                        QMessageBox.warning(self, "错误", message)
                        return
                    
                    res_result = self.service_manager.reservation_service.create_reservation(
                        workstation_id, user_id, start_time, end_time
                    )
                    
                    if res_result:
                        self.refresh_all_data()
                        QMessageBox.information(
                            self, "成功", 
                            f"工位预约成功！\n预约ID: {res_result.data.get('reservation_id', '?')}"
                        )
                    else:
                        QMessageBox.warning(
                            self, "失败", 
                            f"预约失败: {res_result.message if hasattr(res_result, 'message') else '未知错误'}"
                        )
                        
                except DatabaseException as e:
                    logger.error(f"创建预约失败: {e.message}", exc_info=True)
                    QMessageBox.critical(self, "错误", f"预约失败: {e.message}")
                except Exception as e:
                    logger.error(f"创建预约失败: {str(e)}", exc_info=True)
                    QMessageBox.critical(self, "错误", f"预约失败: {ErrorMessages.GENERAL_ERROR.format(error=str(e))}")
        except Exception as e:
            logger.error(f"显示预约对话框失败: {str(e)}", exc_info=True)
            
    def release_current_workstation(self):
        try:
            if not self.current_workstation_id:
                QMessageBox.warning(self, "提示", "请先选择一个工位")
                return
            
            res_result = self.service_manager.reservation_service.get_reservation_by_workstation(
                self.current_workstation_id
            )
            if res_result.data is None:
                QMessageBox.warning(self, "提示", "该工位未被预约")
                return
            
            reservation = res_result.data
            ws_name = reservation.get('workstation_name', '?')
            user_name = reservation.get('user_name', '?')
            res_id = reservation.get('id')
            
            reply = QMessageBox.question(
                self, "确认释放",
                f"确定要释放工位 {ws_name} 吗？\n"
                f"当前预约用户: {user_name}",
                QMessageBox.Yes | QMessageBox.No
            )
            
            if reply == QMessageBox.Yes:
                cancel_result = self.service_manager.reservation_service.cancel_reservation(res_id)
                if cancel_result:
                    self.refresh_all_data()
                    QMessageBox.information(self, "成功", "工位已释放")
                else:
                    QMessageBox.warning(
                        self, "失败", 
                        f"释放工位失败: {cancel_result.message if hasattr(cancel_result, 'message') else '未知错误'}"
                    )
        except DatabaseException as e:
            logger.error(f"释放工位失败: {e.message}", exc_info=True)
            QMessageBox.warning(self, "提示", f"释放工位失败: {e.message}")
        except Exception as e:
            logger.error(f"释放工位失败: {str(e)}", exc_info=True)
            
    def refresh_all_data(self):
        try:
            self.workstation_map.refresh_map()
            self.reservation_tab.refresh_reservations()
            self.stats_tab.refresh_statistics()
            self.update_workstation_counts()
            
            if self.current_workstation_id:
                ws_result = self.service_manager.workstation_service.get_workstation_by_id(
                    self.current_workstation_id
                )
                res_result = self.service_manager.reservation_service.get_reservation_by_workstation(
                    self.current_workstation_id
                )
                
                is_available = res_result.data is None
                self.reserve_btn.setEnabled(is_available)
                self.release_btn.setEnabled(not is_available)
        except Exception as e:
            logger.error(f"刷新数据失败: {str(e)}", exc_info=True)
            self.status_bar.showMessage(f"刷新数据失败: {str(e)}")
            
    def simulate_peak_hour(self):
        try:
            reply = QMessageBox.question(
                self, "模拟高峰",
                "此操作将模拟高峰时段，随机占用多个工位。\n是否继续？",
                QMessageBox.Yes | QMessageBox.No
            )
            
            if reply != QMessageBox.Yes:
                return
            
            ws_result = self.service_manager.workstation_service.get_all_workstations()
            users_result = self.service_manager.user_service.get_all_users()
            
            if not ws_result or not users_result:
                QMessageBox.warning(self, "提示", "无法获取工位或用户列表")
                return
            
            all_workstations = ws_result.data
            users = users_result.data
            
            num_to_reserve = min(8, len(all_workstations))
            selected_workstations = sample(all_workstations, num_to_reserve)
            
            now = datetime.now()
            end_time = now + timedelta(hours=2)
            
            success_count = 0
            for ws in selected_workstations:
                try:
                    ws_id = ws.get('id')
                    if not ws_id:
                        continue
                    
                    res_result = self.service_manager.reservation_service.get_reservation_by_workstation(ws_id)
                    if res_result.data is not None:
                        continue
                    
                    user = choice(users)
                    user_id = user.get('id')
                    if not user_id:
                        continue
                    
                    create_result = self.service_manager.reservation_service.create_reservation(
                        ws_id, user_id, now, end_time
                    )
                    
                    if create_result:
                        success_count += 1
                        
                except Exception as e:
                    logger.error(f"模拟预约工位 {ws.get('id', '?')} 失败: {str(e)}")
                    continue
            
            self.refresh_all_data()
            QMessageBox.information(self, "完成", f"已模拟高峰时段，占用了 {success_count} 个工位")
            
        except DatabaseException as e:
            logger.error(f"模拟高峰时段失败: {e.message}", exc_info=True)
            QMessageBox.warning(self, "提示", f"模拟高峰时段失败: {e.message}")
        except Exception as e:
            logger.error(f"模拟高峰时段失败: {str(e)}", exc_info=True)
            QMessageBox.warning(self, "提示", f"模拟高峰时段失败: {ErrorMessages.GENERAL_ERROR.format(error=str(e))}")
            
    def show_about(self):
        try:
            QMessageBox.about(
                self, "关于智享工位",
                """
                <h3>智享工位 v2.0</h3>
                <p>智能工位管理系统 (重构版)</p>
                <p>功能特性:</p>
                <ul>
                <li>实时工位状态可视化</li>
                <li>环境参数模拟与展示</li>
                <li>工位预约与释放管理</li>
                <li>AI高峰时段预测</li>
                <li>智能工位推荐</li>
                <li>数据统计报表</li>
                </ul>
                <p>架构改进:</p>
                <ul>
                <li>模块化设计，业务逻辑与UI分离</li>
                <li>完整的异常捕获与处理</li>
                <li>集中配置管理</li>
                </ul>
                <p>使用 Python + PyQt5 开发</p>
                """
            )
        except Exception as e:
            logger.error(f"显示关于对话框失败: {str(e)}")
        
    def closeEvent(self, event):
        try:
            if self.sensor_thread:
                logger.info("正在停止传感器更新线程...")
                self.sensor_thread.stop()
                logger.info("传感器更新线程已停止")
        except Exception as e:
            logger.error(f"停止传感器线程失败: {str(e)}")
            
        event.accept()


def main():
    try:
        app = QApplication(sys.argv)
        app.setStyle('Fusion')
        
        app.setStyleSheet(UIConfig.STYLESHEET)
        
        window = MainWindow()
        sys.exit(app.exec_())
    except Exception as e:
        logger.critical(f"应用程序启动失败: {str(e)}", exc_info=True)
        QMessageBox.critical(None, "系统错误", f"应用程序启动失败:\n{str(e)}")
        sys.exit(1)


if __name__ == '__main__':
    main()

from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple, Any
from abc import ABC, abstractmethod

from config import ErrorMessages, SensorConfig
from exception_handler import LoggerProvider, GracefulDegradationManager


logger = LoggerProvider().get_logger(__name__)


class ServiceResult:
    def __init__(self, success: bool, data: Any = None, message: str = "", error_code: str = ""):
        self.success = success
        self.data = data
        self.message = message
        self.error_code = error_code
    
    @classmethod
    def success(cls, data: Any = None, message: str = "") -> 'ServiceResult':
        return cls(success=True, data=data, message=message)
    
    @classmethod
    def failure(cls, message: str, error_code: str = "") -> 'ServiceResult':
        return cls(success=False, message=message, error_code=error_code)
    
    def __bool__(self) -> bool:
        return self.success


class IWorkstationService(ABC):
    @abstractmethod
    def get_all_workstations(self) -> ServiceResult:
        pass
    
    @abstractmethod
    def get_workstation_by_id(self, ws_id: int) -> ServiceResult:
        pass
    
    @abstractmethod
    def get_workstation_by_name(self, name: str) -> ServiceResult:
        pass
    
    @abstractmethod
    def get_workstations_by_floor(self, floor: int) -> ServiceResult:
        pass
    
    @abstractmethod
    def update_workstation_availability(self, ws_id: int, is_available: bool) -> ServiceResult:
        pass
    
    @abstractmethod
    def is_workstation_available(self, ws_id: int, check_time: datetime = None) -> ServiceResult:
        pass
    
    @abstractmethod
    def get_workstation_counts(self) -> ServiceResult:
        pass


class IReservationService(ABC):
    @abstractmethod
    def create_reservation(self, workstation_id: int, user_id: int,
                           start_time: datetime, end_time: datetime) -> ServiceResult:
        pass
    
    @abstractmethod
    def cancel_reservation(self, reservation_id: int) -> ServiceResult:
        pass
    
    @abstractmethod
    def get_active_reservations(self) -> ServiceResult:
        pass
    
    @abstractmethod
    def get_reservation_by_workstation(self, ws_id: int) -> ServiceResult:
        pass
    
    @abstractmethod
    def get_reservation_by_id(self, res_id: int) -> ServiceResult:
        pass
    
    @abstractmethod
    def validate_reservation_time(self, start_time: datetime, end_time: datetime) -> Tuple[bool, str]:
        pass


class IUserService(ABC):
    @abstractmethod
    def get_all_users(self) -> ServiceResult:
        pass
    
    @abstractmethod
    def get_user_by_id(self, user_id: int) -> ServiceResult:
        pass
    
    @abstractmethod
    def get_user_by_username(self, username: str) -> ServiceResult:
        pass


class IEnvironmentService(ABC):
    @abstractmethod
    def get_latest_environment_data(self, workstation_id: int) -> ServiceResult:
        pass
    
    @abstractmethod
    def get_environment_history(self, workstation_id: int, hours: int = 24) -> ServiceResult:
        pass
    
    @abstractmethod
    def add_environment_data(self, workstation_id: int, temperature: float,
                             humidity: float, noise_level: float = 0, brightness: float = 0) -> ServiceResult:
        pass
    
    @abstractmethod
    def calculate_comfort_score(self, env_data: Dict) -> ServiceResult:
        pass


class IStatisticsService(ABC):
    @abstractmethod
    def get_usage_statistics(self, days: int = 30) -> ServiceResult:
        pass
    
    @abstractmethod
    def add_usage_record(self, workstation_id: int, user_id: int,
                         record_date: datetime.date, hour: int, duration_minutes: int) -> ServiceResult:
        pass


class IAIRecommendationService(ABC):
    @abstractmethod
    def predict_peak_hours(self, target_date: datetime.date = None) -> ServiceResult:
        pass
    
    @abstractmethod
    def get_peak_summary(self, predictions: List[Dict]) -> ServiceResult:
        pass
    
    @abstractmethod
    def recommend_workstations(self, available_workstations: List[Dict],
                               environment_data: Dict[int, Dict],
                               user_preferences: Dict = None,
                               target_time: datetime = None) -> ServiceResult:
        pass
    
    @abstractmethod
    def get_recommendation_summary(self, recommendations: List[Dict]) -> ServiceResult:
        pass


class WorkstationService(IWorkstationService):
    def __init__(self, db_manager):
        if db_manager is None:
            raise ValueError("db_manager cannot be None")
        self._db = db_manager
        self._consecutive_errors = 0
        self._max_errors = 5
    
    @property
    def db(self):
        return self._db
    
    def get_all_workstations(self) -> ServiceResult:
        try:
            workstations = self._db.get_all_workstations()
            self._consecutive_errors = 0
            return ServiceResult.success(data=workstations)
        except Exception as e:
            self._consecutive_errors += 1
            if self._consecutive_errors >= self._max_errors:
                GracefulDegradationManager.degrade_feature(
                    'workstation_service',
                    f"连续 {self._consecutive_errors} 次获取工位失败"
                )
            logger.error(f"获取所有工位失败: {str(e)}", exc_info=True)
            return ServiceResult.failure(
                message=ErrorMessages.DB_QUERY_ERROR.format(error=str(e)),
                error_code="WS_GET_ALL_ERROR"
            )
    
    def get_workstation_by_id(self, ws_id: int) -> ServiceResult:
        try:
            if ws_id <= 0:
                return ServiceResult.failure(
                    message=ErrorMessages.WORKSTATION_NOT_FOUND,
                    error_code="WS_INVALID_ID"
                )
            workstation = self._db.get_workstation_by_id(ws_id)
            if workstation is None:
                return ServiceResult.failure(
                    message=ErrorMessages.WORKSTATION_NOT_FOUND,
                    error_code="WS_NOT_FOUND"
                )
            self._consecutive_errors = 0
            return ServiceResult.success(data=workstation)
        except Exception as e:
            self._consecutive_errors += 1
            logger.error(f"获取工位 {ws_id} 失败: {str(e)}", exc_info=True)
            return ServiceResult.failure(
                message=ErrorMessages.DB_QUERY_ERROR.format(error=str(e)),
                error_code="WS_GET_ERROR"
            )
    
    def get_workstation_by_name(self, name: str) -> ServiceResult:
        try:
            if not name or not name.strip():
                return ServiceResult.failure(
                    message="工位名称不能为空",
                    error_code="WS_INVALID_NAME"
                )
            workstation = self._db.get_workstation_by_name(name.strip())
            if workstation is None:
                return ServiceResult.failure(
                    message=ErrorMessages.WORKSTATION_NOT_FOUND,
                    error_code="WS_NOT_FOUND"
                )
            return ServiceResult.success(data=workstation)
        except Exception as e:
            logger.error(f"获取工位 {name} 失败: {str(e)}", exc_info=True)
            return ServiceResult.failure(
                message=ErrorMessages.DB_QUERY_ERROR.format(error=str(e)),
                error_code="WS_GET_ERROR"
            )
    
    def get_workstations_by_floor(self, floor: int) -> ServiceResult:
        try:
            result = self.get_all_workstations()
            if not result:
                return result
            filtered = [ws for ws in result.data if ws.get('floor') == floor]
            return ServiceResult.success(data=filtered)
        except Exception as e:
            logger.error(f"获取楼层 {floor} 工位失败: {str(e)}", exc_info=True)
            return ServiceResult.failure(
                message=ErrorMessages.DB_QUERY_ERROR.format(error=str(e)),
                error_code="WS_GET_FLOOR_ERROR"
            )
    
    def update_workstation_availability(self, ws_id: int, is_available: bool) -> ServiceResult:
        try:
            ws_result = self.get_workstation_by_id(ws_id)
            if not ws_result:
                return ws_result
            
            self._db.update_workstation_status(ws_id, is_available)
            logger.info(f"工位 {ws_id} 可用性已更新为: {is_available}")
            return ServiceResult.success(message=f"工位状态已更新")
        except Exception as e:
            logger.error(f"更新工位 {ws_id} 状态失败: {str(e)}", exc_info=True)
            return ServiceResult.failure(
                message=ErrorMessages.DB_UPDATE_ERROR.format(error=str(e)),
                error_code="WS_UPDATE_ERROR"
            )
    
    def is_workstation_available(self, ws_id: int, check_time: datetime = None) -> ServiceResult:
        try:
            ws_result = self.get_workstation_by_id(ws_id)
            if not ws_result:
                return ws_result
            
            if check_time is None:
                check_time = datetime.now()
            
            reservation = self._db.get_reservation_by_workstation(ws_id)
            is_available = reservation is None
            
            return ServiceResult.success(data=is_available)
        except Exception as e:
            logger.error(f"检查工位 {ws_id} 可用性失败: {str(e)}", exc_info=True)
            return ServiceResult.failure(
                message=ErrorMessages.DB_QUERY_ERROR.format(error=str(e)),
                error_code="WS_CHECK_AVAIL_ERROR"
            )
    
    def get_workstation_counts(self) -> ServiceResult:
        try:
            result = self.get_all_workstations()
            if not result:
                return result
            
            workstations = result.data
            total = len(workstations)
            available = 0
            
            for ws in workstations:
                reservation = self._db.get_reservation_by_workstation(ws['id'])
                if reservation is None:
                    available += 1
            
            return ServiceResult.success(data={
                'total': total,
                'available': available,
                'occupied': total - available
            })
        except Exception as e:
            logger.error(f"获取工位统计失败: {str(e)}", exc_info=True)
            return ServiceResult.failure(
                message=ErrorMessages.DB_QUERY_ERROR.format(error=str(e)),
                error_code="WS_COUNT_ERROR"
            )


class ReservationService(IReservationService):
    def __init__(self, db_manager, workstation_service: IWorkstationService):
        if db_manager is None:
            raise ValueError("db_manager cannot be None")
        if workstation_service is None:
            raise ValueError("workstation_service cannot be None")
        self._db = db_manager
        self._ws_service = workstation_service
    
    @property
    def db(self):
        return self._db
    
    @property
    def ws_service(self) -> IWorkstationService:
        return self._ws_service
    
    def validate_reservation_time(self, start_time: datetime, end_time: datetime) -> Tuple[bool, str]:
        try:
            if not isinstance(start_time, datetime) or not isinstance(end_time, datetime):
                return False, "时间格式无效"
            
            if end_time <= start_time:
                return False, ErrorMessages.INVALID_TIME_RANGE
            
            min_duration = timedelta(minutes=15)
            max_duration = timedelta(hours=12)
            duration = end_time - start_time
            
            if duration < min_duration:
                return False, f"预约时长至少需要 {min_duration.total_seconds() / 60} 分钟"
            
            if duration > max_duration:
                return False, f"单次预约最长为 {max_duration.total_seconds() / 3600} 小时"
            
            return True, ""
        except Exception as e:
            logger.error(f"验证预约时间失败: {str(e)}", exc_info=True)
            return False, ErrorMessages.INVALID_DATE
    
    def create_reservation(self, workstation_id: int, user_id: int,
                           start_time: datetime, end_time: datetime) -> ServiceResult:
        try:
            valid, message = self.validate_reservation_time(start_time, end_time)
            if not valid:
                return ServiceResult.failure(
                    message=message,
                    error_code="RES_INVALID_TIME"
                )
            
            ws_result = self._ws_service.get_workstation_by_id(workstation_id)
            if not ws_result:
                return ws_result
            
            avail_result = self._ws_service.is_workstation_available(workstation_id, start_time)
            if not avail_result:
                return avail_result
            
            if not avail_result.data:
                return ServiceResult.failure(
                    message=ErrorMessages.RESERVATION_CONFLICT,
                    error_code="RES_CONFLICT"
                )
            
            if user_id <= 0:
                return ServiceResult.failure(
                    message=ErrorMessages.USER_NOT_FOUND,
                    error_code="RES_INVALID_USER"
                )
            
            reservation_id = self._db.create_reservation(
                workstation_id, user_id, start_time, end_time
            )
            
            self._ws_service.update_workstation_availability(workstation_id, False)
            
            logger.info(f"创建预约成功: 工位={workstation_id}, 用户={user_id}, 预约ID={reservation_id}")
            
            return ServiceResult.success(
                data={'reservation_id': reservation_id},
                message="预约创建成功"
            )
            
        except Exception as e:
            logger.error(f"创建预约失败: {str(e)}", exc_info=True)
            return ServiceResult.failure(
                message=ErrorMessages.DB_INSERT_ERROR.format(error=str(e)),
                error_code="RES_CREATE_ERROR"
            )
    
    def cancel_reservation(self, reservation_id: int) -> ServiceResult:
        try:
            if reservation_id <= 0:
                return ServiceResult.failure(
                    message=ErrorMessages.RESERVATION_NOT_FOUND,
                    error_code="RES_INVALID_ID"
                )
            
            res_result = self.get_reservation_by_id(reservation_id)
            if not res_result:
                return res_result
            
            reservation = res_result.data
            workstation_id = reservation.get('workstation_id')
            
            self._db.cancel_reservation(reservation_id)
            
            if workstation_id:
                self._ws_service.update_workstation_availability(workstation_id, True)
            
            logger.info(f"取消预约成功: 预约ID={reservation_id}")
            
            return ServiceResult.success(message="预约已取消")
            
        except Exception as e:
            logger.error(f"取消预约 {reservation_id} 失败: {str(e)}", exc_info=True)
            return ServiceResult.failure(
                message=ErrorMessages.DB_UPDATE_ERROR.format(error=str(e)),
                error_code="RES_CANCEL_ERROR"
            )
    
    def get_active_reservations(self) -> ServiceResult:
        try:
            reservations = self._db.get_active_reservations()
            return ServiceResult.success(data=reservations)
        except Exception as e:
            logger.error(f"获取活跃预约失败: {str(e)}", exc_info=True)
            return ServiceResult.failure(
                message=ErrorMessages.DB_QUERY_ERROR.format(error=str(e)),
                error_code="RES_GET_ACTIVE_ERROR"
            )
    
    def get_reservation_by_workstation(self, ws_id: int) -> ServiceResult:
        try:
            ws_result = self._ws_service.get_workstation_by_id(ws_id)
            if not ws_result:
                return ws_result
            
            reservation = self._db.get_reservation_by_workstation(ws_id)
            return ServiceResult.success(data=reservation)
        except Exception as e:
            logger.error(f"获取工位 {ws_id} 的预约失败: {str(e)}", exc_info=True)
            return ServiceResult.failure(
                message=ErrorMessages.DB_QUERY_ERROR.format(error=str(e)),
                error_code="RES_GET_BY_WS_ERROR"
            )
    
    def get_reservation_by_id(self, res_id: int) -> ServiceResult:
        try:
            if res_id <= 0:
                return ServiceResult.failure(
                    message=ErrorMessages.RESERVATION_NOT_FOUND,
                    error_code="RES_INVALID_ID"
                )
            
            reservations_result = self.get_active_reservations()
            if not reservations_result:
                return reservations_result
            
            for res in reservations_result.data:
                if res.get('id') == res_id:
                    return ServiceResult.success(data=res)
            
            return ServiceResult.failure(
                message=ErrorMessages.RESERVATION_NOT_FOUND,
                error_code="RES_NOT_FOUND"
            )
        except Exception as e:
            logger.error(f"获取预约 {res_id} 失败: {str(e)}", exc_info=True)
            return ServiceResult.failure(
                message=ErrorMessages.DB_QUERY_ERROR.format(error=str(e)),
                error_code="RES_GET_ERROR"
            )


class UserService(IUserService):
    def __init__(self, db_manager):
        if db_manager is None:
            raise ValueError("db_manager cannot be None")
        self._db = db_manager
    
    @property
    def db(self):
        return self._db
    
    def get_all_users(self) -> ServiceResult:
        try:
            users = self._db.get_all_users()
            return ServiceResult.success(data=users)
        except Exception as e:
            logger.error(f"获取所有用户失败: {str(e)}", exc_info=True)
            return ServiceResult.failure(
                message=ErrorMessages.DB_QUERY_ERROR.format(error=str(e)),
                error_code="USER_GET_ALL_ERROR"
            )
    
    def get_user_by_id(self, user_id: int) -> ServiceResult:
        try:
            if user_id <= 0:
                return ServiceResult.failure(
                    message=ErrorMessages.USER_NOT_FOUND,
                    error_code="USER_INVALID_ID"
                )
            user = self._db.get_user_by_id(user_id)
            if user is None:
                return ServiceResult.failure(
                    message=ErrorMessages.USER_NOT_FOUND,
                    error_code="USER_NOT_FOUND"
                )
            return ServiceResult.success(data=user)
        except Exception as e:
            logger.error(f"获取用户 {user_id} 失败: {str(e)}", exc_info=True)
            return ServiceResult.failure(
                message=ErrorMessages.DB_QUERY_ERROR.format(error=str(e)),
                error_code="USER_GET_ERROR"
            )
    
    def get_user_by_username(self, username: str) -> ServiceResult:
        try:
            if not username or not username.strip():
                return ServiceResult.failure(
                    message="用户名不能为空",
                    error_code="USER_INVALID_USERNAME"
                )
            user = self._db.get_user_by_username(username.strip())
            if user is None:
                return ServiceResult.failure(
                    message=ErrorMessages.USER_NOT_FOUND,
                    error_code="USER_NOT_FOUND"
                )
            return ServiceResult.success(data=user)
        except Exception as e:
            logger.error(f"获取用户 {username} 失败: {str(e)}", exc_info=True)
            return ServiceResult.failure(
                message=ErrorMessages.DB_QUERY_ERROR.format(error=str(e)),
                error_code="USER_GET_ERROR"
            )


class StatisticsService(IStatisticsService):
    def __init__(self, db_manager):
        if db_manager is None:
            raise ValueError("db_manager cannot be None")
        self._db = db_manager
    
    @property
    def db(self):
        return self._db
    
    def get_usage_statistics(self, days: int = 30) -> ServiceResult:
        try:
            if days <= 0:
                days = 30
            
            stats = self._db.get_usage_statistics(days)
            return ServiceResult.success(data=stats)
        except Exception as e:
            logger.error(f"获取使用统计失败: {str(e)}", exc_info=True)
            return ServiceResult.failure(
                message=ErrorMessages.DB_QUERY_ERROR.format(error=str(e)),
                error_code="STATS_GET_ERROR"
            )
    
    def add_usage_record(self, workstation_id: int, user_id: int,
                         record_date: datetime.date, hour: int, duration_minutes: int) -> ServiceResult:
        try:
            if workstation_id <= 0 or user_id <= 0:
                return ServiceResult.failure(
                    message="无效的工位ID或用户ID",
                    error_code="HISTORY_INVALID_ID"
                )
            
            if not (0 <= hour <= 23):
                return ServiceResult.failure(
                    message="小时必须在0-23之间",
                    error_code="HISTORY_INVALID_HOUR"
                )
            
            if duration_minutes < 0:
                duration_minutes = 0
            
            self._db.add_usage_history(
                workstation_id, user_id, record_date, hour, duration_minutes
            )
            
            return ServiceResult.success(message="使用记录已添加")
        except Exception as e:
            logger.error(f"添加使用记录失败: {str(e)}", exc_info=True)
            return ServiceResult.failure(
                message=ErrorMessages.DB_INSERT_ERROR.format(error=str(e)),
                error_code="HISTORY_ADD_ERROR"
            )


class ServiceManager:
    def __init__(self, db_manager):
        if db_manager is None:
            raise ValueError("db_manager cannot be None")
        self._db = db_manager
        
        self._workstation_service = WorkstationService(db_manager)
        self._reservation_service = ReservationService(db_manager, self._workstation_service)
        self._user_service = UserService(db_manager)
        self._statistics_service = StatisticsService(db_manager)
    
    @property
    def db(self):
        return self._db
    
    @property
    def workstation_service(self) -> IWorkstationService:
        return self._workstation_service
    
    @property
    def reservation_service(self) -> IReservationService:
        return self._reservation_service
    
    @property
    def user_service(self) -> IUserService:
        return self._user_service
    
    @property
    def statistics_service(self) -> IStatisticsService:
        return self._statistics_service
    
    def refresh_all(self) -> ServiceResult:
        try:
            GracefulDegradationManager.restore_feature('workstation_service')
            GracefulDegradationManager.restore_feature('ai_recommendation')
            GracefulDegradationManager.restore_feature('sensor_reading')
            return ServiceResult.success(message="服务状态已刷新")
        except Exception as e:
            logger.error(f"刷新服务失败: {str(e)}", exc_info=True)
            return ServiceResult.failure(str(e))

import sqlite3
import os
from datetime import datetime, timedelta
from typing import List, Dict, Optional, Tuple
from contextlib import contextmanager

from config import DatabaseConfig, SampleDataConfig, ErrorMessages, clamp_value, ExceptionPolicyConfig
from exception_handler import (
    with_retry, with_fallback, CircuitBreakerRegistry, FallbackRegistry,
    DatabaseFallbackProvider, GracefulDegradationManager, LoggerProvider,
    RetryFailedError, CircuitBreakerOpenError
)


logger = LoggerProvider().get_logger(__name__)


class DatabaseException(Exception):
    def __init__(self, message: str, error_code: str = "DB_ERROR"):
        super().__init__(message)
        self.message = message
        self.error_code = error_code
    
    @classmethod
    def from_error(cls, error: Exception, operation: str = "", error_code: str = "DB_ERROR") -> 'DatabaseException':
        message = ErrorMessages.GENERAL_ERROR.format(error=str(error))
        if operation:
            message = f"{operation} failed: {str(error)}"
        return cls(message, error_code=error_code)


class DatabaseManager:
    _circuit_breaker_name = "database_main"
    _retry_config = {
        'max_attempts': ExceptionPolicyConfig.DB_RETRY_MAX_ATTEMPTS,
        'delay_ms': ExceptionPolicyConfig.DB_RETRY_DELAY_MS,
        'backoff_multiplier': ExceptionPolicyConfig.DB_RETRY_BACKOFF_MULTIPLIER
    }
    
    def __init__(self, db_path: str = None):
        if db_path is None:
            db_path = DatabaseConfig.get_db_path()
        self.db_path = db_path
        self._circuit_breaker = CircuitBreakerRegistry.get(self._circuit_breaker_name)
        self._fallback_provider: DatabaseFallbackProvider = FallbackRegistry.get_or_create(
            'database', DatabaseFallbackProvider
        )
        self._init_database()
    
    @contextmanager
    def get_connection(self):
        conn = None
        try:
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            yield conn
        except sqlite3.Error as e:
            logger.error(f"数据库连接失败: {str(e)}", exc_info=True)
            raise DatabaseException(
                ErrorMessages.DB_CONNECTION_ERROR.format(error=str(e)),
                error_code="DB_CONNECTION_ERROR"
            )
        finally:
            if conn:
                conn.close()
    
    @contextmanager
    def get_cursor(self, commit: bool = False):
        conn = None
        try:
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            yield cursor
            if commit:
                conn.commit()
        except sqlite3.IntegrityError as e:
            if conn:
                conn.rollback()
            logger.error(f"数据完整性错误: {str(e)}", exc_info=True)
            raise DatabaseException(
                f"数据冲突: {str(e)}",
                error_code="DB_INTEGRITY_ERROR"
            )
        except sqlite3.OperationalError as e:
            if conn:
                conn.rollback()
            logger.error(f"数据库操作错误: {str(e)}", exc_info=True)
            raise DatabaseException(
                f"数据库操作失败: {str(e)}",
                error_code="DB_OPERATIONAL_ERROR"
            )
        except sqlite3.Error as e:
            if conn:
                conn.rollback()
            logger.error(f"数据库错误: {str(e)}", exc_info=True)
            raise DatabaseException(
                ErrorMessages.DB_QUERY_ERROR.format(error=str(e)),
                error_code="DB_ERROR"
            )
        finally:
            if conn:
                conn.close()
    
    def _init_database(self):
        try:
            with self.get_cursor(commit=True) as cursor:
                for table_name, create_sql in DatabaseConfig.TABLES.items():
                    try:
                        cursor.execute(create_sql)
                        logger.info(f"检查表 {table_name} 已就绪")
                    except sqlite3.Error as e:
                        logger.error(f"创建表 {table_name} 失败: {str(e)}", exc_info=True)
                
                cursor.execute('SELECT COUNT(*) FROM workstations')
                ws_count = cursor.fetchone()[0]
                if ws_count == 0:
                    self._init_sample_workstations(cursor)
                    logger.info("已初始化工位样本数据")
                
                cursor.execute('SELECT COUNT(*) FROM users')
                user_count = cursor.fetchone()[0]
                if user_count == 0:
                    self._init_sample_users(cursor)
                    logger.info("已初始化用户样本数据")
                
                self._prime_cache()
            
        except DatabaseException as e:
            logger.error(f"数据库初始化失败: {e.message}", exc_info=True)
            raise
        except Exception as e:
            logger.error(f"初始化过程中发生未知错误: {str(e)}", exc_info=True)
            raise DatabaseException(
                ErrorMessages.DB_CONNECTION_ERROR.format(error=str(e)),
                error_code="DB_INIT_ERROR"
            )
    
    def _prime_cache(self):
        try:
            workstations = self._get_all_workstations_unsafe()
            users = self._get_all_users_unsafe()
            self._fallback_provider.update_cache(workstations, users)
            logger.debug("Database fallback cache primed")
        except Exception as e:
            logger.warning(f"Failed to prime database cache: {str(e)}")
    
    def _init_sample_workstations(self, cursor):
        try:
            for ws in SampleDataConfig.DEFAULT_WORKSTATIONS:
                cursor.execute('''
                    INSERT INTO workstations (name, floor, zone, x_pos, y_pos)
                    VALUES (?, ?, ?, ?, ?)
                ''', (ws['name'], ws['floor'], ws['zone'], ws['x'], ws['y']))
        except sqlite3.Error as e:
            logger.error(f"初始化工位数据失败: {str(e)}", exc_info=True)
            raise DatabaseException(
                f"初始化工位数据失败: {str(e)}",
                error_code="DB_INIT_WS_ERROR"
            )
    
    def _init_sample_users(self, cursor):
        try:
            for user in SampleDataConfig.DEFAULT_USERS:
                cursor.execute('''
                    INSERT INTO users (username, name, email, department)
                    VALUES (?, ?, ?, ?)
                ''', (user['username'], user['name'], user['email'], user['department']))
        except sqlite3.Error as e:
            logger.error(f"初始化用户数据失败: {str(e)}", exc_info=True)
            raise DatabaseException(
                f"初始化用户数据失败: {str(e)}",
                error_code="DB_INIT_USER_ERROR"
            )
    
    def _get_all_workstations_unsafe(self) -> List[Dict]:
        with self.get_cursor() as cursor:
            cursor.execute('SELECT * FROM workstations ORDER BY floor, name')
            return [dict(row) for row in cursor.fetchall()]
    
    def _get_all_users_unsafe(self) -> List[Dict]:
        with self.get_cursor() as cursor:
            cursor.execute('SELECT * FROM users ORDER BY name')
            return [dict(row) for row in cursor.fetchall()]
    
    @with_retry(
        max_attempts=_retry_config['max_attempts'],
        delay_ms=_retry_config['delay_ms'],
        backoff_multiplier=_retry_config['backoff_multiplier'],
        exceptions=(DatabaseException, sqlite3.Error, RetryFailedError),
        circuit_breaker_name=_circuit_breaker_name
    )
    @with_fallback(
        fallback_provider_name='database',
        fallback_operation='get_all_workstations',
        exceptions=(DatabaseException, sqlite3.Error, CircuitBreakerOpenError)
    )
    def get_all_workstations(self) -> List[Dict]:
        try:
            result = self._get_all_workstations_unsafe()
            self._fallback_provider.update_cache(result, self._fallback_provider._cached_users or [])
            return result
        except DatabaseException:
            raise
        except Exception as e:
            logger.error(f"获取所有工位失败: {str(e)}", exc_info=True)
            raise DatabaseException(
                ErrorMessages.DB_QUERY_ERROR.format(error=str(e)),
                error_code="WS_GET_ALL_ERROR"
            )
    
    @with_retry(
        max_attempts=2,
        delay_ms=200,
        backoff_multiplier=1.5,
        exceptions=(DatabaseException, sqlite3.Error),
        circuit_breaker_name=_circuit_breaker_name
    )
    @with_fallback(
        fallback_provider_name='database',
        fallback_operation='get_workstation_by_id',
        exceptions=(DatabaseException, sqlite3.Error, CircuitBreakerOpenError)
    )
    def get_workstation_by_id(self, ws_id: int) -> Optional[Dict]:
        try:
            if ws_id <= 0:
                return None
            
            with self.get_cursor() as cursor:
                cursor.execute('SELECT * FROM workstations WHERE id = ?', (ws_id,))
                row = cursor.fetchone()
                return dict(row) if row else None
        except DatabaseException:
            raise
        except Exception as e:
            logger.error(f"获取工位 {ws_id} 失败: {str(e)}", exc_info=True)
            raise DatabaseException(
                ErrorMessages.DB_QUERY_ERROR.format(error=str(e)),
                error_code="WS_GET_ERROR"
            )
    
    @with_retry(
        max_attempts=2,
        delay_ms=200,
        backoff_multiplier=1.5,
        exceptions=(DatabaseException, sqlite3.Error),
        circuit_breaker_name=_circuit_breaker_name
    )
    def get_workstation_by_name(self, name: str) -> Optional[Dict]:
        try:
            if not name or not name.strip():
                return None
            
            with self.get_cursor() as cursor:
                cursor.execute('SELECT * FROM workstations WHERE name = ?', (name.strip(),))
                row = cursor.fetchone()
                return dict(row) if row else None
        except DatabaseException:
            raise
        except Exception as e:
            logger.error(f"获取工位 {name} 失败: {str(e)}", exc_info=True)
            raise DatabaseException(
                ErrorMessages.DB_QUERY_ERROR.format(error=str(e)),
                error_code="WS_GET_ERROR"
            )
    
    @with_retry(
        max_attempts=3,
        delay_ms=300,
        backoff_multiplier=2.0,
        exceptions=(DatabaseException, sqlite3.Error),
        circuit_breaker_name=_circuit_breaker_name
    )
    def update_workstation_status(self, ws_id: int, is_available: bool):
        try:
            if ws_id <= 0:
                raise ValueError("无效的工位ID")
            
            with self.get_cursor(commit=True) as cursor:
                cursor.execute(
                    'UPDATE workstations SET is_available = ? WHERE id = ?',
                    (1 if is_available else 0, ws_id)
                )
                
                if cursor.rowcount == 0:
                    logger.warning(f"未找到工位 {ws_id}，更新状态失败")
                    raise DatabaseException(
                        ErrorMessages.WORKSTATION_NOT_FOUND,
                        error_code="WS_NOT_FOUND"
                    )
                
                logger.info(f"工位 {ws_id} 状态已更新为: {'可用' if is_available else '占用'}")
        except DatabaseException:
            raise
        except ValueError as e:
            raise DatabaseException(str(e), error_code="WS_INVALID_ID")
        except Exception as e:
            logger.error(f"更新工位 {ws_id} 状态失败: {str(e)}", exc_info=True)
            raise DatabaseException(
                ErrorMessages.DB_UPDATE_ERROR.format(error=str(e)),
                error_code="WS_UPDATE_ERROR"
            )
    
    @with_retry(
        max_attempts=_retry_config['max_attempts'],
        delay_ms=_retry_config['delay_ms'],
        backoff_multiplier=_retry_config['backoff_multiplier'],
        exceptions=(DatabaseException, sqlite3.Error),
        circuit_breaker_name=_circuit_breaker_name
    )
    @with_fallback(
        fallback_provider_name='database',
        fallback_operation='get_all_users',
        exceptions=(DatabaseException, sqlite3.Error, CircuitBreakerOpenError)
    )
    def get_all_users(self) -> List[Dict]:
        try:
            result = self._get_all_users_unsafe()
            self._fallback_provider.update_cache(
                self._fallback_provider._cached_workstations or [],
                result
            )
            return result
        except DatabaseException:
            raise
        except Exception as e:
            logger.error(f"获取所有用户失败: {str(e)}", exc_info=True)
            raise DatabaseException(
                ErrorMessages.DB_QUERY_ERROR.format(error=str(e)),
                error_code="USER_GET_ALL_ERROR"
            )
    
    @with_retry(
        max_attempts=2,
        delay_ms=200,
        backoff_multiplier=1.5,
        exceptions=(DatabaseException, sqlite3.Error),
        circuit_breaker_name=_circuit_breaker_name
    )
    def get_user_by_id(self, user_id: int) -> Optional[Dict]:
        try:
            if user_id <= 0:
                return None
            
            with self.get_cursor() as cursor:
                cursor.execute('SELECT * FROM users WHERE id = ?', (user_id,))
                row = cursor.fetchone()
                return dict(row) if row else None
        except DatabaseException:
            raise
        except Exception as e:
            logger.error(f"获取用户 {user_id} 失败: {str(e)}", exc_info=True)
            raise DatabaseException(
                ErrorMessages.DB_QUERY_ERROR.format(error=str(e)),
                error_code="USER_GET_ERROR"
            )
    
    @with_retry(
        max_attempts=2,
        delay_ms=200,
        backoff_multiplier=1.5,
        exceptions=(DatabaseException, sqlite3.Error),
        circuit_breaker_name=_circuit_breaker_name
    )
    def get_user_by_username(self, username: str) -> Optional[Dict]:
        try:
            if not username or not username.strip():
                return None
            
            with self.get_cursor() as cursor:
                cursor.execute('SELECT * FROM users WHERE username = ?', (username.strip(),))
                row = cursor.fetchone()
                return dict(row) if row else None
        except DatabaseException:
            raise
        except Exception as e:
            logger.error(f"获取用户 {username} 失败: {str(e)}", exc_info=True)
            raise DatabaseException(
                ErrorMessages.DB_QUERY_ERROR.format(error=str(e)),
                error_code="USER_GET_ERROR"
            )
    
    @with_retry(
        max_attempts=3,
        delay_ms=300,
        backoff_multiplier=2.0,
        exceptions=(DatabaseException, sqlite3.IntegrityError),
        circuit_breaker_name=_circuit_breaker_name
    )
    def create_reservation(self, workstation_id: int, user_id: int,
                            start_time: datetime, end_time: datetime) -> int:
        try:
            if workstation_id <= 0:
                raise ValueError("无效的工位ID")
            if user_id <= 0:
                raise ValueError("无效的用户ID")
            
            with self.get_cursor(commit=True) as cursor:
                cursor.execute('''
                    INSERT INTO reservations (workstation_id, user_id, start_time, end_time, status)
                    VALUES (?, ?, ?, ?, 'active')
                ''', (workstation_id, user_id, start_time.isoformat(), end_time.isoformat()))
                
                reservation_id = cursor.lastrowid
                
                cursor.execute(
                    'UPDATE workstations SET is_available = 0 WHERE id = ?',
                    (workstation_id,)
                )
                
                logger.info(f"创建预约成功: 工位={workstation_id}, 用户={user_id}, 预约ID={reservation_id}")
                return reservation_id
                
        except DatabaseException:
            raise
        except ValueError as e:
            raise DatabaseException(str(e), error_code="RES_INVALID_PARAM")
        except Exception as e:
            logger.error(f"创建预约失败: {str(e)}", exc_info=True)
            raise DatabaseException(
                ErrorMessages.DB_INSERT_ERROR.format(error=str(e)),
                error_code="RES_CREATE_ERROR"
            )
    
    @with_retry(
        max_attempts=3,
        delay_ms=300,
        backoff_multiplier=2.0,
        exceptions=(DatabaseException, sqlite3.Error),
        circuit_breaker_name=_circuit_breaker_name
    )
    def cancel_reservation(self, reservation_id: int):
        try:
            if reservation_id <= 0:
                raise ValueError("无效的预约ID")
            
            with self.get_cursor(commit=True) as cursor:
                cursor.execute(
                    'SELECT workstation_id FROM reservations WHERE id = ?',
                    (reservation_id,)
                )
                row = cursor.fetchone()
                
                if row:
                    ws_id = row[0]
                    cursor.execute(
                        'UPDATE reservations SET status = "cancelled" WHERE id = ?',
                        (reservation_id,)
                    )
                    cursor.execute(
                        'UPDATE workstations SET is_available = 1 WHERE id = ?',
                        (ws_id,)
                    )
                    logger.info(f"取消预约成功: 预约ID={reservation_id}, 工位={ws_id}")
                else:
                    logger.warning(f"未找到预约 {reservation_id}")
                    
        except DatabaseException:
            raise
        except ValueError as e:
            raise DatabaseException(str(e), error_code="RES_INVALID_ID")
        except Exception as e:
            logger.error(f"取消预约 {reservation_id} 失败: {str(e)}", exc_info=True)
            raise DatabaseException(
                ErrorMessages.DB_UPDATE_ERROR.format(error=str(e)),
                error_code="RES_CANCEL_ERROR"
            )
    
    @with_retry(
        max_attempts=2,
        delay_ms=200,
        backoff_multiplier=1.5,
        exceptions=(DatabaseException, sqlite3.Error),
        circuit_breaker_name=_circuit_breaker_name
    )
    def get_active_reservations(self) -> List[Dict]:
        try:
            with self.get_cursor() as cursor:
                now = datetime.now().isoformat()
                cursor.execute('''
                    SELECT r.*, w.name as workstation_name, u.name as user_name
                    FROM reservations r
                    JOIN workstations w ON r.workstation_id = w.id
                    JOIN users u ON r.user_id = u.id
                    WHERE r.status = 'active' AND r.end_time > ?
                    ORDER BY r.start_time
                ''', (now,))
                return [dict(row) for row in cursor.fetchall()]
        except DatabaseException:
            raise
        except Exception as e:
            logger.error(f"获取活跃预约失败: {str(e)}", exc_info=True)
            raise DatabaseException(
                ErrorMessages.DB_QUERY_ERROR.format(error=str(e)),
                error_code="RES_GET_ACTIVE_ERROR"
            )
    
    @with_retry(
        max_attempts=2,
        delay_ms=200,
        backoff_multiplier=1.5,
        exceptions=(DatabaseException, sqlite3.Error),
        circuit_breaker_name=_circuit_breaker_name
    )
    def get_reservation_by_workstation(self, ws_id: int) -> Optional[Dict]:
        try:
            if ws_id <= 0:
                return None
            
            with self.get_cursor() as cursor:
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
                return dict(row) if row else None
        except DatabaseException:
            raise
        except Exception as e:
            logger.error(f"获取工位 {ws_id} 的预约失败: {str(e)}", exc_info=True)
            raise DatabaseException(
                ErrorMessages.DB_QUERY_ERROR.format(error=str(e)),
                error_code="RES_GET_BY_WS_ERROR"
            )
    
    @with_retry(
        max_attempts=2,
        delay_ms=200,
        backoff_multiplier=1.5,
        exceptions=(DatabaseException, sqlite3.Error),
        circuit_breaker_name=_circuit_breaker_name
    )
    def add_environment_data(self, workstation_id: int, temperature: float,
                              humidity: float, noise_level: float = 0, brightness: float = 0):
        try:
            if workstation_id <= 0:
                raise ValueError("无效的工位ID")
            
            with self.get_cursor(commit=True) as cursor:
                cursor.execute('''
                    INSERT INTO environment_data (workstation_id, temperature, humidity, noise_level, brightness)
                    VALUES (?, ?, ?, ?, ?)
                ''', (workstation_id, temperature, humidity, noise_level, brightness))
                
        except DatabaseException:
            raise
        except ValueError as e:
            raise DatabaseException(str(e), error_code="ENV_INVALID_PARAM")
        except Exception as e:
            logger.error(f"添加环境数据失败: 工位={workstation_id}, 错误={str(e)}", exc_info=True)
            raise DatabaseException(
                ErrorMessages.DB_INSERT_ERROR.format(error=str(e)),
                error_code="ENV_ADD_ERROR"
            )
    
    @with_retry(
        max_attempts=2,
        delay_ms=200,
        backoff_multiplier=1.5,
        exceptions=(DatabaseException, sqlite3.Error),
        circuit_breaker_name=_circuit_breaker_name
    )
    def get_latest_environment_data(self, workstation_id: int) -> Optional[Dict]:
        try:
            if workstation_id <= 0:
                return None
            
            with self.get_cursor() as cursor:
                cursor.execute('''
                    SELECT * FROM environment_data
                    WHERE workstation_id = ?
                    ORDER BY timestamp DESC
                    LIMIT 1
                ''', (workstation_id,))
                row = cursor.fetchone()
                return dict(row) if row else None
        except DatabaseException:
            raise
        except Exception as e:
            logger.error(f"获取最新环境数据失败: 工位={workstation_id}, 错误={str(e)}", exc_info=True)
            raise DatabaseException(
                ErrorMessages.DB_QUERY_ERROR.format(error=str(e)),
                error_code="ENV_GET_ERROR"
            )
    
    @with_retry(
        max_attempts=2,
        delay_ms=200,
        backoff_multiplier=1.5,
        exceptions=(DatabaseException, sqlite3.Error),
        circuit_breaker_name=_circuit_breaker_name
    )
    def get_environment_history(self, workstation_id: int, hours: int = 24) -> List[Dict]:
        try:
            if workstation_id <= 0:
                return []
            if hours <= 0:
                hours = 24
            
            with self.get_cursor() as cursor:
                since = (datetime.now() - timedelta(hours=hours)).isoformat()
                cursor.execute('''
                    SELECT * FROM environment_data
                    WHERE workstation_id = ? AND timestamp > ?
                    ORDER BY timestamp
                ''', (workstation_id, since))
                return [dict(row) for row in cursor.fetchall()]
        except DatabaseException:
            raise
        except Exception as e:
            logger.error(f"获取环境历史数据失败: 工位={workstation_id}, 错误={str(e)}", exc_info=True)
            raise DatabaseException(
                ErrorMessages.DB_QUERY_ERROR.format(error=str(e)),
                error_code="ENV_GET_HISTORY_ERROR"
            )
    
    @with_retry(
        max_attempts=2,
        delay_ms=200,
        backoff_multiplier=1.5,
        exceptions=(DatabaseException, sqlite3.Error),
        circuit_breaker_name=_circuit_breaker_name
    )
    def add_usage_history(self, workstation_id: int, user_id: int,
                          date: datetime.date, hour: int, duration_minutes: int):
        try:
            if workstation_id <= 0 or user_id <= 0:
                raise ValueError("无效的工位ID或用户ID")
            if not (0 <= hour <= 23):
                raise ValueError("小时必须在0-23之间")
            
            with self.get_cursor(commit=True) as cursor:
                cursor.execute('''
                    INSERT INTO usage_history (workstation_id, user_id, date, hour, duration_minutes)
                    VALUES (?, ?, ?, ?, ?)
                ''', (workstation_id, user_id, date.isoformat(), hour, duration_minutes))
                
        except DatabaseException:
            raise
        except ValueError as e:
            raise DatabaseException(str(e), error_code="HISTORY_INVALID_PARAM")
        except Exception as e:
            logger.error(f"添加使用历史失败: {str(e)}", exc_info=True)
            raise DatabaseException(
                ErrorMessages.DB_INSERT_ERROR.format(error=str(e)),
                error_code="HISTORY_ADD_ERROR"
            )
    
    @with_retry(
        max_attempts=2,
        delay_ms=200,
        backoff_multiplier=1.5,
        exceptions=(DatabaseException, sqlite3.Error),
        circuit_breaker_name=_circuit_breaker_name
    )
    def get_usage_statistics(self, days: int = 30) -> Dict:
        try:
            if days <= 0:
                days = 30
            
            with self.get_cursor() as cursor:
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
                
                return {
                    'workstation_stats': workstation_stats,
                    'hourly_stats': hourly_stats,
                    'daily_stats': daily_stats
                }
        except DatabaseException:
            raise
        except Exception as e:
            logger.error(f"获取使用统计失败: {str(e)}", exc_info=True)
            raise DatabaseException(
                ErrorMessages.DB_QUERY_ERROR.format(error=str(e)),
                error_code="STATS_GET_ERROR"
            )
    
    def is_circuit_open(self) -> bool:
        return self._circuit_breaker.get_state().value == "open"
    
    def reset_circuit(self):
        self._circuit_breaker.reset()
        logger.info("Database circuit breaker manually reset")

import random
from datetime import datetime
from typing import Dict, Optional, List

from PyQt5.QtCore import QThread, pyqtSignal

from config import (
    SensorConfig, ComfortConfig, PeakPredictionConfig,
    ErrorMessages, clamp_value, ExceptionPolicyConfig
)
from exception_handler import (
    LoggerProvider, FallbackRegistry, SensorFallbackProvider,
    with_retry, with_fallback, GracefulDegradationManager,
    RetryFailedError
)


logger = LoggerProvider().get_logger(__name__)


class SensorException(Exception):
    def __init__(self, message: str, error_code: str = "SENSOR_ERROR"):
        super().__init__(message)
        self.message = message
        self.error_code = error_code
    
    @classmethod
    def from_error(cls, error: Exception, error_code: str = "SENSOR_ERROR") -> 'SensorException':
        return cls(str(error), error_code=error_code)


class EnvironmentSimulator:
    _circuit_breaker_name = "sensor_simulator"
    
    def __init__(self, max_workstation_id: int = 18, fallback_provider: Optional[SensorFallbackProvider] = None):
        self.base_values = dict(SensorConfig.BASE_VALUES)
        self.max_workstation_id = max_workstation_id
        
        self._fallback_provider = fallback_provider or FallbackRegistry.get_or_create(
            'sensor', SensorFallbackProvider
        )
        
        self.variations = {
            'temperature': {},
            'humidity': {},
            'noise': {},
            'brightness': {}
        }
        
        self._init_variations()
    
    def _init_variations(self):
        try:
            for i in range(1, self.max_workstation_id + 1):
                self.variations['temperature'][i] = random.uniform(
                    *SensorConfig.VARIATION_RANGES['temperature']
                )
                self.variations['humidity'][i] = random.uniform(
                    *SensorConfig.VARIATION_RANGES['humidity']
                )
                self.variations['noise'][i] = random.uniform(
                    *SensorConfig.VARIATION_RANGES['noise']
                )
                self.variations['brightness'][i] = random.uniform(
                    *SensorConfig.VARIATION_RANGES['brightness']
                )
            logger.info(f"已初始化 {self.max_workstation_id} 个工位的传感器变异参数")
        except Exception as e:
            logger.error(f"初始化传感器变异参数失败: {str(e)}", exc_info=True)
            raise SensorException(
                f"传感器初始化失败: {str(e)}",
                error_code="SENSOR_INIT_ERROR"
            )
    
    def _get_time_factor(self) -> Dict[str, float]:
        try:
            now = datetime.now()
            hour = now.hour
            day_of_week = now.weekday()
            
            temp_time_factor = self._calculate_temperature_factor(hour)
            hum_time_factor = self._calculate_humidity_factor(hour)
            noise_time_factor = self._calculate_noise_factor(hour, day_of_week)
            brightness_time_factor = self._calculate_brightness_factor(hour)
            
            return {
                'temperature': temp_time_factor,
                'humidity': hum_time_factor,
                'noise': noise_time_factor,
                'brightness': brightness_time_factor
            }
        except Exception as e:
            logger.error(f"计算时间因子失败: {str(e)}", exc_info=True)
            return {
                'temperature': 1.0,
                'humidity': 1.0,
                'noise': 1.0,
                'brightness': 1.0
            }
    
    def _calculate_temperature_factor(self, hour: int) -> float:
        try:
            if 6 <= hour < 10:
                return 0.9 + 0.1 * (hour - 6) / 4
            elif 10 <= hour < 14:
                return 1.0 + 0.05 * (hour - 10) / 4
            elif 14 <= hour < 18:
                return 1.05 - 0.05 * (hour - 14) / 4
            else:
                return 0.85
        except Exception as e:
            logger.error(f"计算温度时间因子失败: {str(e)}")
            return 1.0
    
    def _calculate_humidity_factor(self, hour: int) -> float:
        try:
            if 8 <= hour < 12:
                return 0.9
            elif 12 <= hour < 16:
                return 0.85
            elif 16 <= hour < 20:
                return 0.9
            else:
                return 1.1
        except Exception as e:
            logger.error(f"计算湿度时间因子失败: {str(e)}")
            return 1.0
    
    def _calculate_noise_factor(self, hour: int, day_of_week: int) -> float:
        try:
            is_weekday = day_of_week < 5
            if is_weekday:
                if 9 <= hour < 12:
                    return 1.3
                elif 14 <= hour < 17:
                    return 1.2
                elif 12 <= hour < 14:
                    return 0.8
                elif 18 <= hour < 20:
                    return 0.5
                else:
                    return 0.3
            else:
                return 0.2
        except Exception as e:
            logger.error(f"计算噪音时间因子失败: {str(e)}")
            return 1.0
    
    def _calculate_brightness_factor(self, hour: int) -> float:
        try:
            if 6 <= hour < 12:
                return 0.7 + 0.5 * (hour - 6) / 6
            elif 12 <= hour < 18:
                return 1.2 - 0.7 * (hour - 12) / 6
            else:
                return 0.3
        except Exception as e:
            logger.error(f"计算亮度时间因子失败: {str(e)}")
            return 1.0
    
    @with_retry(
        max_attempts=ExceptionPolicyConfig.SENSOR_RETRY_MAX_ATTEMPTS,
        delay_ms=ExceptionPolicyConfig.SENSOR_RETRY_DELAY_MS,
        backoff_multiplier=1.5,
        exceptions=(SensorException, RetryFailedError)
    )
    @with_fallback(
        fallback_provider_name='sensor',
        fallback_operation='get_fallback',
        exceptions=(SensorException, ValueError)
    )
    def get_environment_data(self, workstation_id: int) -> Dict:
        try:
            if workstation_id <= 0:
                raise ValueError(f"无效的工位ID: {workstation_id}")
            
            time_factors = self._get_time_factor()
            
            random_noise = {
                'temperature': random.uniform(*SensorConfig.RANDOM_NOISE_RANGES['temperature']),
                'humidity': random.uniform(*SensorConfig.RANDOM_NOISE_RANGES['humidity']),
                'noise': random.uniform(*SensorConfig.RANDOM_NOISE_RANGES['noise']),
                'brightness': random.uniform(*SensorConfig.RANDOM_NOISE_RANGES['brightness'])
            }
            
            temperature = (
                self.base_values['temperature'] + 
                self.variations['temperature'].get(workstation_id, 0) + 
                random_noise['temperature']
            ) * time_factors['temperature']
            
            humidity = (
                self.base_values['humidity'] + 
                self.variations['humidity'].get(workstation_id, 0) + 
                random_noise['humidity']
            ) * time_factors['humidity']
            
            noise = (
                self.base_values['noise'] + 
                self.variations['noise'].get(workstation_id, 0) + 
                random_noise['noise']
            ) * time_factors['noise']
            
            brightness = (
                self.base_values['brightness'] + 
                self.variations['brightness'].get(workstation_id, 0) + 
                random_noise['brightness']
            ) * time_factors['brightness']
            
            temperature = clamp_value(
                temperature,
                *SensorConfig.VALUE_LIMITS['temperature']
            )
            humidity = clamp_value(
                humidity,
                *SensorConfig.VALUE_LIMITS['humidity']
            )
            noise = clamp_value(
                noise,
                *SensorConfig.VALUE_LIMITS['noise']
            )
            brightness = clamp_value(
                brightness,
                *SensorConfig.VALUE_LIMITS['brightness']
            )
            
            result = {
                'workstation_id': workstation_id,
                'temperature': round(temperature, 1),
                'humidity': round(humidity, 1),
                'noise_level': round(noise, 1),
                'brightness': round(brightness, 1),
                'timestamp': datetime.now()
            }
            
            self._fallback_provider.update_last_valid(workstation_id, result)
            
            return result
            
        except ValueError as e:
            logger.error(f"获取工位 {workstation_id} 环境数据失败: {str(e)}")
            raise SensorException(str(e), error_code="SENSOR_INVALID_ID")
        except Exception as e:
            logger.error(f"获取工位 {workstation_id} 环境数据发生未知错误: {str(e)}", exc_info=True)
            raise SensorException(
                ErrorMessages.SENSOR_READ_ERROR.format(error=str(e)),
                error_code="SENSOR_READ_ERROR"
            )
    
    def calculate_comfort_score(self, env_data: Dict) -> float:
        try:
            if not env_data:
                logger.warning("环境数据为空，返回默认舒适度评分")
                return 50.0
            
            temp = env_data.get('temperature', ComfortConfig.OPTIMAL_RANGES['temperature'][0])
            hum = env_data.get('humidity', ComfortConfig.OPTIMAL_RANGES['humidity'][0])
            noise = env_data.get('noise_level', 0)
            brightness = env_data.get('brightness', ComfortConfig.OPTIMAL_RANGES['brightness'][0])
            
            temp_score = self._calculate_temperature_score(temp)
            hum_score = self._calculate_humidity_score(hum)
            noise_score = self._calculate_noise_score(noise)
            bright_score = self._calculate_brightness_score(brightness)
            
            total_score = (
                temp_score * ComfortConfig.WEIGHTS['temperature'] +
                hum_score * ComfortConfig.WEIGHTS['humidity'] +
                noise_score * ComfortConfig.WEIGHTS['noise'] +
                bright_score * ComfortConfig.WEIGHTS['brightness']
            )
            
            return round(total_score * 100, 1)
            
        except Exception as e:
            logger.error(f"计算舒适度评分失败: {str(e)}", exc_info=True)
            return 50.0
    
    def _calculate_temperature_score(self, temp: float) -> float:
        try:
            optimal_min, optimal_max = ComfortConfig.OPTIMAL_RANGES['temperature']
            acceptable_min, acceptable_max = ComfortConfig.ACCEPTABLE_RANGES['temperature']
            
            if optimal_min <= temp <= optimal_max:
                return 1.0
            elif acceptable_min <= temp < optimal_min:
                return 0.9 - (optimal_min - temp) * 0.05
            elif optimal_max < temp <= acceptable_max:
                return 0.9 - (temp - optimal_max) * 0.05
            else:
                return max(0.5, 0.8 - abs(temp - (optimal_min + optimal_max) / 2) * 0.1)
        except Exception as e:
            logger.error(f"计算温度评分失败: {str(e)}")
            return 0.5
    
    def _calculate_humidity_score(self, hum: float) -> float:
        try:
            optimal_min, optimal_max = ComfortConfig.OPTIMAL_RANGES['humidity']
            acceptable_min, acceptable_max = ComfortConfig.ACCEPTABLE_RANGES['humidity']
            
            if optimal_min <= hum <= optimal_max:
                return 1.0
            elif acceptable_min <= hum < optimal_min:
                return 0.9 - (optimal_min - hum) * 0.01
            elif optimal_max < hum <= acceptable_max:
                return 0.9 - (hum - optimal_max) * 0.01
            else:
                return max(0.5, 0.8 - abs(hum - (optimal_min + optimal_max) / 2) * 0.03)
        except Exception as e:
            logger.error(f"计算湿度评分失败: {str(e)}")
            return 0.5
    
    def _calculate_noise_score(self, noise: float) -> float:
        try:
            optimal_max = ComfortConfig.OPTIMAL_RANGES['noise'][1]
            acceptable_max = ComfortConfig.ACCEPTABLE_RANGES['noise'][1]
            
            if noise <= optimal_max:
                return 1.0
            elif optimal_max < noise <= acceptable_max:
                return 0.95 - (noise - optimal_max) * 0.01
            elif acceptable_max < noise <= 65.0:
                return 0.8 - (noise - acceptable_max) * 0.02
            else:
                return max(0.3, 0.5 - (noise - 65.0) * 0.02)
        except Exception as e:
            logger.error(f"计算噪音评分失败: {str(e)}")
            return 0.5
    
    def _calculate_brightness_score(self, brightness: float) -> float:
        try:
            optimal_min, optimal_max = ComfortConfig.OPTIMAL_RANGES['brightness']
            acceptable_min, acceptable_max = ComfortConfig.ACCEPTABLE_RANGES['brightness']
            
            if optimal_min <= brightness <= optimal_max:
                return 1.0
            elif acceptable_min <= brightness < optimal_min:
                return 0.85 - (optimal_min - brightness) * 0.0005
            elif optimal_max < brightness <= acceptable_max:
                return 0.85 - (brightness - optimal_max) * 0.0005
            else:
                return max(0.5, 0.7 - abs(brightness - (optimal_min + optimal_max) / 2) * 0.0005)
        except Exception as e:
            logger.error(f"计算亮度评分失败: {str(e)}")
            return 0.5


class SensorUpdateThread(QThread):
    data_updated = pyqtSignal(dict)
    error_occurred = pyqtSignal(str)
    degradation_notice = pyqtSignal(str)
    
    def __init__(self, simulator: EnvironmentSimulator, workstation_ids: List[int], 
                 update_interval: int = None, fallback_provider: Optional[SensorFallbackProvider] = None):
        super().__init__()
        self.simulator = simulator
        self.workstation_ids = workstation_ids
        self.update_interval = update_interval if update_interval else SensorConfig.UPDATE_INTERVAL_MS
        self._is_running = True
        self._fallback_provider = fallback_provider or FallbackRegistry.get_or_create(
            'sensor', SensorFallbackProvider
        )
        self._consecutive_errors = 0
        self._max_consecutive_errors = 5
    
    def run(self):
        logger.info(f"传感器更新线程已启动，更新间隔: {self.update_interval}ms")
        
        while self._is_running:
            try:
                all_data = {}
                errors_count = 0
                
                for ws_id in self.workstation_ids:
                    try:
                        env_data = self.simulator.get_environment_data(ws_id)
                        comfort_score = self.simulator.calculate_comfort_score(env_data)
                        env_data['comfort_score'] = comfort_score
                        all_data[ws_id] = env_data
                    except SensorException as e:
                        logger.warning(f"获取工位 {ws_id} 传感器数据失败: {e.message}")
                        errors_count += 1
                        
                        fallback_data = self._fallback_provider.get_fallback(ws_id)
                        if fallback_data:
                            fallback_data['comfort_score'] = self.simulator.calculate_comfort_score(fallback_data)
                            fallback_data['is_fallback'] = True
                            all_data[ws_id] = fallback_data
                            logger.warning(f"使用降级数据替代工位 {ws_id}")
                        
                        continue
                    except Exception as e:
                        logger.error(f"获取工位 {ws_id} 传感器数据发生未知错误: {str(e)}", exc_info=True)
                        errors_count += 1
                        continue
                
                if errors_count > 0:
                    self._consecutive_errors += 1
                    if self._consecutive_errors >= self._max_consecutive_errors:
                        logger.warning(f"连续 {self._consecutive_errors} 次传感器读取失败，启用降级模式")
                        GracefulDegradationManager.degrade_feature(
                            'sensor_reading',
                            f"连续 {self._consecutive_errors} 次读取失败"
                        )
                        self.degradation_notice.emit("传感器读取不稳定，已启用降级模式")
                else:
                    if self._consecutive_errors > 0:
                        self._consecutive_errors = 0
                        if GracefulDegradationManager.is_degraded('sensor_reading'):
                            GracefulDegradationManager.restore_feature('sensor_reading')
                            logger.info("传感器读取恢复正常")
                
                if all_data:
                    self.data_updated.emit(all_data)
                    
            except Exception as e:
                logger.error(f"传感器更新循环发生错误: {str(e)}", exc_info=True)
                self.error_occurred.emit(str(e))
            
            self.msleep(self.update_interval)
            
        logger.info("传感器更新线程已停止")

    def stop(self):
        self._is_running = False
        self.wait()

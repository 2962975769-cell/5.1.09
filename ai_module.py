import random
from datetime import datetime, timedelta
from typing import List, Dict, Optional, Tuple
import hashlib
import json

from config import (
    PeakPredictionConfig, RecommendationConfig,
    ComfortConfig, ErrorMessages, ExceptionPolicyConfig
)
from exception_handler import (
    LoggerProvider, FallbackRegistry, AIFallbackProvider,
    GracefulDegradationManager, RetryFailedError, with_retry, with_fallback
)


logger = LoggerProvider().get_logger(__name__)


class AIException(Exception):
    def __init__(self, message: str, error_code: str = "AI_ERROR"):
        super().__init__(message)
        self.message = message
        self.error_code = error_code
    
    @classmethod
    def from_error(cls, error: Exception, error_code: str = "AI_ERROR") -> 'AIException':
        return cls(str(error), error_code=error_code)


class AICache:
    def __init__(self, ttl_seconds: int = None):
        self._ttl = ttl_seconds or ExceptionPolicyConfig.AI_CACHE_TTL_SECONDS
        self._predictions_cache: Dict[str, Tuple[Any, datetime]] = {}
        self._recommendations_cache: Dict[str, Tuple[Any, datetime]] = {}
    
    def _generate_key(self, prefix: str, *args, **kwargs) -> str:
        try:
            key_data = {
                'prefix': prefix,
                'args': str(args),
                'kwargs': {k: str(v) if not isinstance(v, (int, float, str, bool, type(None))) else v 
                           for k, v in kwargs.items()}
            }
            key_str = json.dumps(key_data, sort_keys=True, default=str)
            return hashlib.md5(key_str.encode()).hexdigest()[:16]
        except Exception as e:
            logger.warning(f"生成缓存键失败: {str(e)}")
            return f"{prefix}_{random.randint(0, 1000000)}"
    
    def _is_valid(self, cache_entry: Tuple[Any, datetime]) -> bool:
        if not cache_entry:
            return False
        _, timestamp = cache_entry
        elapsed = (datetime.now() - timestamp).total_seconds()
        return elapsed < self._ttl
    
    def get_prediction(self, *args, **kwargs) -> Optional[Any]:
        key = self._generate_key('pred', *args, **kwargs)
        entry = self._predictions_cache.get(key)
        if self._is_valid(entry):
            logger.debug(f"命中预测缓存: {key}")
            return entry[0]
        if key in self._predictions_cache:
            del self._predictions_cache[key]
        return None
    
    def set_prediction(self, value: Any, *args, **kwargs):
        key = self._generate_key('pred', *args, **kwargs)
        self._predictions_cache[key] = (value, datetime.now())
        logger.debug(f"缓存预测结果: {key}")
    
    def get_recommendation(self, *args, **kwargs) -> Optional[Any]:
        key = self._generate_key('rec', *args, **kwargs)
        entry = self._recommendations_cache.get(key)
        if self._is_valid(entry):
            logger.debug(f"命中推荐缓存: {key}")
            return entry[0]
        if key in self._recommendations_cache:
            del self._recommendations_cache[key]
        return None
    
    def set_recommendation(self, value: Any, *args, **kwargs):
        key = self._generate_key('rec', *args, **kwargs)
        self._recommendations_cache[key] = (value, datetime.now())
        logger.debug(f"缓存推荐结果: {key}")
    
    def clear_expired(self):
        expired_keys = []
        for key, entry in self._predictions_cache.items():
            if not self._is_valid(entry):
                expired_keys.append(key)
        for key in expired_keys:
            del self._predictions_cache[key]
        
        expired_keys = []
        for key, entry in self._recommendations_cache.items():
            if not self._is_valid(entry):
                expired_keys.append(key)
        for key in expired_keys:
            del self._recommendations_cache[key]
        
        logger.debug(f"清理了 {len(expired_keys)} 个过期缓存项")
    
    def clear_all(self):
        self._predictions_cache.clear()
        self._recommendations_cache.clear()
        logger.info("AI缓存已全部清除")


class PeakPredictor:
    def __init__(self, cache: Optional[AICache] = None, fallback_provider: Optional[AIFallbackProvider] = None):
        try:
            self._cache = cache or AICache()
            self._fallback_provider = fallback_provider or FallbackRegistry.get_or_create(
                'ai', AIFallbackProvider
            )
            self.hourly_pattern = self._generate_hourly_pattern()
            self.daily_pattern = dict(PeakPredictionConfig.DAILY_FACTORS)
            logger.info("高峰预测器初始化完成")
        except Exception as e:
            logger.error(f"高峰预测器初始化失败: {str(e)}", exc_info=True)
            raise AIException(
                f"高峰预测器初始化失败: {str(e)}",
                error_code="AI_PEAK_INIT_ERROR"
            )

    def _generate_hourly_pattern(self) -> Dict[int, float]:
        try:
            return dict(PeakPredictionConfig.HOURLY_PATTERN_WEEKDAY)
        except Exception as e:
            logger.error(f"生成小时模式失败: {str(e)}", exc_info=True)
            default_pattern = {hour: 0.5 for hour in range(24)}
            return default_pattern

    @with_retry(
        max_attempts=2,
        delay_ms=100,
        backoff_multiplier=1.5,
        exceptions=(AIException, RetryFailedError)
    )
    @with_fallback(
        fallback_provider_name='ai',
        fallback_operation='predict_peak_hours',
        exceptions=(AIException, ValueError)
    )
    def predict_peak_hours(self, target_date: datetime.date = None,
                           lookback_days: int = 30) -> List[Dict]:
        try:
            cached = self._cache.get_prediction(target_date, lookback_days)
            if cached is not None:
                return cached
            
            if target_date is None:
                target_date = datetime.now().date()
            
            if lookback_days <= 0:
                lookback_days = 30
            
            day_of_week = target_date.weekday()
            daily_factor = self.daily_pattern.get(day_of_week, 1.0)
            
            predictions = []
            for hour in range(24):
                try:
                    base_prob = self.hourly_pattern.get(hour, 0.1)
                    adjusted_prob = base_prob * daily_factor
                    
                    random_noise = random.uniform(-0.05, 0.05)
                    final_prob = max(0.0, min(1.0, adjusted_prob + random_noise))
                    
                    is_peak = final_prob > PeakPredictionConfig.PEAK_THRESHOLD
                    
                    if final_prob > PeakPredictionConfig.HIGH_INTENSITY_THRESHOLD:
                        intensity = 'high'
                    elif final_prob > PeakPredictionConfig.MEDIUM_INTENSITY_THRESHOLD:
                        intensity = 'medium'
                    else:
                        intensity = 'low'
                    
                    predictions.append({
                        'hour': hour,
                        'peak_probability': round(final_prob, 3),
                        'is_peak': is_peak,
                        'intensity': intensity
                    })
                except Exception as e:
                    logger.error(f"预测小时 {hour} 失败: {str(e)}")
                    predictions.append({
                        'hour': hour,
                        'peak_probability': 0.0,
                        'is_peak': False,
                        'intensity': 'low'
                    })
            
            self._cache.set_prediction(predictions, target_date, lookback_days)
            self._fallback_provider.cache_prediction('predict_peak_hours', predictions)
            
            return predictions
            
        except Exception as e:
            logger.error(f"高峰预测失败: {str(e)}", exc_info=True)
            raise AIException(
                ErrorMessages.AI_PREDICTION_ERROR.format(error=str(e)),
                error_code="AI_PEAK_PREDICT_ERROR"
            )

    def get_peak_summary(self, predictions: List[Dict]) -> Dict:
        try:
            if not predictions:
                return {
                    'has_peak': False,
                    'peak_count': 0,
                    'high_intensity_count': 0,
                    'medium_intensity_count': 0,
                    'max_probability': 0.0,
                    'peak_start': None,
                    'peak_end': None,
                    'all_peak_hours': []
                }
            
            peak_hours = [p for p in predictions if p.get('is_peak', False)]
            high_intensity = [p for p in peak_hours if p.get('intensity') == 'high']
            medium_intensity = [p for p in peak_hours if p.get('intensity') == 'medium']
            
            if peak_hours:
                max_prob = max(p.get('peak_probability', 0) for p in peak_hours)
                peak_hours_list = [p.get('hour', 0) for p in peak_hours]
                peak_start = min(peak_hours_list) if peak_hours_list else None
                peak_end = max(peak_hours_list) if peak_hours_list else None
            else:
                max_prob = 0.0
                peak_start = None
                peak_end = None
            
            return {
                'has_peak': len(peak_hours) > 0,
                'peak_count': len(peak_hours),
                'high_intensity_count': len(high_intensity),
                'medium_intensity_count': len(medium_intensity),
                'max_probability': max_prob,
                'peak_start': peak_start,
                'peak_end': peak_end,
                'all_peak_hours': [p.get('hour', 0) for p in peak_hours]
            }
            
        except Exception as e:
            logger.error(f"获取高峰摘要失败: {str(e)}", exc_info=True)
            return {
                'has_peak': False,
                'peak_count': 0,
                'high_intensity_count': 0,
                'medium_intensity_count': 0,
                'max_probability': 0.0,
                'peak_start': None,
                'peak_end': None,
                'all_peak_hours': []
            }


class WorkstationRecommender:
    def __init__(self, 
                 peak_predictor: Optional[PeakPredictor] = None,
                 cache: Optional[AICache] = None,
                 fallback_provider: Optional[AIFallbackProvider] = None):
        try:
            self._peak_predictor = peak_predictor or PeakPredictor()
            self._cache = cache or AICache()
            self._fallback_provider = fallback_provider or FallbackRegistry.get_or_create(
                'ai', AIFallbackProvider
            )
            self._consecutive_errors = 0
            self._max_consecutive_errors = 3
            logger.info("工位推荐器初始化完成")
        except AIException:
            raise
        except Exception as e:
            logger.error(f"工位推荐器初始化失败: {str(e)}", exc_info=True)
            raise AIException(
                f"工位推荐器初始化失败: {str(e)}",
                error_code="AI_REC_INIT_ERROR"
            )

    @with_retry(
        max_attempts=2,
        delay_ms=100,
        backoff_multiplier=1.5,
        exceptions=(AIException, RetryFailedError)
    )
    @with_fallback(
        fallback_provider_name='ai',
        fallback_operation='recommend_workstations',
        exceptions=(AIException, ValueError)
    )
    def recommend_workstations(self, 
                                available_workstations: List[Dict],
                                environment_data: Dict[int, Dict],
                                user_preferences: Dict = None,
                                target_time: datetime = None) -> List[Dict]:
        try:
            if target_time is None:
                target_time = datetime.now()
            
            cached = self._cache.get_recommendation(
                [ws.get('id') for ws in available_workstations],
                user_preferences,
                target_time
            )
            if cached is not None:
                return cached
            
            if user_preferences is None:
                user_preferences = {
                    'temperature_preference': 'normal',
                    'noise_tolerance': 'medium',
                    'brightness_preference': 'medium',
                    'equipment_needs': []
                }
            
            if not available_workstations:
                logger.warning("没有可用的工位进行推荐")
                return []
            
            if not isinstance(available_workstations, list):
                raise ValueError("available_workstations 必须是列表类型")
            
            scored_workstations = []
            
            for ws in available_workstations:
                try:
                    if not isinstance(ws, dict):
                        logger.warning(f"无效的工位数据类型: {type(ws)}，跳过")
                        continue
                    
                    ws_id = ws.get('id')
                    if ws_id is None:
                        logger.warning("工位缺少ID字段，跳过")
                        continue
                    
                    env_data = environment_data.get(ws_id, {})
                    comfort_score = env_data.get('comfort_score', 50.0)
                    
                    preference_score = self._calculate_preference_score(env_data, user_preferences)
                    peak_factor = self._calculate_peak_factor(target_time)
                    equipment_score = self._calculate_equipment_score(
                        ws, user_preferences.get('equipment_needs', [])
                    )
                    
                    weights = RecommendationConfig.SCORE_WEIGHTS
                    final_score = (
                        comfort_score * weights['comfort'] +
                        preference_score * weights['preference'] +
                        peak_factor * weights['peak'] +
                        equipment_score * weights['equipment']
                    )
                    
                    scored_workstations.append({
                        'workstation': ws,
                        'environment': env_data,
                        'scores': {
                            'comfort': comfort_score,
                            'preference': preference_score,
                            'peak': peak_factor,
                            'equipment': equipment_score,
                            'final': round(final_score, 1)
                        }
                    })
                    
                except Exception as e:
                    logger.error(f"处理工位时发生错误: {str(e)}", exc_info=True)
                    continue
            
            scored_workstations.sort(key=lambda x: x['scores']['final'], reverse=True)
            
            self._cache.set_recommendation(
                scored_workstations,
                [ws.get('id') for ws in available_workstations],
                user_preferences,
                target_time
            )
            
            self._fallback_provider.cache_prediction(
                'recommend_workstations',
                scored_workstations
            )
            
            self._consecutive_errors = 0
            
            logger.info(f"完成 {len(scored_workstations)} 个工位的推荐评分")
            return scored_workstations
            
        except ValueError as e:
            self._consecutive_errors += 1
            if self._consecutive_errors >= self._max_consecutive_errors:
                GracefulDegradationManager.degrade_feature(
                    'ai_recommendation',
                    f"连续 {self._consecutive_errors} 次推荐失败"
                )
            logger.error(f"推荐参数错误: {str(e)}")
            raise AIException(str(e), error_code="AI_REC_INVALID_PARAM")
        except Exception as e:
            self._consecutive_errors += 1
            if self._consecutive_errors >= self._max_consecutive_errors:
                GracefulDegradationManager.degrade_feature(
                    'ai_recommendation',
                    f"连续 {self._consecutive_errors} 次推荐失败"
                )
            logger.error(f"工位推荐失败: {str(e)}", exc_info=True)
            raise AIException(
                ErrorMessages.AI_PREDICTION_ERROR.format(error=str(e)),
                error_code="AI_REC_ERROR"
            )

    def _calculate_preference_score(self, env_data: Dict, preferences: Dict) -> float:
        try:
            if not env_data:
                return 50.0
            
            temp = env_data.get('temperature', ComfortConfig.OPTIMAL_RANGES['temperature'][0])
            hum = env_data.get('humidity', ComfortConfig.OPTIMAL_RANGES['humidity'][0])
            noise = env_data.get('noise_level', 40.0)
            brightness = env_data.get('brightness', ComfortConfig.OPTIMAL_RANGES['brightness'][0])
            
            temp_pref = preferences.get('temperature_preference', 'normal')
            noise_tol = preferences.get('noise_tolerance', 'medium')
            bright_pref = preferences.get('brightness_preference', 'medium')
            
            temp_score = self._calculate_temp_preference_score(temp, temp_pref)
            noise_score = self._calculate_noise_preference_score(noise, noise_tol)
            bright_score = self._calculate_bright_preference_score(brightness, bright_pref)
            
            total_score = temp_score * 0.4 + noise_score * 0.35 + bright_score * 0.25
            
            return round(total_score * 100, 1)
            
        except Exception as e:
            logger.error(f"计算偏好评分失败: {str(e)}", exc_info=True)
            return 50.0

    def _calculate_temp_preference_score(self, temp: float, temp_pref: str) -> float:
        try:
            temp_ranges = RecommendationConfig.PREFERENCE_TEMPERATURE
            
            if temp_pref not in temp_ranges:
                temp_pref = 'normal'
            
            optimal_min, optimal_max = temp_ranges[temp_pref]
            
            if optimal_min <= temp <= optimal_max:
                return 1.0
            elif temp < optimal_min:
                return max(0.5, 0.8 - (optimal_min - temp) * 0.15)
            else:
                return max(0.5, 0.8 - (temp - optimal_max) * 0.15)
                
        except Exception as e:
            logger.error(f"计算温度偏好评分失败: {str(e)}")
            return 0.5

    def _calculate_noise_preference_score(self, noise: float, noise_tol: str) -> float:
        try:
            noise_thresholds = RecommendationConfig.PREFERENCE_NOISE
            
            if noise_tol not in noise_thresholds:
                noise_tol = 'medium'
            
            threshold = noise_thresholds[noise_tol]
            
            if noise_tol == 'low':
                if noise <= threshold:
                    return 1.0
                elif noise <= 40.0:
                    return 0.8 - (noise - threshold) * 0.03
                else:
                    return max(0.3, 0.5 - (noise - 40.0) * 0.02)
            elif noise_tol == 'high':
                if noise <= threshold:
                    return 1.0
                elif noise <= 65.0:
                    return 0.9 - (noise - threshold) * 0.01
                else:
                    return max(0.5, 0.8 - (noise - 65.0) * 0.03)
            else:
                if noise <= threshold:
                    return 1.0
                elif noise <= 55.0:
                    return 0.9 - (noise - threshold) * 0.0067
                else:
                    return max(0.4, 0.8 - (noise - 55.0) * 0.04)
                    
        except Exception as e:
            logger.error(f"计算噪音偏好评分失败: {str(e)}")
            return 0.5

    def _calculate_bright_preference_score(self, brightness: float, bright_pref: str) -> float:
        try:
            bright_ranges = RecommendationConfig.PREFERENCE_BRIGHTNESS
            
            if bright_pref not in bright_ranges:
                bright_pref = 'medium'
            
            optimal_min, optimal_max = bright_ranges[bright_pref]
            center = (optimal_min + optimal_max) / 2
            
            if optimal_min <= brightness <= optimal_max:
                return 1.0
            else:
                return max(0.5, 0.8 - abs(brightness - center) * 0.001)
                
        except Exception as e:
            logger.error(f"计算亮度偏好评分失败: {str(e)}")
            return 0.5

    def _calculate_peak_factor(self, target_time: datetime) -> float:
        try:
            hour = target_time.hour
            day_of_week = target_time.weekday()
            
            base_factor = 50.0
            
            if 9 <= hour < 12 or 14 <= hour < 18:
                base_factor = 40.0
            elif 12 <= hour < 14:
                base_factor = 70.0
            elif 18 <= hour < 21:
                base_factor = 80.0
            else:
                base_factor = 90.0
            
            if day_of_week >= 5:
                base_factor = min(100.0, base_factor + 15.0)
            
            return base_factor
            
        except Exception as e:
            logger.error(f"计算高峰因子失败: {str(e)}")
            return 50.0

    def _calculate_equipment_score(self, workstation: Dict, equipment_needs: List[str]) -> float:
        try:
            if not equipment_needs:
                return 100.0
            
            if not isinstance(equipment_needs, list):
                return 100.0
            
            score = 100.0
            equipment_map = {
                'monitor': 'has_monitor',
                'keyboard': 'has_keyboard',
                'mouse': 'has_mouse'
            }
            
            penalty = RecommendationConfig.EQUIPMENT_PENALTY
            
            for need in equipment_needs:
                try:
                    db_field = equipment_map.get(need)
                    if db_field and not workstation.get(db_field, 0):
                        score -= penalty
                except Exception as e:
                    logger.warning(f"检查设备需求 {need} 时出错: {str(e)}")
                    continue
            
            return max(0.0, score)
            
        except Exception as e:
            logger.error(f"计算设备评分失败: {str(e)}")
            return 100.0

    def get_recommendation_summary(self, recommendations: List[Dict]) -> Dict:
        try:
            if not recommendations:
                return {
                    'best_choice': None,
                    'alternatives': [],
                    'total_available': 0
                }
            
            if not isinstance(recommendations, list):
                logger.warning(f"推荐数据类型无效: {type(recommendations)}")
                return {
                    'best_choice': None,
                    'alternatives': [],
                    'total_available': 0
                }
            
            best = recommendations[0] if len(recommendations) > 0 else None
            alternatives = recommendations[1:5] if len(recommendations) > 1 else []
            
            return {
                'best_choice': best,
                'alternatives': alternatives,
                'total_available': len(recommendations)
            }
            
        except Exception as e:
            logger.error(f"获取推荐摘要失败: {str(e)}", exc_info=True)
            return {
                'best_choice': None,
                'alternatives': [],
                'total_available': 0
            }

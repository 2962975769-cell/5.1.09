import logging
import time
import threading
from datetime import datetime, timedelta
from typing import Any, Callable, TypeVar, Optional, Dict, Tuple
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum

from config import ExceptionPolicyConfig, SensorConfig, PeakPredictionConfig


logger = logging.getLogger(__name__)


T = TypeVar('T')


class CircuitState(Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


@dataclass
class CircuitBreaker:
    name: str
    failure_threshold: int = ExceptionPolicyConfig.CIRCUIT_BREAKER_FAILURE_THRESHOLD
    reset_timeout_ms: int = ExceptionPolicyConfig.CIRCUIT_BREAKER_RESET_TIMEOUT_MS
    
    _state: CircuitState = CircuitState.CLOSED
    _failure_count: int = 0
    _last_failure_time: Optional[datetime] = None
    _lock: threading.Lock = field(default_factory=threading.Lock)
    
    def can_execute(self) -> Tuple[bool, str]:
        with self._lock:
            if self._state == CircuitState.CLOSED:
                return True, "Circuit closed"
            
            if self._state == CircuitState.OPEN:
                if self._last_failure_time:
                    elapsed_ms = (datetime.now() - self._last_failure_time).total_seconds() * 1000
                    if elapsed_ms >= self.reset_timeout_ms:
                        self._state = CircuitState.HALF_OPEN
                        self._failure_count = 0
                        return True, "Circuit half-open, allowing test call"
                
                return False, f"Circuit open, retry in {self.reset_timeout_ms}ms"
            
            if self._state == CircuitState.HALF_OPEN:
                return True, "Circuit half-open, testing"
        
        return False, "Unknown state"
    
    def record_success(self):
        with self._lock:
            self._state = CircuitState.CLOSED
            self._failure_count = 0
            logger.debug(f"Circuit breaker '{self.name}': success recorded, state changed to CLOSED")
    
    def record_failure(self, exception: Optional[Exception] = None):
        with self._lock:
            self._failure_count += 1
            self._last_failure_time = datetime.now()
            
            if self._state == CircuitState.HALF_OPEN:
                self._state = CircuitState.OPEN
                logger.warning(f"Circuit breaker '{self.name}': test call failed, state changed to OPEN")
            elif self._failure_count >= self.failure_threshold:
                self._state = CircuitState.OPEN
                logger.warning(
                    f"Circuit breaker '{self.name}': failure threshold reached, "
                    f"state changed to OPEN. Failures: {self._failure_count}"
                )
            
            if exception:
                logger.debug(f"Circuit breaker '{self.name}' recorded failure: {str(exception)}")
    
    def get_state(self) -> CircuitState:
        with self._lock:
            return self._state
    
    def reset(self):
        with self._lock:
            self._state = CircuitState.CLOSED
            self._failure_count = 0
            self._last_failure_time = None
            logger.info(f"Circuit breaker '{self.name}': manually reset to CLOSED")


class CircuitBreakerRegistry:
    _registry: Dict[str, CircuitBreaker] = {}
    _lock: threading.Lock = threading.Lock()
    
    @classmethod
    def get(cls, name: str, **kwargs) -> CircuitBreaker:
        with cls._lock:
            if name not in cls._registry:
                cls._registry[name] = CircuitBreaker(name=name, **kwargs)
            return cls._registry[name]
    
    @classmethod
    def reset_all(cls):
        with cls._lock:
            for cb in cls._registry.values():
                cb.reset()
            logger.info("All circuit breakers reset")
    
    @classmethod
    def get_all_states(cls) -> Dict[str, str]:
        with cls._lock:
            return {name: cb.get_state().value for name, cb in cls._registry.items()}


def with_retry(
    max_attempts: int = 3,
    delay_ms: int = 500,
    backoff_multiplier: float = 2.0,
    exceptions: Tuple[type, ...] = (Exception,),
    circuit_breaker_name: Optional[str] = None
) -> Callable[[Callable[..., T]], Callable[..., T]]:
    def decorator(func: Callable[..., T]) -> Callable[..., T]:
        def wrapper(*args, **kwargs) -> T:
            last_exception: Optional[Exception] = None
            current_delay = delay_ms
            
            circuit_breaker: Optional[CircuitBreaker] = None
            if circuit_breaker_name:
                circuit_breaker = CircuitBreakerRegistry.get(circuit_breaker_name)
            
            for attempt in range(max_attempts):
                if circuit_breaker:
                    can_run, reason = circuit_breaker.can_execute()
                    if not can_run:
                        raise CircuitBreakerOpenError(
                            f"Circuit breaker '{circuit_breaker_name}' is open: {reason}"
                        )
                
                try:
                    result = func(*args, **kwargs)
                    if circuit_breaker:
                        circuit_breaker.record_success()
                    return result
                    
                except exceptions as e:
                    last_exception = e
                    
                    if circuit_breaker:
                        circuit_breaker.record_failure(e)
                    
                    if attempt < max_attempts - 1:
                        delay_seconds = current_delay / 1000.0
                        logger.warning(
                            f"Retry attempt {attempt + 1}/{max_attempts} failed for {func.__name__}. "
                            f"Retrying in {delay_seconds:.2f}s. Error: {str(e)}"
                        )
                        time.sleep(delay_seconds)
                        current_delay *= backoff_multiplier
                    else:
                        logger.error(
                            f"All {max_attempts} retry attempts failed for {func.__name__}. "
                            f"Last error: {str(e)}",
                            exc_info=True
                        )
            
            if last_exception:
                raise last_exception
            
            raise RetryFailedError(f"Function {func.__name__} failed after {max_attempts} attempts")
        
        return wrapper
    return decorator


class RetryFailedError(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class CircuitBreakerOpenError(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class FallbackProvider(ABC):
    @abstractmethod
    def get_fallback(self, *args, **kwargs) -> Any:
        pass


class DatabaseFallbackProvider(FallbackProvider):
    def __init__(self):
        self._cached_workstations: Optional[list] = None
        self._cached_users: Optional[list] = None
        self._cache_time: Optional[datetime] = None
        self._cache_ttl_seconds = 300
    
    def update_cache(self, workstations: list, users: list):
        self._cached_workstations = workstations
        self._cached_users = users
        self._cache_time = datetime.now()
        logger.debug("Database fallback cache updated")
    
    def _is_cache_valid(self) -> bool:
        if self._cache_time is None:
            return False
        elapsed = (datetime.now() - self._cache_time).total_seconds()
        return elapsed < self._cache_ttl_seconds
    
    def get_fallback(self, operation: str, *args, **kwargs) -> Any:
        if operation == 'get_all_workstations':
            if self._is_cache_valid() and self._cached_workstations:
                logger.warning("Using cached workstations as fallback")
                return self._cached_workstations
            return []
        
        if operation == 'get_all_users':
            if self._is_cache_valid() and self._cached_users:
                logger.warning("Using cached users as fallback")
                return self._cached_users
            return []
        
        if operation == 'get_workstation_by_id':
            if self._is_cache_valid() and self._cached_workstations:
                ws_id = args[0] if args else kwargs.get('ws_id')
                for ws in self._cached_workstations:
                    if ws.get('id') == ws_id:
                        logger.warning(f"Using cached workstation {ws_id} as fallback")
                        return ws
            return None
        
        logger.warning(f"No fallback available for operation: {operation}")
        return None


class SensorFallbackProvider(FallbackProvider):
    def __init__(self):
        self._last_valid_data: Dict[int, Dict] = {}
        self._default_values = SensorConfig.BASE_VALUES.copy()
    
    def update_last_valid(self, workstation_id: int, data: Dict):
        self._last_valid_data[workstation_id] = data.copy()
    
    def get_fallback(self, workstation_id: int, *args, **kwargs) -> Dict:
        if workstation_id in self._last_valid_data:
            logger.warning(f"Using last valid sensor data for workstation {workstation_id}")
            return self._last_valid_data[workstation_id].copy()
        
        logger.warning(f"Using default sensor values for workstation {workstation_id}")
        return self._default_values.copy()


class AIFallbackProvider(FallbackProvider):
    def __init__(self):
        self._cached_predictions: Dict[str, Tuple[Any, datetime]] = {}
        self._cache_ttl = ExceptionPolicyConfig.AI_CACHE_TTL_SECONDS
    
    def cache_prediction(self, key: str, result: Any):
        self._cached_predictions[key] = (result, datetime.now())
        logger.debug(f"Cached AI prediction for key: {key}")
    
    def _get_cached(self, key: str) -> Optional[Any]:
        if key not in self._cached_predictions:
            return None
        
        result, cache_time = self._cached_predictions[key]
        elapsed = (datetime.now() - cache_time).total_seconds()
        
        if elapsed < self._cache_ttl:
            logger.warning(f"Using cached AI prediction for key: {key}")
            return result
        
        del self._cached_predictions[key]
        return None
    
    def get_fallback(self, operation: str, *args, **kwargs) -> Any:
        cache_key = f"{operation}_{str(args)}_{str(kwargs)}"
        
        cached = self._get_cached(cache_key)
        if cached is not None:
            return cached
        
        if operation == 'predict_peak_hours':
            logger.warning("Using default peak pattern as fallback")
            default_predictions = []
            for hour in range(24):
                prob = PeakPredictionConfig.HOURLY_PATTERN_WEEKDAY.get(hour, 0.1)
                is_peak = prob >= PeakPredictionConfig.PEAK_THRESHOLD
                intensity = 'high' if prob >= 0.8 else 'medium' if prob >= 0.5 else 'low'
                
                default_predictions.append({
                    'hour': hour,
                    'peak_probability': prob,
                    'is_peak': is_peak,
                    'intensity': intensity
                })
            return default_predictions
        
        if operation == 'recommend_workstations':
            logger.warning("Using simple recommendation fallback (sorted by ID)")
            workstations = kwargs.get('available_workstations', args[0] if args else [])
            return [
                {
                    'workstation': ws,
                    'scores': {'final': 50, 'comfort': 50, 'preference': 50, 'peak': 50, 'equipment': 50},
                    'environment': {}
                }
                for ws in workstations
            ]
        
        logger.warning(f"No AI fallback available for operation: {operation}")
        return None


class UIFallbackProvider(FallbackProvider):
    def __init__(self):
        self.fallback_color = ExceptionPolicyConfig.UI_FALLBACK_COLOR
        self.fallback_text = ExceptionPolicyConfig.UI_FALLBACK_TEXT
    
    def get_fallback(self, operation: str, *args, **kwargs) -> Any:
        if operation == 'safe_color':
            return self.fallback_color
        
        if operation == 'display_text':
            return self.fallback_text
        
        if operation == 'workstation_widget':
            return {
                'color': self.fallback_color,
                'text': self.fallback_text
            }
        
        return None


class FallbackRegistry:
    _providers: Dict[str, FallbackProvider] = {}
    
    @classmethod
    def register(cls, name: str, provider: FallbackProvider):
        cls._providers[name] = provider
        logger.info(f"Registered fallback provider: {name}")
    
    @classmethod
    def get(cls, name: str) -> Optional[FallbackProvider]:
        return cls._providers.get(name)
    
    @classmethod
    def get_or_create(cls, name: str, provider_class: type) -> FallbackProvider:
        if name not in cls._providers:
            cls._providers[name] = provider_class()
        return cls._providers[name]


FallbackRegistry.register('database', DatabaseFallbackProvider())
FallbackRegistry.register('sensor', SensorFallbackProvider())
FallbackRegistry.register('ai', AIFallbackProvider())
FallbackRegistry.register('ui', UIFallbackProvider())


def with_fallback(
    fallback_provider_name: str,
    fallback_operation: str,
    exceptions: Tuple[type, ...] = (Exception,)
) -> Callable[[Callable[..., T]], Callable[..., T]]:
    def decorator(func: Callable[..., T]) -> Callable[..., T]:
        def wrapper(*args, **kwargs) -> T:
            try:
                return func(*args, **kwargs)
            except exceptions as e:
                provider = FallbackRegistry.get(fallback_provider_name)
                if provider:
                    logger.warning(
                        f"Operation {func.__name__} failed, using fallback. "
                        f"Provider: {fallback_provider_name}, Operation: {fallback_operation}. "
                        f"Error: {str(e)}"
                    )
                    return provider.get_fallback(fallback_operation, *args, **kwargs)
                
                logger.error(
                    f"Operation {func.__name__} failed and no fallback available. Error: {str(e)}",
                    exc_info=True
                )
                raise
        
        return wrapper
    return decorator


class GracefulDegradationManager:
    _degraded_features: set = set()
    _lock: threading.Lock = threading.Lock()
    
    @classmethod
    def degrade_feature(cls, feature_name: str, reason: str = ""):
        with cls._lock:
            if feature_name not in cls._degraded_features:
                cls._degraded_features.add(feature_name)
                logger.warning(f"Feature '{feature_name}' degraded: {reason}")
    
    @classmethod
    def restore_feature(cls, feature_name: str):
        with cls._lock:
            if feature_name in cls._degraded_features:
                cls._degraded_features.remove(feature_name)
                logger.info(f"Feature '{feature_name}' restored")
    
    @classmethod
    def is_degraded(cls, feature_name: str) -> bool:
        with cls._lock:
            return feature_name in cls._degraded_features
    
    @classmethod
    def get_degraded_features(cls) -> set:
        with cls._lock:
            return cls._degraded_features.copy()


class LoggerProvider:
    _instance: Optional['LoggerProvider'] = None
    _lock: threading.Lock = threading.Lock()
    
    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance
    
    def __init__(self):
        if self._initialized:
            return
        
        self._initialized = True
        self._loggers: Dict[str, logging.Logger] = {}
    
    def get_logger(self, name: str) -> logging.Logger:
        if name not in self._loggers:
            self._loggers[name] = logging.getLogger(name)
        return self._loggers[name]
    
    @staticmethod
    def configure(level: str = 'INFO', format_str: Optional[str] = None):
        from config import LoggingConfig
        
        log_level = getattr(logging, level.upper(), logging.INFO)
        log_format = format_str or LoggingConfig.LOG_FORMAT
        
        logging.basicConfig(
            level=log_level,
            format=log_format,
            force=True
        )
        logger.info(f"Logger configured with level: {level}")


logger_provider = LoggerProvider()

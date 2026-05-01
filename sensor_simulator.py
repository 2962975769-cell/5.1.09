import random
import math
from datetime import datetime, timedelta
from typing import Dict, Optional, List
from PyQt5.QtCore import QThread, pyqtSignal


class EnvironmentSimulator:
    def __init__(self):
        self.base_temperature = 24.0
        self.base_humidity = 50.0
        self.base_noise = 30.0
        self.base_brightness = 500.0
        
        self.temperature_variation = {}
        self.humidity_variation = {}
        self.noise_variation = {}
        self.brightness_variation = {}
        
        self._init_variations()

    def _init_variations(self):
        for i in range(1, 19):
            self.temperature_variation[i] = random.uniform(-2.0, 2.0)
            self.humidity_variation[i] = random.uniform(-10.0, 10.0)
            self.noise_variation[i] = random.uniform(-5.0, 5.0)
            self.brightness_variation[i] = random.uniform(-100.0, 100.0)

    def _get_time_factor(self) -> Dict[str, float]:
        now = datetime.now()
        hour = now.hour
        minute = now.minute
        day_of_week = now.weekday()
        
        time_of_day = hour + minute / 60.0
        
        temp_time_factor = 1.0
        if 6 <= hour < 10:
            temp_time_factor = 0.9 + 0.1 * (hour - 6) / 4
        elif 10 <= hour < 14:
            temp_time_factor = 1.0 + 0.05 * (hour - 10) / 4
        elif 14 <= hour < 18:
            temp_time_factor = 1.05 - 0.05 * (hour - 14) / 4
        else:
            temp_time_factor = 0.85
        
        hum_time_factor = 1.0
        if 8 <= hour < 12:
            hum_time_factor = 0.9
        elif 12 <= hour < 16:
            hum_time_factor = 0.85
        elif 16 <= hour < 20:
            hum_time_factor = 0.9
        else:
            hum_time_factor = 1.1
        
        noise_time_factor = 1.0
        is_weekday = day_of_week < 5
        if is_weekday:
            if 9 <= hour < 12:
                noise_time_factor = 1.3
            elif 14 <= hour < 17:
                noise_time_factor = 1.2
            elif 12 <= hour < 14:
                noise_time_factor = 0.8
            elif 18 <= hour < 20:
                noise_time_factor = 0.5
            else:
                noise_time_factor = 0.3
        else:
            noise_time_factor = 0.2
        
        brightness_time_factor = 1.0
        if 6 <= hour < 12:
            brightness_time_factor = 0.7 + 0.5 * (hour - 6) / 6
        elif 12 <= hour < 18:
            brightness_time_factor = 1.2 - 0.7 * (hour - 12) / 6
        else:
            brightness_time_factor = 0.3
        
        return {
            'temperature': temp_time_factor,
            'humidity': hum_time_factor,
            'noise': noise_time_factor,
            'brightness': brightness_time_factor
        }

    def get_environment_data(self, workstation_id: int) -> Dict:
        time_factors = self._get_time_factor()
        
        random_temp = random.uniform(-0.3, 0.3)
        random_hum = random.uniform(-2.0, 2.0)
        random_noise = random.uniform(-3.0, 3.0)
        random_bright = random.uniform(-50.0, 50.0)
        
        temperature = (self.base_temperature + self.temperature_variation.get(workstation_id, 0) + random_temp) * time_factors['temperature']
        humidity = (self.base_humidity + self.humidity_variation.get(workstation_id, 0) + random_hum) * time_factors['humidity']
        noise = (self.base_noise + self.noise_variation.get(workstation_id, 0) + random_noise) * time_factors['noise']
        brightness = (self.base_brightness + self.brightness_variation.get(workstation_id, 0) + random_bright) * time_factors['brightness']
        
        temperature = max(18.0, min(30.0, temperature))
        humidity = max(30.0, min(80.0, humidity))
        noise = max(20.0, min(80.0, noise))
        brightness = max(50.0, min(1000.0, brightness))
        
        return {
            'workstation_id': workstation_id,
            'temperature': round(temperature, 1),
            'humidity': round(humidity, 1),
            'noise_level': round(noise, 1),
            'brightness': round(brightness, 1),
            'timestamp': datetime.now()
        }

    def calculate_comfort_score(self, env_data: Dict) -> float:
        temp = env_data['temperature']
        hum = env_data['humidity']
        noise = env_data['noise_level']
        brightness = env_data['brightness']
        
        temp_score = 1.0
        if 22.0 <= temp <= 25.0:
            temp_score = 1.0
        elif 20.0 <= temp < 22.0:
            temp_score = 0.9 - (22.0 - temp) * 0.05
        elif 25.0 < temp <= 27.0:
            temp_score = 0.9 - (temp - 25.0) * 0.05
        else:
            temp_score = max(0.5, 0.8 - abs(temp - 23.5) * 0.1)
        
        hum_score = 1.0
        if 45.0 <= hum <= 65.0:
            hum_score = 1.0
        elif 35.0 <= hum < 45.0:
            hum_score = 0.9 - (45.0 - hum) * 0.01
        elif 65.0 < hum <= 75.0:
            hum_score = 0.9 - (hum - 65.0) * 0.01
        else:
            hum_score = max(0.5, 0.8 - abs(hum - 55.0) * 0.03)
        
        noise_score = 1.0
        if noise <= 35.0:
            noise_score = 1.0
        elif 35.0 < noise <= 50.0:
            noise_score = 0.95 - (noise - 35.0) * 0.01
        elif 50.0 < noise <= 65.0:
            noise_score = 0.8 - (noise - 50.0) * 0.02
        else:
            noise_score = max(0.3, 0.5 - (noise - 65.0) * 0.02)
        
        bright_score = 1.0
        if 300.0 <= brightness <= 700.0:
            bright_score = 1.0
        elif 100.0 <= brightness < 300.0:
            bright_score = 0.85 - (300.0 - brightness) * 0.0005
        elif 700.0 < brightness <= 900.0:
            bright_score = 0.85 - (brightness - 700.0) * 0.0005
        else:
            bright_score = max(0.5, 0.7 - abs(brightness - 500.0) * 0.0005)
        
        total_score = (temp_score * 0.35 + hum_score * 0.25 + 
                       noise_score * 0.25 + bright_score * 0.15)
        
        return round(total_score * 100, 1)


class SensorUpdateThread(QThread):
    data_updated = pyqtSignal(dict)
    
    def __init__(self, simulator: EnvironmentSimulator, workstation_ids: List[int], 
                 update_interval: int = 5000):
        super().__init__()
        self.simulator = simulator
        self.workstation_ids = workstation_ids
        self.update_interval = update_interval
        self._is_running = True

    def run(self):
        while self._is_running:
            all_data = {}
            for ws_id in self.workstation_ids:
                env_data = self.simulator.get_environment_data(ws_id)
                comfort_score = self.simulator.calculate_comfort_score(env_data)
                env_data['comfort_score'] = comfort_score
                all_data[ws_id] = env_data
            
            self.data_updated.emit(all_data)
            self.msleep(self.update_interval)

    def stop(self):
        self._is_running = False
        self.wait()

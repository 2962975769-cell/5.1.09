import numpy as np
import pandas as pd
from datetime import datetime, timedelta
from typing import List, Dict, Optional, Tuple
from collections import defaultdict
import random


class PeakPredictor:
    def __init__(self):
        self.hourly_pattern = self._generate_hourly_pattern()
        self.daily_pattern = self._generate_daily_pattern()

    def _generate_hourly_pattern(self) -> Dict[int, float]:
        pattern = {}
        for hour in range(24):
            if 6 <= hour < 9:
                pattern[hour] = 0.1 + 0.9 * (hour - 6) / 3
            elif 9 <= hour < 12:
                pattern[hour] = 1.0
            elif 12 <= hour < 14:
                pattern[hour] = 0.6
            elif 14 <= hour < 18:
                pattern[hour] = 0.9
            elif 18 <= hour < 21:
                pattern[hour] = 0.4 - 0.4 * (hour - 18) / 3
            else:
                pattern[hour] = 0.05
        return pattern

    def _generate_daily_pattern(self) -> Dict[int, float]:
        return {
            0: 1.0,
            1: 0.95,
            2: 0.9,
            3: 0.85,
            4: 0.8,
            5: 0.3,
            6: 0.15
        }

    def predict_peak_hours(self, target_date: datetime.date = None,
                           lookback_days: int = 30) -> List[Dict]:
        if target_date is None:
            target_date = datetime.now().date()
        
        day_of_week = target_date.weekday()
        daily_factor = self.daily_pattern.get(day_of_week, 1.0)
        
        predictions = []
        for hour in range(24):
            base_prob = self.hourly_pattern.get(hour, 0.1)
            adjusted_prob = base_prob * daily_factor
            
            random_noise = random.uniform(-0.05, 0.05)
            final_prob = max(0.0, min(1.0, adjusted_prob + random_noise))
            
            is_peak = final_prob > 0.6
            intensity = 'high' if final_prob > 0.8 else 'medium' if final_prob > 0.5 else 'low'
            
            predictions.append({
                'hour': hour,
                'peak_probability': round(final_prob, 3),
                'is_peak': is_peak,
                'intensity': intensity
            })
        
        return predictions

    def get_peak_summary(self, predictions: List[Dict]) -> Dict:
        peak_hours = [p for p in predictions if p['is_peak']]
        high_intensity = [p for p in peak_hours if p['intensity'] == 'high']
        medium_intensity = [p for p in peak_hours if p['intensity'] == 'medium']
        
        if peak_hours:
            max_prob = max(p['peak_probability'] for p in peak_hours)
            peak_hours_list = [p['hour'] for p in peak_hours]
            peak_start = min(peak_hours_list)
            peak_end = max(peak_hours_list)
        else:
            max_prob = 0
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
            'all_peak_hours': [p['hour'] for p in peak_hours]
        }


class WorkstationRecommender:
    def __init__(self):
        self.peak_predictor = PeakPredictor()

    def recommend_workstations(self, 
                                available_workstations: List[Dict],
                                environment_data: Dict[int, Dict],
                                user_preferences: Dict = None,
                                target_time: datetime = None) -> List[Dict]:
        if target_time is None:
            target_time = datetime.now()
        
        if user_preferences is None:
            user_preferences = {
                'temperature_preference': 'normal',
                'noise_tolerance': 'medium',
                'brightness_preference': 'medium',
                'equipment_needs': []
            }
        
        scored_workstations = []
        
        for ws in available_workstations:
            ws_id = ws['id']
            env_data = environment_data.get(ws_id, {})
            comfort_score = env_data.get('comfort_score', 50.0)
            
            preference_score = self._calculate_preference_score(env_data, user_preferences)
            
            peak_factor = self._calculate_peak_factor(target_time)
            
            equipment_score = self._calculate_equipment_score(ws, user_preferences.get('equipment_needs', []))
            
            final_score = (comfort_score * 0.4 + 
                          preference_score * 0.3 + 
                          peak_factor * 0.15 + 
                          equipment_score * 0.15)
            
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
        
        scored_workstations.sort(key=lambda x: x['scores']['final'], reverse=True)
        
        return scored_workstations

    def _calculate_preference_score(self, env_data: Dict, preferences: Dict) -> float:
        temp = env_data.get('temperature', 24.0)
        hum = env_data.get('humidity', 50.0)
        noise = env_data.get('noise_level', 40.0)
        brightness = env_data.get('brightness', 500.0)
        
        temp_pref = preferences.get('temperature_preference', 'normal')
        noise_tol = preferences.get('noise_tolerance', 'medium')
        bright_pref = preferences.get('brightness_preference', 'medium')
        
        temp_score = 1.0
        if temp_pref == 'cool':
            if 20.0 <= temp <= 23.0:
                temp_score = 1.0
            elif temp < 20.0:
                temp_score = max(0.5, 0.8 - (20.0 - temp) * 0.15)
            else:
                temp_score = max(0.5, 0.8 - (temp - 23.0) * 0.15)
        elif temp_pref == 'warm':
            if 24.0 <= temp <= 27.0:
                temp_score = 1.0
            elif temp < 24.0:
                temp_score = max(0.5, 0.8 - (24.0 - temp) * 0.15)
            else:
                temp_score = max(0.5, 0.8 - (temp - 27.0) * 0.15)
        else:
            if 22.0 <= temp <= 25.0:
                temp_score = 1.0
            else:
                temp_score = max(0.5, 0.8 - abs(temp - 23.5) * 0.1)
        
        noise_score = 1.0
        if noise_tol == 'low':
            if noise <= 30.0:
                noise_score = 1.0
            elif noise <= 40.0:
                noise_score = 0.8 - (noise - 30.0) * 0.03
            else:
                noise_score = max(0.3, 0.5 - (noise - 40.0) * 0.02)
        elif noise_tol == 'high':
            if noise <= 55.0:
                noise_score = 1.0
            elif noise <= 65.0:
                noise_score = 0.9 - (noise - 55.0) * 0.01
            else:
                noise_score = max(0.5, 0.8 - (noise - 65.0) * 0.03)
        else:
            if noise <= 40.0:
                noise_score = 1.0
            elif noise <= 55.0:
                noise_score = 0.9 - (noise - 40.0) * 0.0067
            else:
                noise_score = max(0.4, 0.8 - (noise - 55.0) * 0.04)
        
        bright_score = 1.0
        if bright_pref == 'dark':
            if 100.0 <= brightness <= 400.0:
                bright_score = 1.0
            else:
                bright_score = max(0.5, 0.8 - abs(brightness - 250.0) * 0.001)
        elif bright_pref == 'bright':
            if 500.0 <= brightness <= 900.0:
                bright_score = 1.0
            else:
                bright_score = max(0.5, 0.8 - abs(brightness - 700.0) * 0.001)
        else:
            if 300.0 <= brightness <= 600.0:
                bright_score = 1.0
            else:
                bright_score = max(0.5, 0.8 - abs(brightness - 450.0) * 0.001)
        
        total_score = (temp_score * 0.4 + noise_score * 0.35 + bright_score * 0.25)
        
        return round(total_score * 100, 1)

    def _calculate_peak_factor(self, target_time: datetime) -> float:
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

    def _calculate_equipment_score(self, workstation: Dict, equipment_needs: List[str]) -> float:
        if not equipment_needs:
            return 100.0
        
        score = 100.0
        equipment_map = {
            'monitor': 'has_monitor',
            'keyboard': 'has_keyboard',
            'mouse': 'has_mouse'
        }
        
        for need in equipment_needs:
            db_field = equipment_map.get(need)
            if db_field and not workstation.get(db_field, 0):
                score -= 33.0
        
        return max(0.0, score)

    def get_recommendation_summary(self, recommendations: List[Dict]) -> Dict:
        if not recommendations:
            return {
                'best_choice': None,
                'alternatives': [],
                'total_available': 0
            }
        
        best = recommendations[0] if recommendations else None
        alternatives = recommendations[1:5] if len(recommendations) > 1 else []
        
        return {
            'best_choice': best,
            'alternatives': alternatives,
            'total_available': len(recommendations)
        }

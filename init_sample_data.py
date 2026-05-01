import random
from datetime import datetime, timedelta, date
from database import DatabaseManager


def generate_sample_usage_data():
    db = DatabaseManager()
    
    workstations = db.get_all_workstations()
    users = db.get_all_users()
    
    ws_ids = [ws['id'] for ws in workstations]
    user_ids = [user['id'] for user in users]
    
    days_to_generate = 30
    end_date = date.today()
    start_date = end_date - timedelta(days=days_to_generate)
    
    current_date = start_date
    while current_date <= end_date:
        day_of_week = current_date.weekday()
        
        if day_of_week < 5:
            usage_pattern = {
                9: 0.9, 10: 0.95, 11: 0.9,
                12: 0.4, 13: 0.3,
                14: 0.85, 15: 0.9, 16: 0.85, 17: 0.6,
                18: 0.2
            }
            
            for hour, probability in usage_pattern.items():
                num_users = int(len(ws_ids) * probability * random.uniform(0.7, 1.0))
                selected_ws = random.sample(ws_ids, min(num_users, len(ws_ids)))
                
                for ws_id in selected_ws:
                    user_id = random.choice(user_ids)
                    duration = random.randint(30, 120)
                    
                    db.add_usage_history(
                        ws_id, user_id, current_date, hour, duration
                    )
        else:
            weekend_usage = {
                10: 0.2, 11: 0.3, 12: 0.25,
                14: 0.2, 15: 0.15
            }
            
            for hour, probability in weekend_usage.items():
                num_users = int(len(ws_ids) * probability * random.uniform(0.5, 1.0))
                selected_ws = random.sample(ws_ids, min(num_users, len(ws_ids)))
                
                for ws_id in selected_ws:
                    user_id = random.choice(user_ids)
                    duration = random.randint(30, 90)
                    
                    db.add_usage_history(
                        ws_id, user_id, current_date, hour, duration
                    )
        
        current_date += timedelta(days=1)
    
    print(f"已生成 {days_to_generate} 天的使用历史数据")
    print("数据初始化完成！")


if __name__ == '__main__':
    generate_sample_usage_data()

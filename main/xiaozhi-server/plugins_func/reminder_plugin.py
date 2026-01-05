"""
语音提醒插件 - 支持倒计时、定时、重复提醒
"""
import json
import asyncio
from datetime import datetime, timedelta
from typing import Dict, List, Optional
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.jobstores.memory import MemoryJobStore
from apscheduler.jobstores.sqlalchemy import SQLAlchemyJobStore
import pytz

class ReminderManager:
    """提醒任务管理器"""
    
    def __init__(self, config, device_manager):
        self.config = config
        self.device_manager = device_manager
        
        # 初始化调度器（支持内存和数据库持久化）
        jobstores = {
            'default': MemoryJobStore()
        }
        
        # 如果有数据库配置，使用数据库存储（推荐）
        db_url = config.get('reminder', {}).get('database_url')
        if db_url:
            jobstores['default'] = SQLAlchemyJobStore(url=db_url)
        
        self.scheduler = AsyncIOScheduler(jobstores=jobstores)
        self.scheduler.start()
        
        # 加载已存在的提醒任务
        self._load_existing_reminders()
    
    def _load_existing_reminders(self):
        """启动时加载已存在的提醒"""
        # 从数据库或文件加载未完成的提醒
        pass
    
    async def create_reminder(self, device_id: str, delay_seconds: int, 
                              message: str, user_id: str = None) -> str:
        """
        创建倒计时提醒
        
        Args:
            device_id: 设备ID
            delay_seconds: 延迟秒数（如300秒=5分钟）
            message: 提醒内容
            user_id: 用户ID（用于多用户场景）
            
        Returns:
            reminder_id: 提醒任务ID
        """
        reminder_id = f"reminder_{device_id}_{int(datetime.now().timestamp())}"
        
        # 计算触发时间
        trigger_time = datetime.now(pytz.UTC) + timedelta(seconds=delay_seconds)
        
        # 创建调度任务
        self.scheduler.add_job(
            func=self._trigger_reminder,
            trigger='date',
            run_date=trigger_time,
            id=reminder_id,
            args=[device_id, message, user_id],
            replace_existing=True
        )
        
        # 保存到数据库（如果需要持久化）
        await self._save_reminder(reminder_id, device_id, trigger_time, message, user_id)
        
        return reminder_id
    
    async def create_schedule_reminder(self, device_id: str, hour: int, minute: int,
                                      message: str, repeat: int = 0, 
                                      interval: int = 0, user_id: str = None) -> str:
        """
        创建定时提醒（支持重复）
        
        Args:
            hour: 小时 (0-23)
            minute: 分钟 (0-59)
            repeat: 重复次数 (0=不重复, >0=重复次数)
            interval: 间隔秒数（重复时有效）
        """
        reminder_id = f"reminder_{device_id}_{int(datetime.now().timestamp())}"
        
        # 计算今天指定的时分
        now = datetime.now(pytz.UTC)
        target_time = now.replace(hour=hour, minute=minute, second=0)
        
        # 如果目标时间已过，设置为明天
        if target_time <= now:
            target_time += timedelta(days=1)
        
        # 创建调度任务
        self.scheduler.add_job(
            func=self._trigger_schedule_reminder,
            trigger='date',
            run_date=target_time,
            id=reminder_id,
            args=[device_id, message, repeat, interval, user_id],
            replace_existing=True
        )
        
        await self._save_reminder(reminder_id, device_id, target_time, message, user_id)
        
        return reminder_id
    
    async def _trigger_reminder(self, device_id: str, message: str, user_id: str = None):
        """触发提醒（倒计时）"""
        print(f"[Reminder] 触发提醒: device={device_id}, message={message}")
        
        # 发送到设备
        await self._send_reminder_to_device(device_id, message)
        
        # 从数据库删除已完成的一次性提醒
        await self._delete_reminder_by_id(device_id, message, one_time=True)
    
    async def _trigger_schedule_reminder(self, device_id: str, message: str, 
                                         repeat: int, interval: int, user_id: str = None):
        """触发定时提醒（支持重复）"""
        print(f"[Schedule Reminder] 触发定时提醒: device={device_id}, message={message}, repeat={repeat}")
        
        # 发送到设备
        await self._send_reminder_to_device(device_id, message)
        
        # 处理重复逻辑
        if repeat > 0:
            repeat -= 1
            if repeat > 0:
                # 创建下一次提醒
                next_trigger = datetime.now(pytz.UTC) + timedelta(seconds=interval)
                reminder_id = f"reminder_{device_id}_{int(next_trigger.timestamp())}"
                
                self.scheduler.add_job(
                    func=self._trigger_schedule_reminder,
                    trigger='date',
                    run_date=next_trigger,
                    id=reminder_id,
                    args=[device_id, message, repeat, interval, user_id],
                    replace_existing=True
                )
                
                await self._save_reminder(reminder_id, device_id, next_trigger, message, user_id)
    
    async def _send_reminder_to_device(self, device_id: str, message: str):
        """通过MQTT/WebSocket向设备发送提醒"""
        # 构建提醒消息
        reminder_msg = {
            "type": "reminder_trigger",
            "reminder_id": f"reminder_{device_id}_{int(datetime.now().timestamp())}",
            "tts_text": f"时间到了，{message}",
            "message": message,
            "timestamp": datetime.now().isoformat()
        }
        
        # 通过设备管理器发送
        await self.device_manager.send_to_device(device_id, reminder_msg)
        
        # 可选：同时记录到数据库
        await self._save_reminder_log(device_id, message)
    
    async def delete_reminder(self, reminder_id: str):
        """删除提醒任务"""
        self.scheduler.remove_job(reminder_id)
        await self._delete_reminder_by_id(reminder_id)
    
    async def list_reminders(self, device_id: str) -> List[Dict]:
        """列出设备的所有提醒"""
        # 从数据库查询
        pass
    
    # 数据库操作函数（略）
    async def _save_reminder(self, *args, **kwargs): pass
    async def _delete_reminder_by_id(self, *args, **kwargs): pass
    async def _save_reminder_log(self, *args, **kwargs): pass


# 插件函数 - 供LLM调用
async def create_reminder_function(delay_seconds: int, message: str, 
                                   device_id: str, user_id: str = None) -> Dict:
    """
    创建倒计时提醒（函数调用接口）
    
    Args:
        delay_seconds: 延迟秒数
        message: 提醒内容
        device_id: 设备ID
        user_id: 用户ID
    """
    reminder_manager = ReminderManager.get_instance()
    
    try:
        reminder_id = await reminder_manager.create_reminder(
            device_id=device_id,
            delay_seconds=delay_seconds,
            message=message,
            user_id=user_id
        )
        
        return {
            "status": "success",
            "reminder_id": reminder_id,
            "message": f"好的，{int(delay_seconds/60)}分钟后我会提醒您：{message}"
        }
    except Exception as e:
        return {
            "status": "error",
            "message": f"创建提醒失败: {str(e)}"
        }


async def create_schedule_reminder_function(hour: int, minute: int, message: str,
                                           repeat: int = 0, interval: int = 0,
                                           device_id: str = None, user_id: str = None) -> Dict:
    """
    创建定时提醒（函数调用接口）
    """
    reminder_manager = ReminderManager.get_instance()
    
    try:
        reminder_id = await reminder_manager.create_schedule_reminder(
            device_id=device_id,
            hour=hour,
            minute=minute,
            message=message,
            repeat=repeat,
            interval=interval,
            user_id=user_id
        )
        
        return {
            "status": "success",
            "reminder_id": reminder_id,
            "message": f"好的，我会在{hour}点{minute}分提醒您：{message}"
        }
    except Exception as e:
        return {
            "status": "error",
            "message": f"创建定时提醒失败: {str(e)}"
        }
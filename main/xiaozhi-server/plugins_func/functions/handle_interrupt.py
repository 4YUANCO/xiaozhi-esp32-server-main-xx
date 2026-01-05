"""
语音打断处理插件
当用户说出打断关键词时，中断当前TTS播放
"""

from plugins_func.register import Action, ActionResponse
from config.logger import setup_logging

TAG = __name__
logger = setup_logging()

# 打断关键词列表（从配置读取）
INTERRUPT_KEYWORDS = [
    "退下", "结束", "停止", "闭嘴", "别说了",
    "停", "别讲了", "安静", "别吵"
]

async def handle_interrupt(text: str, device_id: str = None) -> dict:
    """
    检测并处理打断命令
    
    Args:
        text: 用户语音识别的文本
        device_id: 设备ID（可选）
        
    Returns:
        dict: 打断结果
    """
    if not text or not text.strip():
        return {"status": "no_interrupt", "message": "空文本"}
    
    # 检查是否包含打断关键词
    text_lower = text.lower().strip()
    for keyword in INTERRUPT_KEYWORDS:
        if keyword in text_lower:
            logger.bind(tag=TAG).info(f"🚨 检测到打断关键词: '{keyword}' in '{text}'")
            
            # 设置打断状态（通过全局状态管理）
            set_interrupt_event(device_id)
            
            return {
                "status": "interrupted",
                "keyword": keyword,
                "message": "打断命令已触发"
            }
    
    return {"status": "no_interrupt", "message": "未检测到打断关键词"}


def set_interrupt_event(device_id: str):
    """设置打断事件标志"""
    # 这里可以实现更复杂的状态管理
    # 当前通过ConnectionHandler的client_abort标志实现
    pass


def clear_interrupt_event(device_id: str):
    """清除打断事件标志"""
    pass


async def main(text: str, conn=None) -> ActionResponse:
    """
    插件主入口
    
    Args:
        text: 用户输入文本
        conn: 连接对象（包含device_id等信息）
        
    Returns:
        ActionResponse: 动作响应
    """
    if conn and hasattr(conn, 'device_id'):
        device_id = conn.device_id
    else:
        device_id = None
    
    result = await handle_interrupt(text, device_id)
    
    if result["status"] == "interrupted":
        return ActionResponse(
            action=Action.RESPONSE,
            response="好的，我退下了～",
            result="打断成功"
        )
    
    return ActionResponse(
        action=Action.NOTFOUND,
        response=None,
        result="未检测到打断"
    )
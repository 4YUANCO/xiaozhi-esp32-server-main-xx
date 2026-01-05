import time
import numpy as np
import torch
import opuslib_next
import gc
from config.logger import setup_logging
from core.providers.vad.base import VADProviderBase
import os

TAG = __name__
logger = setup_logging()


class VADProvider(VADProviderBase):
    def __init__(self, config):
        logger.bind(tag=TAG).info("SileroVAD", config)
        # self.model, _ = torch.hub.load(
        #     repo_or_dir=config["model_dir"],
        #     source="local",
        #     model="silero_vad",
        #     force_reload=False,
        # )
        # 1. 获取模型目录（支持相对和绝对路径） 
        model_dir = config["model_dir"]
        logger.bind(tag=TAG).info(f"原始模型路径: {model_dir}")

        # 2. 如果是相对路径，转换为绝对路径
        if not os.path.isabs(model_dir):
            # 获取当前文件所在目录: core/providers/vad/
            current_dir = os.path.dirname(os.path.abspath(__file__))
            # 计算项目根目录: xiaozhi-server/ （向上3级）
            project_root = os.path.dirname(os.path.dirname(os.path.dirname(current_dir)))
            # 构建完整的绝对路径
            model_dir = os.path.join(project_root, model_dir)
            logger.bind(tag=TAG).info(f"转换后的绝对路径: {model_dir}")

        # 3. 统一路径分隔符为系统标准（Windows用\）
        model_dir = os.path.normpath(model_dir)
        logger.bind(tag=TAG).info(f"标准化路径: {model_dir}")

        # 4. 验证路径是否存在
        if not os.path.exists(model_dir):
            logger.bind(tag=TAG).error(f"模型目录不存在: {model_dir}")
            raise FileNotFoundError(f"模型目录不存在: {model_dir}")

        # 5. 加载模型
        self.model, _ = torch.hub.load(
            repo_or_dir=model_dir,
            source="local",
            model="silero_vad",
            force_reload=False,
        )

        self.decoder = opuslib_next.Decoder(16000, 1)

        # 处理空字符串的情况
        threshold = config.get("threshold", "0.5")
        threshold_low = config.get("threshold_low", "0.2")
        min_silence_duration_ms = config.get("min_silence_duration_ms", "1000")

        self.vad_threshold = float(threshold) if threshold else 0.5
        self.vad_threshold_low = float(threshold_low) if threshold_low else 0.2

        self.silence_threshold_ms = (
            int(min_silence_duration_ms) if min_silence_duration_ms else 1000
        )

        # 至少要多少帧才算有语音
        self.frame_window_threshold = 3

    def __del__(self):
        if hasattr(self, 'decoder') and self.decoder is not None:
            try:
                del self.decoder
            except Exception:
                pass

    def is_vad(self, conn, opus_packet):
        try:
            pcm_frame = self.decoder.decode(opus_packet, 960)
            conn.client_audio_buffer.extend(pcm_frame)  # 将新数据加入缓冲区

            # 处理缓冲区中的完整帧（每次处理512采样点）
            client_have_voice = False
            while len(conn.client_audio_buffer) >= 512 * 2:
                # 提取前512个采样点（1024字节）
                chunk = conn.client_audio_buffer[: 512 * 2]
                conn.client_audio_buffer = conn.client_audio_buffer[512 * 2 :]

                # 转换为模型需要的张量格式
                audio_int16 = np.frombuffer(chunk, dtype=np.int16)
                audio_float32 = audio_int16.astype(np.float32) / 32768.0
                audio_tensor = torch.from_numpy(audio_float32)

                # 检测语音活动
                with torch.no_grad():
                    speech_prob = self.model(audio_tensor, 16000).item()

                # 双阈值判断
                if speech_prob >= self.vad_threshold:
                    is_voice = True
                elif speech_prob <= self.vad_threshold_low:
                    is_voice = False
                else:
                    is_voice = conn.last_is_voice

                # 声音没低于最低值则延续前一个状态，判断为有声音
                conn.last_is_voice = is_voice

                # 更新滑动窗口
                conn.client_voice_window.append(is_voice)
                client_have_voice = (
                    conn.client_voice_window.count(True) >= self.frame_window_threshold
                )

                # 如果之前有声音，但本次没有声音，且与上次有声音的时间差已经超过了静默阈值，则认为已经说完一句话
                if conn.client_have_voice and not client_have_voice:
                    stop_duration = time.time() * 1000 - conn.last_activity_time
                    if stop_duration >= self.silence_threshold_ms:
                        conn.client_voice_stop = True
                if client_have_voice:
                    conn.client_have_voice = True
                    conn.last_activity_time = time.time() * 1000

            return client_have_voice
        except opuslib_next.OpusError as e:
            logger.bind(tag=TAG).info(f"解码错误: {e}")
        except Exception as e:
            logger.bind(tag=TAG).error(f"Error processing audio packet: {e}")

import os
import time
from lang_manager import LangManager
from ocr_core.ocr_module import OCRModule
from config.config_manager import ConfigManager
from PIL import Image

# 延迟补偿常量，用于弥补时间偏差（秒）
DELAY_COMPENSATION = 0.2


class TextExtractor:
    """文本提取器，负责处理OCR识别后的文本

    该类负责接收OCR模块识别的文本，进行过滤、分段和后处理，
    提取有价值的信息，并收集处理过程中的统计数据和调试信息。
    """

    def __init__(self):
        """
        初始化文本提取器

        属性初始化:
            start_markers: 开始记录文本的标记列表
            stop_markers: 停止记录文本的标记列表
            start_markers_regex: 开始记录文本的正则表达式标记列表
            stop_markers_regex: 停止记录文本的正则表达式标记列表
            output: 存储处理后的文本输出
            success_count: 成功处理的图片数量
            error_count: 处理失败的图片数量
            suspected_dash_files: 疑似包含破折号问题的文件列表
            ocr_debug_info: 存储OCR调试信息
        """
        import re
        
        # 从配置获取标记并确保正确解析为列表
        start_markers_config = ConfigManager.get('START_MARKERS', '')
        stop_markers_config = ConfigManager.get('STOP_MARKERS', '')
        
        # 获取匹配模式配置
        self.start_marker_mode = ConfigManager.get('START_MARKER_MODE', 'both')
        self.stop_marker_mode = ConfigManager.get('STOP_MARKER_MODE', 'exact')
        
        # 处理开始标记
        if isinstance(start_markers_config, str):
            self.start_markers = [marker.strip() for marker in start_markers_config.split(',') if marker.strip()]
        else:
            self.start_markers = list(start_markers_config)
        
        # 处理停止标记
        if isinstance(stop_markers_config, str):
            self.stop_markers = [marker.strip() for marker in stop_markers_config.split(',') if marker.strip()]
        else:
            self.stop_markers = list(stop_markers_config)
        
        # 初始化正则表达式标记列表
        self.start_markers_regex = []
        self.stop_markers_regex = []
        
        # 提取并编译正则表达式标记（格式: /regex/）
        # 处理开始正则表达式标记
        self.start_markers = [marker for marker in self.start_markers]
        self.start_markers_regex = []
        for marker in self.start_markers[:]:
            if marker.startswith('/') and marker.endswith('/') and len(marker) > 2:
                # 提取正则表达式内容
                regex_str = marker[1:-1]
                try:
                    self.start_markers_regex.append(re.compile(regex_str))
                    self.start_markers.remove(marker)
                except re.error:
                    print(LangManager.get_lang('invalid_regex').format(marker))
        
        # 处理停止正则表达式标记
        self.stop_markers_regex = []
        for marker in self.stop_markers[:]:
            if marker.startswith('/') and marker.endswith('/') and len(marker) > 2:
                # 提取正则表达式内容
                regex_str = marker[1:-1]
                try:
                    self.stop_markers_regex.append(re.compile(regex_str))
                    self.stop_markers.remove(marker)
                except re.error:
                    print(LangManager.get_lang('invalid_regex').format(marker))
        
        self.output = []
        self.success_count = 0
        self.error_count = 0
        self.suspected_dash_files = []
        self.ocr_debug_info = []

    def process_text(self, file_name, text):
        """
        处理单张图片的OCR文本

        参数:
            file_name: 图片文件名
            text: OCR识别的文本

        返回:
            str: 处理后的文本，如果处理失败则返回None

        该方法执行以下操作:
        1. 检查文本是否为空
        2. 收集OCR调试信息
        3. 根据开始和停止标记过滤文本
        4. 检测疑似破折号问题
        5. 更新处理统计信息
        """
        if not text:
            error_msg = LangManager.get_lang('ocr_recognition_failed')
            print(error_msg)
            self.output.append(f'{error_msg}\n')
            self.error_count += 1
            return None

        # 获取配置
        use_custom_font = ConfigManager.get('USE_CUSTOM_FONT', False)
        output_ocr_debug = ConfigManager.get('OUTPUT_OCR_DEBUG', False)

        # 收集OCR调试信息
        if output_ocr_debug:
            # 获取OCR模块单例实例
            ocr_module = OCRModule.get_instance()
            debug_entry = ocr_module.get_recognition_debug_info()
            if debug_entry:
                self.ocr_debug_info.append(debug_entry + '\n')

        # 分析文本内容
        start_recording = False
        filtered_text = []
        lines = text.split('\n')
        current_paragraph = []

        for line in lines:
            # 打印行内容
            print(LangManager.get_lang('image_line_content').format(file_name, line))

            # 检查是否到达新的开始记录点
            # 使用strip()确保去除空白字符后再进行匹配
            stripped_line = line.strip()
            if not start_recording:
                matched_marker = None
                
                # 根据开始标记模式进行匹配
                if self.start_marker_mode in ['exact', 'both'] and self.start_markers:
                    # 尝试精确匹配普通标记
                    matched_marker = next((marker for marker in self.start_markers if marker == stripped_line), None)
                
                if not matched_marker and self.start_marker_mode in ['regex', 'both'] and self.start_markers_regex:
                    # 尝试正则表达式匹配
                    for regex in self.start_markers_regex:
                        if regex.match(stripped_line):
                            matched_marker = stripped_line  # 使用匹配的行作为标记显示
                            break
                
                if matched_marker:
                    start_recording = True
                    print(LangManager.get_lang('start_recording_text').format(matched_marker, file_name))
                    current_paragraph = []  # 重置当前段落
                    continue  # 不记录开始标记本身

            # 检查是否到达停止记录点
            if start_recording:
                stripped_line = line.strip()
                matched_stop = False
                
                # 根据停止标记模式进行匹配
                if self.stop_marker_mode in ['exact', 'both'] and self.stop_markers:
                    # 尝试精确匹配普通标记
                    matched_stop = stripped_line in self.stop_markers
                
                if not matched_stop and self.stop_marker_mode in ['regex', 'both'] and self.stop_markers_regex:
                    # 尝试正则表达式匹配
                    for regex in self.stop_markers_regex:
                        if regex.match(stripped_line):
                            matched_stop = True
                            break
                
                if matched_stop:
                    start_recording = False  # 重置以便下一次检测
                    print(LangManager.get_lang('stop_recording_text').format(line, file_name))
                    # 将当前段落添加到过滤文本中（如果不为空且不重复）
                    paragraph_text = ''.join(current_paragraph)
                    if paragraph_text and paragraph_text not in filtered_text:
                        filtered_text.append(paragraph_text)
                else:
                    current_paragraph.append(line)

        # 确保最后一个段落被添加（如果没有遇到停止标记且不为空且不重复）
        paragraph_text = ''.join(current_paragraph)
        if paragraph_text and paragraph_text not in filtered_text:
            filtered_text.append(paragraph_text)

        # 将过滤后的文本块连接
        processed_text = '\n'.join(filtered_text)  # 使用换行符分隔不同段落

        # 去除首尾空白
        processed_text = processed_text.strip()

        # 文本后处理：检测疑似破折号的情况
        if not use_custom_font and '一一' in processed_text:
            print(LangManager.get_lang('suspected_dash_detected').format(file_name))
            self.suspected_dash_files.append(file_name)

        self.output.append(f'{processed_text}\n')  # 不同图片的内容输出到不同行
        self.success_count += 1
        print(LangManager.get_lang('process_success').format(file_name))

        return processed_text

    def process_image(self, file_path):
        """
        处理单个图片路径，执行OCR识别和文本处理

        参数:
            file_path: 图片文件路径

        返回:
            dict: 包含处理结果或错误信息的字典
                - 如果成功: {'text': 处理后的文本}
                - 如果失败: {'error': 错误信息}

        该方法执行以下操作:
        1. 检查图片尺寸是否符合要求
        2. 获取OCR模块单例
        3. 使用OCR模块识别文本
        4. 添加延迟以避免API QPS限制
        5. 调用process_text处理识别的文本
        6. 捕获并处理可能的异常
        """
        try:
            # 检查图片尺寸
            with Image.open(file_path) as img:
                width, height = img.size
                
            # 获取OCR模块单例
            ocr_module = OCRModule.get_instance()
            
            # 检查图片尺寸是否超过OCR模块的最大支持尺寸
            max_width = ocr_module.get_max_width()
            max_height = ocr_module.get_max_height()
            
            if width > max_width or height > max_height:
                error_msg = LangManager.get_lang('image_size_exceeded').format(
                    file_path, width, height, max_width, max_height
                )
                print(error_msg)
                self.output.append(f'{error_msg}\n')
                self.error_count += 1
                return {'error': error_msg}
            
            # 使用OCR模块识别文本
            text = ocr_module.recognize_text(file_path)
            
            # 智能延迟机制：确保两次请求间隔至少为指定延迟时间
            delay = ocr_module.get_api_delay()
            current_time = time.time()
            
            # 计算自上次请求以来的时间差
            if hasattr(self, 'last_request_time'):
                elapsed = current_time - self.last_request_time
                # 计算基础等待时间，并添加延迟补偿
                base_wait_time = max(0, delay - elapsed)
                wait_time = base_wait_time + DELAY_COMPENSATION
                # 应用延迟补偿，确保每次请求都有额外的补偿时间
            else:
                wait_time = delay + DELAY_COMPENSATION  # 首次请求时也添加延迟补偿
            
            # 更新最后请求时间
            self.last_request_time = current_time + wait_time
            
            if wait_time > 0:
                print(LangManager.get_lang('ocr_module_delay_info').format(delay, wait_time))
                time.sleep(wait_time)
            else:
                print(LangManager.get_lang('ocr_module_no_delay_needed'))
            
            # 处理识别的文本
            file_name = os.path.basename(file_path)
            processed_text = self.process_text(
                file_name=file_name,
                text=text
            )
            
            if processed_text:
                # 调试信息已存储在self.ocr_debug_info中，无需返回
                return {
                    'text': processed_text
                }
            else:
                error_msg = LangManager.get_lang('text_processing_failed').format(file_path)
                return {'error': error_msg}
        except Exception as e:
            error_msg = LangManager.get_lang('ocr_processing_failed').format(file_path, str(e))
            print(error_msg)
            self.output.append(f'{error_msg}\n')
            self.error_count += 1
            return {'error': error_msg}

    def get_statistics(self):
        """
        获取处理统计信息

        返回:
            dict: 包含以下统计数据的字典
                - success_count: 成功处理的图片数量
                - error_count: 处理失败的图片数量
                - suspected_dash_count: 疑似包含破折号问题的文件数量
        """
        return {
            'success_count': self.success_count,
            'error_count': self.error_count,
            'suspected_dash_count': len(self.suspected_dash_files)
        }
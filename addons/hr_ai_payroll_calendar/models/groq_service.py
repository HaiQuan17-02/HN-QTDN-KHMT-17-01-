# -*- coding: utf-8 -*-
"""
Dịch vụ gọi Groq API (chuẩn OpenAI chat completions).
API Key KHÔNG hard-code — lưu trong ir.config_parameter:
    groq_api_key   : API key lấy từ https://console.groq.com
    groq_model     : tên model (mặc định llama-3.3-70b-versatile)
Nếu thiếu key hoặc gọi API lỗi → trả về None để caller dùng fallback.
"""
import logging

from odoo import api, models

_logger = logging.getLogger(__name__)

GROQ_API_URL = 'https://api.groq.com/openai/v1/chat/completions'
DEFAULT_GROQ_MODEL = 'llama-3.3-70b-versatile'
TIMEOUT_SECONDS = 20


class GroqApiService(models.AbstractModel):
    _name = 'groq.api.service'
    _description = 'Dịch vụ Groq API cho Chatbot'

    @api.model
    def ask(self, question, context_text, system_prompt=None):
        """
        Gửi câu hỏi + ngữ cảnh (nội quy công ty) lên Groq API.

        Trả về: chuỗi câu trả lời, hoặc None nếu không có key / lỗi API
        (caller phải tự xử lý fallback — không bao giờ raise).
        """
        ICP = self.env['ir.config_parameter'].sudo()
        api_key = (ICP.get_param('groq_api_key') or '').strip()
        if not api_key:
            _logger.info('[Groq] Chưa cấu hình groq_api_key — dùng câu trả lời fallback.')
            return None

        model_name = (ICP.get_param('groq_model') or '').strip() or DEFAULT_GROQ_MODEL

        # System prompt: ép chatbot CHỈ trả lời dựa trên nội quy, không bịa thông tin
        if not system_prompt:
            system_prompt = (
                'Bạn là trợ lý nhân sự của công ty, trả lời bằng tiếng Việt, '
                'ngắn gọn, rõ ràng, thành đoạn văn dễ đọc. '
                'CHỈ được trả lời dựa trên các nội quy công ty được cung cấp dưới đây. '
                'Nếu câu hỏi không có trong nội quy, hãy trả lời: '
                '"Xin lỗi, nội dung này chưa có trong nội quy công ty. '
                'Vui lòng liên hệ bộ phận Nhân sự để được hỗ trợ." '
                'Tuyệt đối không tự bịa thông tin.\n\n'
                '=== NỘI QUY CÔNG TY ===\n%s' % (context_text or 'Chưa có nội quy.')
            )

        try:
            import requests
            response = requests.post(
                GROQ_API_URL,
                headers={
                    'Authorization': 'Bearer %s' % api_key,
                    'Content-Type': 'application/json',
                },
                json={
                    'model': model_name,
                    'messages': [
                        {'role': 'system', 'content': system_prompt},
                        {'role': 'user', 'content': question},
                    ],
                    'temperature': 0.2,   # thấp để bám sát nội quy, hạn chế bịa
                    'max_tokens': 1024,
                },
                timeout=TIMEOUT_SECONDS,
            )
            data = response.json()
            if response.status_code == 200 and data.get('choices'):
                answer = data['choices'][0]['message']['content'].strip()
                _logger.info('[Groq] Trả lời thành công (model=%s).', model_name)
                return answer
            _logger.warning('[Groq] API trả lỗi %s: %s', response.status_code, data)
            return None
        except Exception as exc:  # noqa: BLE001 — mọi lỗi đều fallback, không crash
            _logger.warning('[Groq] Không gọi được API: %s', exc)
            return None

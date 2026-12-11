# -*- coding: utf-8 -*-
import logging

from odoo import api, models

_logger = logging.getLogger(__name__)

TELEGRAM_API_URL = 'https://api.telegram.org/bot{token}/sendMessage'
TIMEOUT_SECONDS = 15


class TelegramService(models.AbstractModel):
    """
    Dịch vụ gửi tin nhắn Telegram Bot API.
    Truy cập qua: self.env['telegram.service']
    """
    _name = 'telegram.service'
    _description = 'Dịch vụ Telegram Bot API'

    @api.model
    def _get_config(self):
        """Lấy cấu hình Telegram từ ir.config_parameter (không hardcode).
        Đọc tham số tên mới trước, fallback về tên cũ (payroll.*) nếu chưa có."""
        ICP = self.env['ir.config_parameter'].sudo()

        def _param(key, legacy_key, default=''):
            value = (ICP.get_param(key) or '').strip()
            if not value:
                value = (ICP.get_param(legacy_key) or '').strip()
            return value or default

        return {
            'token': _param('telegram_bot_token', 'payroll.telegram_bot_token'),
            'default_chat_id': _param('telegram_chat_id', 'payroll.telegram_default_chat_id'),
            'auto_send': _param('telegram_enabled', 'payroll.telegram_tu_dong_gui', 'False').lower() in ('true', '1', 'yes'),
        }

    @api.model
    def _send_message(self, token, chat_id, text, parse_mode='HTML'):
        """
        Gọi Telegram Bot API sendMessage.

        Input:
            token    (str) – Bot Token lấy từ ir.config_parameter
            chat_id  (str) – Chat ID người nhận (nhân viên hoặc HR mặc định)
            text     (str) – Nội dung tin nhắn (được sinh từ dữ liệu phiếu lương thật)
            parse_mode (str) – HTML hoặc Markdown

        Output:
            dict với keys:
                ok      (bool)  – True nếu gửi thành công
                result  (dict)  – JSON response từ Telegram API
                error   (str)   – Mô tả lỗi nếu thất bại
        """
        try:
            import requests as _requests
        except ImportError:
            return {'ok': False, 'error': 'Thư viện requests chưa được cài đặt.'}

        if not token:
            return {'ok': False, 'error': 'Chưa cấu hình Telegram Bot Token. Vào Cài đặt → Telegram để nhập token.'}
        if not chat_id:
            return {'ok': False, 'error': 'Chưa có Chat ID người nhận. Nhập Telegram Chat ID cho nhân viên hoặc cấu hình HR Chat ID mặc định.'}
        if not text:
            return {'ok': False, 'error': 'Nội dung thông báo trống.'}

        url = TELEGRAM_API_URL.format(token=token)
        payload = {
            'chat_id': chat_id,
            'text': text,
            'parse_mode': parse_mode,
        }

        try:
            response = _requests.post(url, json=payload, timeout=TIMEOUT_SECONDS)
            data = response.json()
            if data.get('ok'):
                _logger.info('[Telegram] Gửi thành công → chat_id=%s', chat_id)
                return {'ok': True, 'result': data}
            else:
                error_desc = data.get('description', 'Lỗi không xác định từ Telegram API.')
                _logger.warning('[Telegram] API trả lỗi: %s', error_desc)
                return {'ok': False, 'error': error_desc, 'result': data}

        except _requests.exceptions.Timeout:
            msg = 'Kết nối Telegram API bị timeout sau %s giây.' % TIMEOUT_SECONDS
            _logger.error('[Telegram] %s', msg)
            return {'ok': False, 'error': msg}

        except _requests.exceptions.ConnectionError as exc:
            msg = 'Không thể kết nối Telegram API. Kiểm tra kết nối mạng. Chi tiết: %s' % exc
            _logger.error('[Telegram] %s', msg)
            return {'ok': False, 'error': msg}

        except Exception as exc:
            msg = 'Lỗi không xác định khi gọi Telegram API: %s' % exc
            _logger.error('[Telegram] %s', msg)
            return {'ok': False, 'error': msg}

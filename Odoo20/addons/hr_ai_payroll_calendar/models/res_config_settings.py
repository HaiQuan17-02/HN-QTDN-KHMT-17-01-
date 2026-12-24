# -*- coding: utf-8 -*-
"""Bổ sung cấu hình: Groq API + bật/tắt thông báo lịch họp và bảng lương.
Các cấu hình Email HR / bật tắt Email dùng chung với module cham_cong_tinh_luong
(notification_hr_email, email_notification_enabled)."""
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    # --- Groq API cho Chatbot nội quy ---
    groq_api_key = fields.Char(
        string='Groq API Key',
        help='API Key lấy từ https://console.groq.com — lưu vào ir.config_parameter: groq_api_key. '
             'Bỏ trống thì chatbot trả lời fallback từ dữ liệu nội quy.',
        config_parameter='groq_api_key',
    )
    groq_model = fields.Char(
        string='Groq Model',
        help='Tên model Groq, mặc định: llama-3.3-70b-versatile',
        config_parameter='groq_model',
    )

    # --- Bật/tắt từng loại thông báo email ---
    meeting_notification_enabled = fields.Boolean(
        string='Gửi email thông báo lịch họp',
        help='Khi xác nhận lịch họp sẽ gửi email cho người tham dự.',
        config_parameter='meeting_notification_enabled',
    )
    payroll_notification_enabled = fields.Boolean(
        string='Gửi email thông báo bảng lương',
        help='Khi xác nhận bảng lương tháng sẽ gửi email cho nhân viên.',
        config_parameter='payroll_notification_enabled',
    )

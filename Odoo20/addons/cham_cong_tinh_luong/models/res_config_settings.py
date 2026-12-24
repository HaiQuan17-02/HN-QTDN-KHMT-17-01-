# -*- coding: utf-8 -*-
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    # ------------------------------------------------------------------
    # Telegram
    # ------------------------------------------------------------------
    telegram_enabled = fields.Boolean(
        string='Bật thông báo Telegram',
        help=(
            'Nếu bật, hệ thống tự động gửi cảnh báo chấm công và thông báo bảng lương qua Telegram Bot.\n'
            'Được lưu vào ir.config_parameter: telegram_enabled'
        ),
        config_parameter='telegram_enabled',
    )
    telegram_bot_token = fields.Char(
        string='Telegram Bot Token',
        help=(
            'Token của Telegram Bot để gửi thông báo.\n'
            'Lấy token từ @BotFather trên Telegram.\n'
            'Được lưu vào ir.config_parameter: telegram_bot_token'
        ),
        config_parameter='telegram_bot_token',
    )
    telegram_chat_id = fields.Char(
        string='Telegram Chat ID (HR/Admin)',
        help=(
            'Chat ID của HR/Admin nhận cảnh báo chấm công và thông báo bảng lương.\n'
            'Lấy Chat ID bằng cách nhắn tin cho @userinfobot hoặc @getidsbot.\n'
            'Được lưu vào ir.config_parameter: telegram_chat_id'
        ),
        config_parameter='telegram_chat_id',
    )

    # ------------------------------------------------------------------
    # Email
    # ------------------------------------------------------------------
    email_notification_enabled = fields.Boolean(
        string='Bật thông báo Email',
        help=(
            'Nếu bật, hệ thống tự động gửi cảnh báo chấm công và thông báo bảng lương qua Email.\n'
            'Cần cấu hình Outgoing Mail Server (Gmail SMTP) trước.\n'
            'Được lưu vào ir.config_parameter: email_notification_enabled'
        ),
        config_parameter='email_notification_enabled',
    )
    notification_hr_email = fields.Char(
        string='Email HR nhận cảnh báo',
        help=(
            'Địa chỉ email của HR/Admin nhận cảnh báo chấm công.\n'
            'Được lưu vào ir.config_parameter: notification_hr_email'
        ),
        config_parameter='notification_hr_email',
    )

    # ------------------------------------------------------------------
    # Chấm công
    # ------------------------------------------------------------------
    attendance_late_grace_minutes = fields.Integer(
        string='Số phút cho phép đi muộn',
        default=5,
        help=(
            'Vào muộn hơn giờ bắt đầu ca cộng số phút này thì bị tính là Đi muộn.\n'
            'Được lưu vào ir.config_parameter: attendance_late_grace_minutes'
        ),
        config_parameter='attendance_late_grace_minutes',
    )

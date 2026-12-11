# -*- coding: utf-8 -*-
"""
Quy tắc thông báo (notification.rule).

Admin cấu hình: sự kiện nghiệp vụ nào → gửi email template nào + có gửi Telegram không.
Code nghiệp vụ CHỈ hard-code event_code, KHÔNG hard-code tên template.
Admin đổi/tạo template mới và gắn vào rule là hệ thống dùng ngay, không cần sửa code.
"""
from odoo import api, fields, models
from odoo.exceptions import ValidationError

# Danh sách sự kiện nghiệp vụ được hệ thống phát ra
EVENT_SELECTION = [
    ('attendance_late', 'Chấm công đi muộn'),
    ('attendance_missing', 'Chấm công thiếu công'),
    ('attendance_early_leave', 'Chấm công về sớm'),
    ('attendance_abnormal', 'Cảnh báo chấm công bất thường'),
    ('salary_computed', 'Bảng lương đã tính'),
    ('salary_confirmed', 'Bảng lương đã xác nhận'),
    ('salary_paid', 'Bảng lương đã thanh toán'),
    ('general_hr_notice', 'Thông báo nhân sự chung'),
]


class NotificationRule(models.Model):
    _name = 'notification.rule'
    _description = 'Quy tắc thông báo'
    _order = 'event_code, id'

    name = fields.Char(string='Tên quy tắc', required=True)
    event_code = fields.Selection(
        EVENT_SELECTION,
        string='Loại sự kiện',
        required=True,
    )
    model_id = fields.Many2one(
        'ir.model',
        string='Model áp dụng',
        required=True,
        ondelete='cascade',
        help='Model của bản ghi phát sinh sự kiện (vd: cham_cong, bang_luong). '
             'Dùng để kiểm tra template có đúng model hay không.',
    )
    email_template_id = fields.Many2one(
        'mail.template',
        string='Mẫu email',
        help='Email Template HTML tạo trong Cài đặt → Kỹ thuật → Email → Mẫu email. '
             'Template phải áp dụng cho đúng Model. Bỏ trống nếu quy tắc chỉ gửi Telegram.',
    )
    email_enabled = fields.Boolean(string='Gửi Email', default=True)
    telegram_enabled = fields.Boolean(string='Gửi Telegram', default=True)
    email_to = fields.Char(
        string='Email người nhận cố định',
        help='Nếu để trống, hệ thống sẽ lấy email HR trong cấu hình hoặc email nhân viên tùy sự kiện.',
    )
    recipient_type = fields.Selection(
        [
            ('hr', 'Gửi HR/Admin'),
            ('employee', 'Gửi nhân viên liên quan'),
            ('fixed', 'Gửi email cố định'),
            ('both', 'Gửi cả HR/Admin và nhân viên'),
        ],
        string='Kiểu người nhận',
        required=True,
        default='hr',
    )
    active = fields.Boolean(string='Kích hoạt', default=True)
    note = fields.Text(string='Ghi chú')

    # ------------------------------------------------------------------
    # Ràng buộc logic
    # ------------------------------------------------------------------
    @api.constrains('email_template_id', 'model_id')
    def _check_template_model(self):
        """Template phải áp dụng cho đúng model của quy tắc — chọn sai chặn ngay khi lưu."""
        for rule in self:
            if rule.email_template_id and rule.model_id \
                    and rule.email_template_id.model != rule.model_id.model:
                raise ValidationError(
                    'Mẫu email "%s" áp dụng cho model "%s", không khớp với Model áp dụng "%s" '
                    'của quy tắc. Vui lòng chọn template đúng model.'
                    % (rule.email_template_id.name, rule.email_template_id.model, rule.model_id.model)
                )

    @api.constrains('recipient_type', 'email_to', 'email_enabled')
    def _check_recipient_fixed(self):
        for rule in self:
            if rule.email_enabled and rule.recipient_type == 'fixed' and not (rule.email_to or '').strip():
                raise ValidationError(
                    'Quy tắc "%s" có kiểu người nhận là "Gửi email cố định" '
                    'thì phải nhập Email người nhận cố định.' % rule.name
                )

    @api.onchange('model_id')
    def _onchange_model_id(self):
        """Lọc danh sách template theo model đã chọn cho dễ cấu hình."""
        if self.model_id and self.email_template_id \
                and self.email_template_id.model != self.model_id.model:
            self.email_template_id = False
        if self.model_id:
            return {'domain': {'email_template_id': [('model', '=', self.model_id.model)]}}
        return {'domain': {'email_template_id': []}}

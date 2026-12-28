# -*- coding: utf-8 -*-
import secrets
from datetime import timedelta
from urllib.parse import quote

from odoo import api, fields, models


class KichHoat(models.Model):
    """Phiên kích hoạt tài khoản nhân viên.

    Luồng: xác nhận thông tin -> tự đặt mật khẩu & PIN -> đăng ký khuôn mặt -> hoàn tất.
    Token dùng riêng cho luồng này (không dùng token đặt lại mật khẩu 4 giờ của Odoo).
    """
    _name = 'cham_cong.kich_hoat'
    _description = 'Phiên kích hoạt tài khoản nhân viên'
    _order = 'id desc'

    employee_id = fields.Many2one('hr.employee', string='Nhân viên', required=True, ondelete='cascade', index=True)
    user_id = fields.Many2one('res.users', string='Tài khoản', ondelete='cascade')
    email = fields.Char('Email nhận link')
    token = fields.Char('Token', required=True, index=True, copy=False)
    expires_at = fields.Datetime('Hết hạn lúc', required=True)
    state = fields.Selection(
        [
            ('cho_xac_nhan', 'Chờ xác nhận thông tin'),
            ('cho_mat_khau', 'Chờ đặt mật khẩu'),
            ('cho_khuon_mat', 'Chờ đăng ký khuôn mặt'),
            ('hoan_tat', 'Hoàn tất'),
            ('can_chinh_sua', 'Thông tin sai - chờ Admin chỉnh'),
            ('huy', 'Đã thay bằng link mới'),
        ],
        string='Trạng thái', default='cho_xac_nhan', required=True,
    )
    ghi_chu_sai = fields.Text('Phản hồi thông tin chưa đúng')
    last_sent = fields.Datetime('Gửi email lần cuối')
    done_at = fields.Datetime('Hoàn tất lúc')

    _token_unique = models.Constraint('UNIQUE(token)', 'Token kích hoạt phải là duy nhất.')

    PENDING_STATES = ('cho_xac_nhan', 'cho_mat_khau', 'cho_khuon_mat', 'can_chinh_sua')

    @api.model
    def issue(self, employee, user):
        """Tạo phiên kích hoạt mới và thu hồi các link kích hoạt cũ còn dở của nhân viên."""
        self = self.sudo()
        self.search([
            ('employee_id', '=', employee.id),
            ('state', 'in', list(self.PENDING_STATES)),
        ]).write({'state': 'huy'})
        raw_hours = self.env['ir.config_parameter'].sudo().get_str('cham_cong.activation_validity_hours')
        try:
            hours = int(raw_hours) if raw_hours else 168
        except ValueError:
            hours = 168
        return self.create({
            'employee_id': employee.id,
            'user_id': user.id,
            'email': (user.email or user.login or '').strip(),
            'token': secrets.token_urlsafe(32),
            'expires_at': fields.Datetime.now() + timedelta(hours=hours),
        })

    @api.model
    def lookup(self, token):
        """Trả về (bản ghi, mã_trạng_thái). mã: ok | invalid | expired | used | revoked | rejected."""
        token = (token or '').strip()
        if not token:
            return self.browse(), 'invalid'
        rec = self.sudo().search([('token', '=', token)], limit=1)
        if not rec:
            return rec, 'invalid'
        if rec.state == 'hoan_tat':
            return rec, 'used'
        if rec.state == 'huy':
            return rec, 'revoked'
        if rec.state == 'can_chinh_sua':
            return rec, 'rejected'
        if rec.expires_at and rec.expires_at < fields.Datetime.now():
            return rec, 'expired'
        return rec, 'ok'

    def get_url(self):
        self.ensure_one()
        base = self.env['cham_cong.email_service'].sudo().get_base_url()
        return f"{base}/cham-cong/kich-hoat?token={quote(self.token, safe='')}"

    @property
    def step_number(self):
        return {'cho_xac_nhan': 1, 'cho_mat_khau': 2, 'cho_khuon_mat': 3}.get(self.state, 1)

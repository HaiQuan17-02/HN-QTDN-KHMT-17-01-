# -*- coding: utf-8 -*-
from odoo import fields, models


class ThongBaoLog(models.Model):
    """
    Nhật ký thông báo bảng lương gửi qua Telegram/Email.
    Lưu đầy đủ: input (nội dung), processing (gọi API), output (phản hồi).
    """
    _name = 'thong_bao_log'
    _description = 'Nhật ký thông báo bảng lương'
    _order = 'ngay_gui desc, id desc'

    bang_luong_id = fields.Many2one(
        'bang_luong',
        string='Phiếu lương',
        ondelete='cascade',
        index=True,
    )
    nhan_vien_id = fields.Many2one(
        'nhan_vien',
        string='Nhân viên',
        related='bang_luong_id.nhan_vien_id',
        store=True,
        readonly=True,
    )
    thang = fields.Selection(
        related='bang_luong_id.thang',
        store=True,
        readonly=True,
        string='Tháng',
    )
    nam = fields.Integer(
        related='bang_luong_id.nam',
        store=True,
        readonly=True,
        string='Năm',
    )
    loai_thong_bao = fields.Selection(
        [('telegram', 'Telegram'), ('email', 'Email')],
        string='Loại thông báo',
        default='telegram',
        required=True,
    )
    # --- Thông tin sự kiện (hệ thống Quy tắc thông báo) ---
    event_code = fields.Char(
        string='Sự kiện',
        help='Mã sự kiện nghiệp vụ phát sinh thông báo (vd: attendance_late, salary_computed).',
    )
    rule_id = fields.Many2one(
        'notification.rule',
        string='Quy tắc thông báo',
        ondelete='set null',
    )
    record_model = fields.Char(string='Model bản ghi')
    record_res_id = fields.Integer(string='ID bản ghi')
    nguoi_nhan = fields.Char(
        string='Người nhận (Chat ID / Email)',
        help='Chat ID Telegram hoặc địa chỉ Email đã nhận thông báo.',
    )
    noi_dung = fields.Text(
        string='Nội dung tin nhắn',
        help='Nội dung được sinh tự động từ dữ liệu phiếu lương thật.',
    )
    trang_thai = fields.Selection(
        [
            ('chua_gui', 'Chưa gửi'),
            ('da_gui', 'Đã gửi'),
            ('loi', 'Gửi lỗi'),
            ('bo_qua', 'Bỏ qua'),
        ],
        string='Trạng thái gửi',
        default='chua_gui',
        required=True,
    )
    ngay_gui = fields.Datetime(string='Thời gian gửi')
    phan_hoi_api = fields.Text(
        string='Phản hồi API',
        help='JSON response trả về từ Telegram API.',
    )
    loi = fields.Text(
        string='Thông tin lỗi',
        help='Mô tả lỗi nếu gửi thông báo thất bại.',
    )

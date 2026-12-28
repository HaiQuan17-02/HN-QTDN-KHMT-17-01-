# -*- coding: utf-8 -*-
from odoo import api, fields, models


class PhienKiosk(models.Model):
    _name = 'cham_cong.phien_kiosk'
    _description = 'Nhật ký phiên quét Kiosk khuôn mặt'
    _order = 'thoi_gian desc, id desc'

    thoi_gian = fields.Datetime('Thời gian', default=fields.Datetime.now, required=True, index=True)
    employee_id = fields.Many2one('hr.employee', string='Nhân viên', index=True)
    ma_nv = fields.Char('Mã NV', compute='_compute_ma_nv', store=True)
    attendance_id = fields.Many2one('hr.attendance', string='Bản ghi chấm công', ondelete='set null')
    hanh_dong = fields.Selection(
        [('check_in', 'Check-in'), ('check_out', 'Check-out'), ('failed', 'Không thành công')],
        string='Hành động',
        required=True,
    )
    phuong_thuc = fields.Selection(
        [('face', 'Khuôn mặt'), ('pin', 'Mã NV + PIN')],
        string='Phương thức',
        default='face',
        required=True,
    )
    liveness_type = fields.Selection(
        [('blink', 'Chớp mắt'), ('head_turn', 'Cử động đầu'), ('pin', 'Mã PIN'), ('none', 'Chưa qua')],
        string='Kiểm tra người thật',
        default='none',
    )
    trang_thai = fields.Selection(
        [('success', 'Thành công'), ('rejected', 'Từ chối')],
        string='Kết quả',
        required=True,
    )
    do_khop = fields.Float('Độ khớp (%)', digits=(5, 1))
    khoang_cach = fields.Float('Khoảng cách vector', digits=(6, 4))
    anh_chup = fields.Image('Ảnh chụp phiên', max_width=640, max_height=640)
    ip_address = fields.Char('Địa chỉ IP')
    thiet_bi = fields.Char('Thiết bị / Trình duyệt')
    ghi_chu = fields.Char('Chi tiết / Lý do')

    @api.depends('employee_id.barcode')
    def _compute_ma_nv(self):
        for rec in self:
            rec.ma_nv = rec.sudo().employee_id.barcode or (f'EMP{rec.employee_id.id:03d}' if rec.employee_id else '')

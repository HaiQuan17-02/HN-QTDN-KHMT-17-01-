# -*- coding: utf-8 -*-
from odoo import api, fields, models


class HoSoDanhGia(models.Model):
    _name = 'tinh_luong.ho_so_danh_gia'
    _description = 'Hồ sơ đánh giá cuối kỳ lương trả về Nhân sự'
    _order = 'nam desc, thang desc, ma_nv asc'

    ky_luong_id = fields.Many2one('tinh_luong.ky_luong', string='Kỳ lương', required=True, ondelete='cascade')
    thang = fields.Integer('Tháng', related='ky_luong_id.thang', store=True)
    nam = fields.Integer('Năm', related='ky_luong_id.nam', store=True)
    employee_id = fields.Many2one('hr.employee', string='Nhân viên', required=True, ondelete='cascade', index=True)
    ma_nv = fields.Char('Mã NV', compute='_compute_ma_nv', store=True)
    department_id = fields.Many2one('hr.department', related='employee_id.department_id', string='Phòng ban', store=True)
    gio_cong = fields.Float('Giờ công', digits=(7, 2))
    gio_ot = fields.Float('Giờ OT', digits=(7, 2))
    so_lan_di_tre = fields.Integer('Đi trễ (lần)')
    thuc_linh = fields.Float('Thực lĩnh (VNĐ)', digits=(16, 0))
    xep_loai = fields.Selection(
        [
            ('xuat_sac', 'Xuất sắc'),
            ('tot', 'Tốt'),
            ('can_cai_thien', 'Cần cải thiện'),
        ],
        string='Xếp loại chuyên cần',
        default='tot',
        required=True,
    )
    nhan_xet = fields.Char('Nhận xét tổng hợp')

    _eval_unique = models.Constraint('UNIQUE(ky_luong_id, employee_id)', 'Mỗi nhân viên chỉ có một hồ sơ đánh giá cho một kỳ lương.')

    @api.depends('employee_id.barcode')
    def _compute_ma_nv(self):
        for rec in self:
            rec.ma_nv = rec.sudo().employee_id.barcode or (f'EMP{rec.employee_id.id:03d}' if rec.employee_id else '')

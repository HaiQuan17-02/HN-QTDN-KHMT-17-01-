# -*- coding: utf-8 -*-
from odoo import fields, models


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    luong_co_ban = fields.Float('Lương cơ bản (VNĐ)', digits=(16, 0), default=15000000)
    phu_cap = fields.Float('Phụ cấp (VNĐ)', digits=(16, 0), default=1500000)
    ho_so_danh_gia_ids = fields.One2many('tinh_luong.ho_so_danh_gia', 'employee_id', string='Hồ sơ đánh giá kỳ lương')

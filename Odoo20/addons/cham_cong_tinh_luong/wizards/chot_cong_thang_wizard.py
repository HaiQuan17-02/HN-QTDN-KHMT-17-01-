# -*- coding: utf-8 -*-

import logging
from datetime import date

from odoo import api, fields, models
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)


class ChotCongThangWizard(models.TransientModel):
    _name = 'chot_cong_thang_wizard'
    _description = 'Chốt công tháng – tự động tạo bảng lương'

    thang = fields.Selection(
        [(str(i), 'Tháng %s' % i) for i in range(1, 13)],
        string='Tháng',
        required=True,
        default=lambda self: str(fields.Date.context_today(self).month),
    )
    nam = fields.Integer(
        string='Năm',
        required=True,
        default=lambda self: fields.Date.context_today(self).year,
    )
    phong_ban_id = fields.Many2one('don_vi', string='Phòng ban (để lọc nhân viên)')
    nhan_vien_ids = fields.Many2many(
        'nhan_vien',
        string='Nhân viên (để trống = tất cả)',
    )
    ket_qua = fields.Text(string='Kết quả', readonly=True)

    def _get_month_range(self):
        self.ensure_one()
        month = int(self.thang)
        year = int(self.nam)
        start_date = date(year, month, 1)
        end_date = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
        return start_date, end_date

    def action_chot_cong_thang(self):
        self.ensure_one()
        self.env['bang_luong']._check_payroll_manager_rights()
        return {'type': 'ir.actions.act_url',
                'url': '/cham-cong/payroll?month=%s&year=%s' % (self.thang,self.nam),
                'target': 'self'}

    def action_xem_bang_luong(self):
        """Mở danh sách bảng lương vừa tạo."""
        self.ensure_one()
        start_date, end_date = self._get_month_range()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Bảng lương tháng %s/%s' % (self.thang, self.nam),
            'res_model': 'bang_luong',
            'view_mode': 'list,form',
            'domain': [
                ('thang', '=', self.thang),
                ('nam', '=', self.nam),
            ],
            'target': 'current',
        }

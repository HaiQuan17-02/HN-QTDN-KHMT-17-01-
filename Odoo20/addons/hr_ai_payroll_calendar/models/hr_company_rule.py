# -*- coding: utf-8 -*-
"""Model lưu nội quy / quy định công ty — nguồn dữ liệu cho Chatbot nội quy."""
from odoo import fields, models


class HrCompanyRule(models.Model):
    _name = 'hr.company.rule'
    _description = 'Nội quy công ty'
    _order = 'nhom_noi_quy, sequence, id'

    name = fields.Char(string='Tên nội quy', required=True)
    nhom_noi_quy = fields.Selection(
        [
            ('luong', 'Lương'),
            ('cham_cong', 'Chấm công'),
            ('nghi_phep', 'Nghỉ phép'),
            ('phu_cap', 'Phụ cấp'),
            ('ky_luat', 'Kỷ luật'),
            ('khac', 'Khác'),
        ],
        string='Nhóm nội quy',
        required=True,
        default='khac',
    )
    noi_dung = fields.Text(string='Nội dung quy định', required=True)
    hieu_luc = fields.Boolean(string='Đang hiệu lực', default=True)
    sequence = fields.Integer(string='Thứ tự', default=10)

    def name_get(self):
        # Hiển thị kèm nhóm để dễ phân biệt: [Lương] Cách tính lương
        result = []
        nhom_labels = dict(self._fields['nhom_noi_quy'].selection)
        for record in self:
            result.append((record.id, '[%s] %s' % (nhom_labels.get(record.nhom_noi_quy, ''), record.name)))
        return result

    def get_context_text(self):
        """Ghép toàn bộ nội quy đang hiệu lực thành văn bản ngữ cảnh cho AI."""
        rules = self.search([('hieu_luc', '=', True)])
        parts = []
        nhom_labels = dict(self._fields['nhom_noi_quy'].selection)
        for rule in rules:
            parts.append(
                '- [%s] %s:\n%s' % (
                    nhom_labels.get(rule.nhom_noi_quy, ''), rule.name, rule.noi_dung,
                )
            )
        return '\n\n'.join(parts)

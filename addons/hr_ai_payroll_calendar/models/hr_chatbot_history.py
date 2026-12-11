# -*- coding: utf-8 -*-
"""Model lưu lịch sử hỏi đáp của cả 2 chatbot (nội quy + tính lương)."""
from odoo import api, fields, models


class HrChatbotHistory(models.Model):
    _name = 'hr.chatbot.history'
    _description = 'Lịch sử hỏi đáp Chatbot'
    _order = 'thoi_gian_hoi desc, id desc'

    user_id = fields.Many2one(
        'res.users',
        string='Người hỏi',
        required=True,
        default=lambda self: self.env.user,
        readonly=True,
    )
    loai_chatbot = fields.Selection(
        [
            ('noi_quy', 'Chatbot nội quy'),
            ('tinh_luong', 'Chatbot tính lương'),
        ],
        string='Loại chatbot',
        required=True,
        default='noi_quy',
    )
    cau_hoi = fields.Text(string='Câu hỏi', required=True)
    cau_tra_loi = fields.Text(string='Câu trả lời')
    thoi_gian_hoi = fields.Datetime(
        string='Thời gian hỏi',
        default=fields.Datetime.now,
        required=True,
    )
    trang_thai = fields.Selection(
        [
            ('da_tra_loi', 'Đã trả lời'),
            ('fallback', 'Trả lời từ dữ liệu nội bộ'),
            ('loi', 'Lỗi xử lý'),
        ],
        string='Trạng thái xử lý',
        default='da_tra_loi',
        required=True,
    )
    nguon_tra_loi = fields.Selection(
        [
            ('groq', 'Groq AI'),
            ('noi_bo', 'Dữ liệu nội bộ'),
        ],
        string='Nguồn trả lời',
        default='noi_bo',
    )

    @api.model
    def log_qa(self, loai_chatbot, cau_hoi, cau_tra_loi, nguon='noi_bo', trang_thai='da_tra_loi'):
        """Helper ghi lịch sử hỏi đáp — dùng sudo để nhân viên thường vẫn ghi được log."""
        return self.sudo().create({
            'user_id': self.env.user.id,
            'loai_chatbot': loai_chatbot,
            'cau_hoi': cau_hoi,
            'cau_tra_loi': cau_tra_loi,
            'nguon_tra_loi': nguon,
            'trang_thai': trang_thai,
        })

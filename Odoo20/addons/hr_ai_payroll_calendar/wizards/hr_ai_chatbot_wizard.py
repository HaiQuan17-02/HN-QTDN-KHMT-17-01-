# -*- coding: utf-8 -*-
"""
Chatbot nội quy công ty (wizard TransientModel).
Luồng xử lý khi bấm "Trả lời":
    1. Gom toàn bộ nội quy đang hiệu lực làm ngữ cảnh.
    2. Gọi Groq API (nếu có groq_api_key) — AI chỉ trả lời dựa trên nội quy.
    3. Nếu không có key / API lỗi → fallback: tìm nội quy khớp từ khóa.
    4. Ghi lịch sử hỏi đáp vào hr.chatbot.history.
"""
import unicodedata

from odoo import api, fields, models
from odoo.exceptions import UserError


def _normalize(text):
    """Bỏ dấu tiếng Việt + viết thường để so khớp từ khóa."""
    if not text:
        return ''
    nfkd = unicodedata.normalize('NFKD', text)
    return nfkd.encode('ascii', 'ignore').decode('ascii').lower()


# Từ khóa nhận diện nhóm nội quy (đã bỏ dấu) — dùng cho câu trả lời fallback
GROUP_KEYWORDS = {
    'luong': ['luong', 'tinh luong', 'thu nhap', 'tra luong'],
    'cham_cong': ['cham cong', 'gio lam', 'di lam', 'ca lam', 'cong'],
    'nghi_phep': ['nghi phep', 'nghi', 'phep nam', 'xin nghi'],
    'phu_cap': ['phu cap', 'tro cap', 'an trua', 'xang xe', 'chuyen can'],
    'ky_luat': ['ky luat', 'phat', 'di muon', 'vi pham', 'tre'],
}


class HrAiChatbotWizard(models.TransientModel):
    _name = 'hr.ai.chatbot.wizard'
    _description = 'Chatbot nội quy công ty'

    cau_hoi = fields.Text(string='Bạn nhập yêu cầu')
    ket_qua = fields.Text(string='Kết quả', readonly=True)

    def action_tra_loi(self):
        """Nút 'Trả lời' — xử lý câu hỏi và hiển thị kết quả ngay trên wizard."""
        self.ensure_one()
        if not self.cau_hoi or not self.cau_hoi.strip():
            raise UserError('Vui lòng nhập câu hỏi trước khi bấm "Trả lời".')

        question = self.cau_hoi.strip()
        Rule = self.env['hr.company.rule']
        context_text = Rule.get_context_text()

        # 1. Thử trả lời bằng Groq AI (chỉ dựa trên nội quy trong context)
        answer = self.env['groq.api.service'].ask(question, context_text)
        nguon = 'groq'
        trang_thai = 'da_tra_loi'

        # 2. Fallback: tìm nội quy khớp từ khóa trong dữ liệu nội bộ
        if not answer:
            answer = self._fallback_answer(question)
            nguon = 'noi_bo'
            trang_thai = 'fallback'

        self.ket_qua = answer

        # 3. Ghi lịch sử hỏi đáp
        self.env['hr.chatbot.history'].log_qa(
            'noi_quy', question, answer, nguon=nguon, trang_thai=trang_thai,
        )

        # 4. Trả lại chính wizard để giữ dialog mở và hiển thị kết quả
        return {
            'type': 'ir.actions.act_window',
            'name': 'Chatbot nội quy',
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }

    @api.model
    def _fallback_answer(self, question):
        """Trả lời không cần AI: chấm điểm nội quy theo từ khóa xuất hiện trong câu hỏi."""
        Rule = self.env['hr.company.rule']
        rules = Rule.search([('hieu_luc', '=', True)])
        if not rules:
            return ('Hệ thống chưa có nội quy nào được cấu hình. '
                    'Vui lòng liên hệ bộ phận Nhân sự.')

        q_norm = _normalize(question)

        # Xác định nhóm nội quy liên quan từ câu hỏi
        matched_groups = [
            group for group, keywords in GROUP_KEYWORDS.items()
            if any(kw in q_norm for kw in keywords)
        ]

        # Chấm điểm từng nội quy: trùng nhóm +2, tên/nội dung có từ của câu hỏi +1/từ
        scored = []
        question_words = [w for w in q_norm.split() if len(w) >= 3]
        for rule in rules:
            score = 0
            if rule.nhom_noi_quy in matched_groups:
                score += 2
            rule_text = _normalize(rule.name) + ' ' + _normalize(rule.noi_dung)
            score += sum(1 for word in question_words if word in rule_text)
            if score > 0:
                scored.append((score, rule))

        if not scored:
            groups = dict(Rule._fields['nhom_noi_quy'].selection)
            available = ', '.join(sorted({groups[r.nhom_noi_quy] for r in rules}))
            return ('Xin lỗi, tôi chưa tìm thấy nội quy phù hợp với câu hỏi của bạn.\n'
                    'Bạn có thể hỏi về các nhóm nội quy sau: %s.\n'
                    'Hoặc liên hệ bộ phận Nhân sự để được hỗ trợ.' % available)

        # Lấy tối đa 2 nội quy điểm cao nhất, trình bày thành đoạn văn dễ đọc
        scored.sort(key=lambda item: item[0], reverse=True)
        parts = []
        for _score, rule in scored[:2]:
            parts.append('%s:\n%s' % (rule.name, rule.noi_dung))
        return '\n\n'.join(parts)

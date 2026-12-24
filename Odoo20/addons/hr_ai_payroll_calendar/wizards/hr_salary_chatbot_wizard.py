# -*- coding: utf-8 -*-
"""
Chatbot tính lương AI Assistant (wizard TransientModel).

Nguyên tắc bảo mật QUAN TRỌNG:
    - Nhân viên thường: LUÔN bị ép hỏi về lương của CHÍNH MÌNH,
      kể cả khi cố tình truyền nhan_vien_id khác.
    - HR / Kế toán / Quản trị: được chọn nhân viên khác để hỏi.
Câu trả lời tính từ dữ liệu thật (chấm công + cấu hình lương),
không qua AI để tránh lộ/sai số liệu lương.
"""
import unicodedata

from odoo import api, fields, models
from odoo.exceptions import UserError

from odoo.addons.hr_ai_payroll_calendar.models.hr_payroll_month import (
    LATE_FINE_PER_DAY,
    STANDARD_WORK_DAYS,
    fmt_vnd,
)

# Các group được phép hỏi lương của nhân viên khác
MANAGER_GROUPS = [
    'cham_cong_tinh_luong.group_cham_cong_nhan_su',
    'cham_cong_tinh_luong.group_cham_cong_ke_toan',
    'cham_cong_tinh_luong.group_cham_cong_quan_tri',
]


def _normalize(text):
    if not text:
        return ''
    nfkd = unicodedata.normalize('NFKD', text)
    return nfkd.encode('ascii', 'ignore').decode('ascii').lower()


class HrSalaryChatbotWizard(models.TransientModel):
    _name = 'hr.salary.chatbot.wizard'
    _description = 'Chatbot tính lương'

    cau_hoi = fields.Text(string='Bạn nhập yêu cầu')
    ket_qua = fields.Text(string='Kết quả', readonly=True)
    # Chỉ HR/Kế toán/Quản trị nhìn thấy field này (khai báo groups trong view)
    nhan_vien_id = fields.Many2one(
        'nhan_vien',
        string='Hỏi cho nhân viên',
        help='HR/Quản trị có thể chọn nhân viên khác. Nhân viên thường luôn hỏi lương của chính mình.',
    )
    thang = fields.Selection(
        [(str(i), 'Tháng %s' % i) for i in range(1, 13)],
        string='Tháng',
        default=lambda self: str(fields.Date.context_today(self).month),
        required=True,
    )
    nam = fields.Integer(
        string='Năm',
        default=lambda self: fields.Date.context_today(self).year,
        required=True,
    )

    # ------------------------------------------------------------------
    # Phân quyền
    # ------------------------------------------------------------------
    def _is_manager(self):
        return any(self.env.user.has_group(group) for group in MANAGER_GROUPS)

    def _get_target_employee(self):
        """Xác định nhân viên được hỏi — chống xem trộm lương người khác."""
        self.ensure_one()
        my_employee = self.env['nhan_vien'].sudo().search(
            [('user_id', '=', self.env.user.id)], limit=1,
        )
        if self._is_manager():
            # HR/Admin: được chọn nhân viên khác, mặc định là chính mình
            return self.nhan_vien_id or my_employee
        # Nhân viên thường: LUÔN là chính mình, bỏ qua mọi giá trị nhan_vien_id
        if not my_employee:
            raise UserError('Tài khoản của bạn chưa được liên kết với hồ sơ nhân viên nào. '
                            'Vui lòng liên hệ bộ phận Nhân sự.')
        return my_employee

    # ------------------------------------------------------------------
    # Nút "Trả lời"
    # ------------------------------------------------------------------
    def action_tra_loi(self):
        self.ensure_one()
        if not self.cau_hoi or not self.cau_hoi.strip():
            raise UserError('Vui lòng nhập câu hỏi trước khi bấm "Trả lời".')

        question = self.cau_hoi.strip()

        # Câu hỏi về CÔNG THỨC tính lương: trả lời chung, không cần dữ liệu cá nhân
        if self._is_formula_question(question):
            answer = self._build_formula_answer()
        else:
            # Câu hỏi về SỐ LIỆU cá nhân: bắt buộc xác định được nhân viên
            employee = self._get_target_employee()
            if not employee:
                raise UserError('Không xác định được nhân viên để trả lời. '
                                'Vui lòng chọn nhân viên hoặc liên kết tài khoản với hồ sơ nhân viên.')
            answer = self._build_answer(question, employee)
        self.ket_qua = answer

        # Ghi lịch sử hỏi đáp
        self.env['hr.chatbot.history'].log_qa(
            'tinh_luong', question, answer, nguon='noi_bo', trang_thai='da_tra_loi',
        )

        # Giữ dialog mở để hiển thị kết quả
        return {
            'type': 'ir.actions.act_window',
            'name': 'Chatbot tính lương',
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }

    # ------------------------------------------------------------------
    # Sinh câu trả lời từ dữ liệu thật theo ý định trong câu hỏi
    # ------------------------------------------------------------------
    @api.model
    def _is_formula_question(self, question):
        """Nhận diện câu hỏi về CÔNG THỨC tính lương (không cần dữ liệu cá nhân)."""
        q_norm = _normalize(question)
        return any(kw in q_norm for kw in ('cach tinh', 'tinh nhu', 'cong thuc', 'tinh the nao', 'quy tac'))

    @api.model
    def _build_formula_answer(self):
        """Trả lời chung về quy tắc tính lương của công ty."""
        return (
            'Cách tính lương của công ty như sau:\n'
            '- Lương theo ngày = Lương cơ bản / %s ngày công chuẩn.\n'
            '- Tổng lương = Lương theo ngày x Số ngày đi làm thực tế.\n'
            '- Tổng trợ cấp = phụ cấp ăn trưa + xăng xe + trách nhiệm + khoản khác.\n'
            '- Tiền phạt đi muộn = Số ngày đi muộn x %s.\n'
            '- Thực lãnh = Tổng lương + Tổng trợ cấp - Tiền phạt.\n\n'
            'Ví dụ: lương cơ bản 10.000.000 VNĐ, đi làm 20 ngày:\n'
            'Lương theo ngày = 10.000.000/26 = 384.615 VNĐ; '
            'Tổng lương = 384.615 x 20 = 7.692.300 VNĐ. '
            'Nếu phụ cấp 500.000 VNĐ và phạt 200.000 VNĐ thì '
            'Thực lãnh = 7.692.300 + 500.000 - 200.000 = 7.992.300 VNĐ.'
        ) % (int(STANDARD_WORK_DAYS), fmt_vnd(LATE_FINE_PER_DAY) + '/ngày')

    def _build_answer(self, question, employee):
        self.ensure_one()
        q_norm = _normalize(question)
        data = self.env['hr.payroll.line']._get_salary_data(employee, self.thang, self.nam)
        ky = 'tháng %s/%s' % (self.thang, self.nam)
        ten = employee.ho_va_ten

        if not data['has_config']:
            return ('Nhân viên %s chưa có Cấu hình lương đang áp dụng nên chưa thể tính lương %s. '
                    'Vui lòng liên hệ bộ phận Nhân sự/Kế toán.' % (ten, ky))

        # Ý định 2: hỏi số ngày đi làm
        if any(kw in q_norm for kw in ('bao nhieu ngay', 'may ngay', 'ngay cong', 'di lam')) \
                and 'phat' not in q_norm and 'muon' not in q_norm:
            return ('Trong %s, nhân viên %s đi làm %.2f ngày công '
                    '(số ngày công chuẩn là %s ngày).'
                    % (ky, ten, data['so_ngay_di_lam'], int(data['so_ngay_cong_chuan'])))

        # Ý định 3: hỏi phạt đi muộn
        if 'phat' in q_norm or 'muon' in q_norm or 'tre' in q_norm:
            if data['so_ngay_di_muon']:
                return ('Trong %s, nhân viên %s đi muộn %s ngày. '
                        'Tiền phạt đi muộn là: %s x %s ngày = %s.'
                        % (ky, ten, data['so_ngay_di_muon'],
                           fmt_vnd(LATE_FINE_PER_DAY), data['so_ngay_di_muon'],
                           fmt_vnd(data['tien_phat_di_muon'])))
            return ('Trong %s, nhân viên %s không đi muộn ngày nào nên không bị phạt. '
                    'Hãy tiếp tục phát huy nhé!' % (ky, ten))

        # Ý định 4: hỏi phụ cấp / trợ cấp
        if 'phu cap' in q_norm or 'tro cap' in q_norm:
            return ('Tổng phụ cấp của nhân viên %s trong %s là: %s '
                    '(bao gồm ăn trưa, xăng xe, trách nhiệm và các khoản khác theo Cấu hình lương).'
                    % (ten, ky, fmt_vnd(data['tong_phu_cap'])))

        # Mặc định: tóm tắt đầy đủ bảng lương
        return (
            'Thông tin lương %s của nhân viên %s:\n'
            '- Lương cơ bản: %s\n'
            '- Số ngày đi làm: %.2f ngày (chuẩn %s ngày)\n'
            '- Lương theo ngày: %s\n'
            '- Tổng lương: %s\n'
            '- Tổng phụ cấp: %s\n'
            '- Số ngày đi muộn: %s ngày (phạt %s)\n'
            '- THỰC LÃNH: %s'
        ) % (
            ky, ten,
            fmt_vnd(data['luong_co_ban']),
            data['so_ngay_di_lam'], int(data['so_ngay_cong_chuan']),
            fmt_vnd(data['luong_theo_ngay']),
            fmt_vnd(data['tong_luong']),
            fmt_vnd(data['tong_phu_cap']),
            data['so_ngay_di_muon'], fmt_vnd(data['tien_phat_di_muon']),
            fmt_vnd(data['thuc_linh']),
        )

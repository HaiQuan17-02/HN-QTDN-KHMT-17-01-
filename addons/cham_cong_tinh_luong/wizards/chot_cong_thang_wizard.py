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
        """
        Luồng tự động hóa Mức 2:
        1. Lấy danh sách nhân viên từ HRM.
        2. Chốt (khóa) tất cả chấm công đã xác nhận trong tháng.
        3. Tự động tạo bảng lương từ dữ liệu HRM + Chấm công.
        """
        self.ensure_one()

        # --- Kiểm tra quyền ---
        payroll_model = self.env['bang_luong']
        if not (
            self.env.user.has_group('cham_cong_tinh_luong.group_cham_cong_quan_tri')
            or self.env.user.has_group('cham_cong_tinh_luong.group_cham_cong_ke_toan')
            or self.env.user.has_group('cham_cong_tinh_luong.group_cham_cong_nhan_su')
        ):
            raise ValidationError(
                'Bạn không có quyền chốt công tháng. '
                'Chỉ Nhân sự, Kế toán hoặc Quản trị mới được phép.'
            )

        start_date, end_date = self._get_month_range()

        # --- 1. Xác định danh sách nhân viên từ HRM (chỉ đang làm việc) ---
        domain_active = [('trang_thai_lam_viec', '=', 'dang_lam_viec')]
        if self.nhan_vien_ids:
            employees = self.nhan_vien_ids.filtered(
                lambda e: e.trang_thai_lam_viec == 'dang_lam_viec'
            )
        elif self.phong_ban_id:
            employees = self.env['nhan_vien'].search(
                domain_active + [('phong_ban_id', '=', self.phong_ban_id.id)]
            )
        else:
            employees = self.env['nhan_vien'].search(domain_active)

        if not employees:
            raise ValidationError('Không tìm thấy nhân viên nào để chốt công.')

        # --- 2. Chốt (khóa) chấm công đã xác nhận trong tháng ---
        cham_cong_xac_nhan = self.env['cham_cong'].search([
            ('nhan_vien_id', 'in', employees.ids),
            ('ngay_cham_cong', '>=', start_date),
            ('ngay_cham_cong', '<', end_date),
            ('state', '=', 'xac_nhan'),
        ])
        so_ban_ghi_chot = len(cham_cong_xac_nhan)
        cham_cong_xac_nhan.write({'state': 'chot_cong'})
        _logger.info('Đã chốt %s bản ghi chấm công tháng %s/%s.', so_ban_ghi_chot, self.thang, self.nam)

        # --- 3. Tự động tạo bảng lương ---
        result = payroll_model.action_sinh_bang_luong_thang(self.thang, self.nam, employees.ids)

        # Lấy thông tin tổng hợp từ result để hiển thị
        params = result.get('params', {})
        message = params.get('message', '')

        # --- 4. Mức 3: Tự động gửi thông báo Telegram nếu được bật ---
        telegram_config = self.env['telegram.service']._get_config()
        so_gui_ok = 0
        so_gui_loi = 0
        telegram_line = ''

        if telegram_config['auto_send']:
            payrolls_moi = self.env['bang_luong'].search([
                ('nhan_vien_id', 'in', employees.ids),
                ('thang', '=', self.thang),
                ('nam', '=', self.nam),
                ('telegram_trang_thai', '=', 'chua_gui'),
            ])
            for payroll in payrolls_moi:
                try:
                    api_result = payroll._gui_thong_bao_telegram()
                    if api_result.get('ok'):
                        so_gui_ok += 1
                    else:
                        so_gui_loi += 1
                except Exception as exc:
                    _logger.error('Lỗi gửi Telegram cho phiếu lương %s: %s', payroll.id, exc)
                    so_gui_loi += 1

            if so_gui_ok or so_gui_loi:
                telegram_line = '✓ Telegram: đã gửi %s thành công, %s lỗi' % (so_gui_ok, so_gui_loi)
            else:
                telegram_line = '• Telegram: không có phiếu lương mới để gửi thông báo'
        else:
            telegram_line = '• Telegram tự động: chưa bật (vào Cài đặt → Telegram để bật)'

        ket_qua_lines = [
            '✓ Tháng %s/%s' % (self.thang, self.nam),
            '✓ Đã chốt %s bản ghi chấm công → trạng thái: Đã chốt công' % so_ban_ghi_chot,
            '✓ %s' % message if message else '',
            telegram_line,
            '',
            'Luồng tự động hóa HRM → Chấm công → Tính lương đã hoàn tất.',
            'Vui lòng vào menu Tính lương → Bảng lương để kiểm tra và xác nhận.',
        ]
        self.ket_qua = '\n'.join(line for line in ket_qua_lines if line is not None)

        # Trả về action mở form wizard với kết quả
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'chot_cong_thang_wizard',
            'view_mode': 'form',
            'res_id': self.id,
            'target': 'new',
            'context': self.env.context,
        }

    def action_xem_bang_luong(self):
        """Mở danh sách bảng lương vừa tạo."""
        self.ensure_one()
        start_date, end_date = self._get_month_range()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Bảng lương tháng %s/%s' % (self.thang, self.nam),
            'res_model': 'bang_luong',
            'view_mode': 'tree,form',
            'domain': [
                ('thang', '=', self.thang),
                ('nam', '=', self.nam),
            ],
            'target': 'current',
        }

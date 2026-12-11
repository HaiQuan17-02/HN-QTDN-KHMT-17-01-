# -*- coding: utf-8 -*-
"""
Bảng lương tháng (đơn giản, dễ demo):
    - hr.payroll.month : đợt tính lương theo Tháng / Năm / Phòng ban
    - hr.payroll.line  : bảng lương từng nhân viên

Quy tắc tính lương (theo yêu cầu nghiệp vụ):
    Lương theo ngày   = Lương cơ bản / Số ngày công chuẩn (mặc định 26)
    Tổng lương        = Lương theo ngày × Số ngày đi làm
    Tổng phụ cấp      = tổng phụ cấp trong Cấu hình lương (ăn trưa, xăng xe, ...)
    Tiền phạt đi muộn = Số ngày đi muộn × 100.000 VNĐ/ngày
    Thực lãnh         = Tổng lương + Tổng phụ cấp - Tiền phạt
"""
import logging
from datetime import date

from odoo import api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

# Số ngày công chuẩn mặc định và mức phạt đi muộn (đồng/ngày)
STANDARD_WORK_DAYS = 26.0
LATE_FINE_PER_DAY = 100000.0

# Các trạng thái chấm công được tính là "có đi làm"
WORKING_STATUSES = ('di_lam', 'nua_ngay', 'di_muon', 've_som', 'thieu_cong', 'tang_ca')


def get_month_range(thang, nam):
    """Trả về (ngày đầu tháng, ngày đầu tháng sau) để lọc dữ liệu chấm công."""
    month, year = int(thang), int(nam)
    start = date(year, month, 1)
    end = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    return start, end


def fmt_vnd(amount):
    """Định dạng tiền VNĐ kiểu Việt Nam: 10.000.000 VNĐ"""
    return '{:,.0f}'.format(amount or 0.0).replace(',', '.') + ' VNĐ'


class HrPayrollMonth(models.Model):
    _name = 'hr.payroll.month'
    _description = 'Đợt tính lương tháng'
    _order = 'nam desc, thang desc, id desc'

    name = fields.Char(string='Tên đợt lương', compute='_compute_name', store=True)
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
    phong_ban_id = fields.Many2one(
        'don_vi',
        string='Phòng ban',
        help='Bỏ trống để tính lương cho toàn bộ công ty.',
    )
    line_ids = fields.One2many('hr.payroll.line', 'payroll_month_id', string='Bảng lương nhân viên')
    so_bang_luong = fields.Integer(string='Số bảng lương', compute='_compute_tong_hop')
    tong_thuc_linh = fields.Float(string='Tổng thực lãnh', compute='_compute_tong_hop')
    state = fields.Selection(
        [
            ('nhap', 'Nháp'),
            ('da_tinh', 'Đã tính'),
            ('xac_nhan', 'Đã xác nhận'),
            ('huy', 'Đã hủy'),
        ],
        string='Trạng thái',
        default='nhap',
        required=True,
    )
    ghi_chu = fields.Text(string='Ghi chú')

    @api.depends('thang', 'nam', 'phong_ban_id')
    def _compute_name(self):
        for record in self:
            ten = 'Bảng lương tháng %s/%s' % (record.thang or '?', record.nam or '?')
            if record.phong_ban_id:
                ten += ' - %s' % record.phong_ban_id.ten_don_vi
            record.name = ten

    @api.depends('line_ids', 'line_ids.thuc_linh')
    def _compute_tong_hop(self):
        for record in self:
            record.so_bang_luong = len(record.line_ids)
            record.tong_thuc_linh = sum(record.line_ids.mapped('thuc_linh'))

    # ------------------------------------------------------------------
    # Nút: Tính lương — tự động tạo bảng lương cho từng nhân viên
    # ------------------------------------------------------------------
    def action_tinh_luong(self):
        Line = self.env['hr.payroll.line']
        for record in self:
            # Lấy danh sách nhân viên đang làm việc (lọc theo phòng ban nếu có chọn)
            domain = [('trang_thai_lam_viec', '=', 'dang_lam_viec')]
            if record.phong_ban_id:
                domain.append(('phong_ban_id', '=', record.phong_ban_id.id))
            employees = self.env['nhan_vien'].search(domain)
            if not employees:
                raise UserError('Không tìm thấy nhân viên đang làm việc nào phù hợp. '
                                'Vui lòng kiểm tra lại Phòng ban đã chọn.')

            skipped = []
            for employee in employees:
                data = Line._get_salary_data(employee, record.thang, record.nam)
                if not data['has_config']:
                    # Nhân viên chưa có cấu hình lương → bỏ qua, ghi chú lại
                    skipped.append(employee.ho_va_ten)
                    continue
                # Idempotent: đã có line cho nhân viên này thì cập nhật lại (trừ khi đã xác nhận)
                existing = record.line_ids.filtered(lambda l: l.nhan_vien_id.id == employee.id)
                values = {
                    'payroll_month_id': record.id,
                    'nhan_vien_id': employee.id,
                    'thang': record.thang,
                    'nam': record.nam,
                    'state': 'da_tinh',
                    **{k: v for k, v in data.items() if k != 'has_config'},
                }
                if existing:
                    if existing[0].state == 'xac_nhan':
                        continue  # không đè lên bảng lương đã xác nhận
                    existing[0].write(values)
                else:
                    Line.create(values)

            if not record.line_ids:
                raise UserError('Không tạo được bảng lương nào. '
                                'Các nhân viên đều chưa có Cấu hình lương đang áp dụng.')
            note = ''
            if skipped:
                note = 'Bỏ qua (chưa có cấu hình lương): %s' % ', '.join(skipped)
            record.write({'state': 'da_tinh', 'ghi_chu': note or record.ghi_chu})
        return True

    # ------------------------------------------------------------------
    # Nút: Xác nhận toàn bộ — chuyển các line sang Đã xác nhận + gửi email
    # ------------------------------------------------------------------
    def action_xac_nhan(self):
        for record in self:
            if not record.line_ids:
                raise UserError('Chưa có bảng lương nào để xác nhận. Hãy bấm "Tính lương" trước.')
            record.line_ids.filtered(lambda l: l.state == 'da_tinh').action_xac_nhan()
            record.state = 'xac_nhan'
        return True

    def action_dat_ve_nhap(self):
        for record in self:
            record.line_ids.filtered(lambda l: l.state != 'huy').write({'state': 'nhap'})
            record.state = 'nhap'
        return True

    def action_huy(self):
        for record in self:
            record.line_ids.write({'state': 'huy'})
            record.state = 'huy'
        return True

    # Nút: In danh sách bảng lương (PDF toàn bộ line của đợt)
    def action_in_danh_sach(self):
        self.ensure_one()
        if not self.line_ids:
            raise UserError('Chưa có bảng lương nào để in. Hãy bấm "Tính lương" trước.')
        return self.env.ref('hr_ai_payroll_calendar.action_report_payroll_list').report_action(self.line_ids)


class HrPayrollLine(models.Model):
    _name = 'hr.payroll.line'
    _description = 'Bảng lương nhân viên (tháng)'
    _order = 'nam desc, thang desc, nhan_vien_id'

    ma_bang_luong = fields.Char(
        string='Mã bảng lương',
        default='Mới',
        readonly=True,
        copy=False,
    )
    payroll_month_id = fields.Many2one(
        'hr.payroll.month',
        string='Đợt tính lương',
        ondelete='cascade',
    )
    nhan_vien_id = fields.Many2one('nhan_vien', string='Nhân viên', required=True, ondelete='cascade')
    ma_nhan_vien = fields.Char(related='nhan_vien_id.ma_dinh_danh', string='Mã nhân viên', store=True)
    phong_ban_id = fields.Many2one(
        related='nhan_vien_id.phong_ban_id',
        string='Phòng ban',
        store=True,
    )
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

    luong_co_ban = fields.Float(string='Lương cơ bản')
    so_ngay_cong_chuan = fields.Float(string='Số ngày công chuẩn', default=STANDARD_WORK_DAYS)
    so_ngay_di_lam = fields.Float(string='Số ngày đi làm')
    luong_theo_ngay = fields.Float(string='Lương theo ngày')
    tong_luong = fields.Float(string='Tổng lương')
    tong_phu_cap = fields.Float(string='Tổng phụ cấp')
    so_ngay_di_muon = fields.Integer(string='Số ngày đi muộn')
    tien_phat_di_muon = fields.Float(string='Tiền phạt đi muộn')
    thuc_linh = fields.Float(string='Thực lãnh')
    state = fields.Selection(
        [
            ('nhap', 'Nháp'),
            ('da_tinh', 'Đã tính'),
            ('xac_nhan', 'Đã xác nhận'),
            ('huy', 'Đã hủy'),
        ],
        string='Trạng thái',
        default='nhap',
        required=True,
    )
    email_trang_thai = fields.Selection(
        [
            ('chua_gui', 'Chưa gửi'),
            ('da_gui', 'Đã gửi'),
            ('loi', 'Gửi lỗi'),
        ],
        string='Email thông báo',
        default='chua_gui',
        readonly=True,
    )
    ghi_chu = fields.Text(string='Ghi chú')

    _sql_constraints = [
        (
            'uniq_payroll_line',
            'unique(payroll_month_id, nhan_vien_id, thang, nam)',
            'Mỗi nhân viên chỉ có một bảng lương trong một đợt tính lương.',
        ),
    ]

    @api.model_create_multi
    def create(self, vals_list):
        # Cấp mã bảng lương tự động từ ir.sequence: BL/2026/0001
        for vals in vals_list:
            if not vals.get('ma_bang_luong') or vals['ma_bang_luong'] == 'Mới':
                vals['ma_bang_luong'] = self.env['ir.sequence'].next_by_code('hr.payroll.line') or 'Mới'
        return super().create(vals_list)

    # ------------------------------------------------------------------
    # Hàm tính lương dùng chung (cho nút Tính lương và Chatbot tính lương)
    # ------------------------------------------------------------------
    @api.model
    def _get_salary_data(self, nhan_vien, thang, nam):
        """
        Tính toàn bộ số liệu lương của 1 nhân viên trong tháng từ dữ liệu thật:
            - Chấm công (module cham_cong_tinh_luong)
            - Cấu hình lương (luong_co_ban, phụ cấp)
        Dùng sudo() vì caller đã kiểm soát quyền (nhân viên chỉ hỏi lương của mình).
        """
        start_date, end_date = get_month_range(thang, nam)

        # 1. Dữ liệu chấm công trong tháng (bỏ các bản ghi đã hủy)
        attendances = self.env['cham_cong'].sudo().search([
            ('nhan_vien_id', '=', nhan_vien.id),
            ('ngay_cham_cong', '>=', start_date),
            ('ngay_cham_cong', '<', end_date),
            ('state', '!=', 'huy'),
        ])
        working = attendances.filtered(lambda a: a.trang_thai in WORKING_STATUSES)
        so_ngay_di_lam = round(sum(working.mapped('so_ngay_cong')), 2)
        so_ngay_di_muon = len(attendances.filtered(lambda a: a.trang_thai == 'di_muon'))

        # 2. Cấu hình lương đang áp dụng (mới nhất)
        config = self.env['cau_hinh_luong'].sudo().search([
            ('nhan_vien_id', '=', nhan_vien.id),
            ('trang_thai', '=', 'dang_ap_dung'),
        ], order='ngay_bat_dau desc, id desc', limit=1)

        luong_co_ban = config.luong_co_ban if config else 0.0
        so_ngay_chuan = (config.so_ngay_cong_chuan if config else 0.0) or STANDARD_WORK_DAYS
        tong_phu_cap = config.tong_phu_cap if config else 0.0

        # 3. Áp dụng công thức tính lương
        luong_theo_ngay = round(luong_co_ban / so_ngay_chuan, 0) if so_ngay_chuan else 0.0
        tong_luong = round(luong_theo_ngay * so_ngay_di_lam, 0)
        tien_phat = round(so_ngay_di_muon * LATE_FINE_PER_DAY, 0)
        thuc_linh = round(tong_luong + tong_phu_cap - tien_phat, 0)

        return {
            'has_config': bool(config),
            'luong_co_ban': luong_co_ban,
            'so_ngay_cong_chuan': so_ngay_chuan,
            'so_ngay_di_lam': so_ngay_di_lam,
            'luong_theo_ngay': luong_theo_ngay,
            'tong_luong': tong_luong,
            'tong_phu_cap': tong_phu_cap,
            'so_ngay_di_muon': so_ngay_di_muon,
            'tien_phat_di_muon': tien_phat,
            'thuc_linh': thuc_linh,
        }

    # ------------------------------------------------------------------
    # Các nút chức năng trên từng bảng lương
    # ------------------------------------------------------------------
    def action_tinh_luong(self):
        """Tính (lại) lương cho bảng lương này từ dữ liệu chấm công thật."""
        for record in self:
            if record.state == 'xac_nhan':
                raise UserError('Bảng lương đã xác nhận, không thể tính lại. Hãy "Đặt về nháp" trước.')
            data = record._get_salary_data(record.nhan_vien_id, record.thang, record.nam)
            if not data['has_config']:
                raise UserError('Nhân viên %s chưa có Cấu hình lương đang áp dụng.'
                                % record.nhan_vien_id.ho_va_ten)
            data.pop('has_config')
            record.write({**data, 'state': 'da_tinh'})
        return True

    def action_xac_nhan(self):
        """Xác nhận bảng lương + gửi email thông báo cho nhân viên (nếu bật)."""
        for record in self:
            if record.state not in ('da_tinh', 'nhap'):
                continue
            record.state = 'xac_nhan'
            record._gui_email_thong_bao_luong()
        return True

    def action_dat_ve_nhap(self):
        self.write({'state': 'nhap'})
        return True

    def action_huy(self):
        self.write({'state': 'huy'})
        return True

    def action_in_bang_luong(self):
        """In PDF bảng lương của riêng bản ghi này."""
        self.ensure_one()
        return self.env.ref('hr_ai_payroll_calendar.action_report_payroll_list').report_action(self)

    # ------------------------------------------------------------------
    # Email thông báo bảng lương (dùng SMTP + notification.service có sẵn)
    # ------------------------------------------------------------------
    def _gui_email_thong_bao_luong(self):
        """Gửi email cho nhân viên khi bảng lương được xác nhận.
        Gửi lỗi → lưu trạng thái 'loi', KHÔNG làm crash hệ thống."""
        ICP = self.env['ir.config_parameter'].sudo()
        enabled = (ICP.get_param('payroll_notification_enabled') or '').lower() in ('true', '1', 'yes')
        if not enabled:
            return  # tính năng thông báo bảng lương đang tắt

        notifier = self.env['notification.service']
        for record in self:
            if not record.nhan_vien_id.email:
                record.email_trang_thai = 'loi'
                _logger.warning('[Bảng lương] Nhân viên %s chưa có email.', record.nhan_vien_id.ho_va_ten)
                continue
            subject = '[Odoo] Bảng lương tháng %s/%s đã được xác nhận' % (record.thang, record.nam)
            body = (
                'Xin chào %s,\n\n'
                'Bảng lương %s của bạn đã được xác nhận:\n'
                '- Lương cơ bản: %s\n'
                '- Số ngày đi làm: %.2f ngày\n'
                '- Lương theo ngày: %s\n'
                '- Tổng lương: %s\n'
                '- Tổng phụ cấp: %s\n'
                '- Số ngày đi muộn: %s (phạt %s)\n'
                '- THỰC LÃNH: %s\n\n'
                'Vui lòng đăng nhập hệ thống để xem chi tiết.'
            ) % (
                record.nhan_vien_id.ho_va_ten,
                record.ma_bang_luong,
                fmt_vnd(record.luong_co_ban),
                record.so_ngay_di_lam,
                fmt_vnd(record.luong_theo_ngay),
                fmt_vnd(record.tong_luong),
                fmt_vnd(record.tong_phu_cap),
                record.so_ngay_di_muon,
                fmt_vnd(record.tien_phat_di_muon),
                fmt_vnd(record.thuc_linh),
            )
            result = notifier.send_email_notification(subject, body, record.nhan_vien_id.email)
            record.email_trang_thai = 'da_gui' if result.get('ok') else 'loi'

    # Helper định dạng tiền dùng trong report QWeb: <span t-esc="doc.fmt_vnd(doc.thuc_linh)"/>
    def fmt_vnd(self, amount):
        return fmt_vnd(amount)

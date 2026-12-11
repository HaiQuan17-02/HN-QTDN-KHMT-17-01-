# -*- coding: utf-8 -*-
"""Lịch cuộc họp / lịch làm việc — hiển thị dạng Calendar (ngày/tuần/tháng/năm)."""
import calendar as py_calendar
import logging
from datetime import date

from odoo import api, fields, models
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)

# Các group được xem chi tiết/mở danh sách từ panel thông báo chấm công
PANEL_MANAGER_GROUPS = [
    'cham_cong_tinh_luong.group_cham_cong_nhan_su',
    'cham_cong_tinh_luong.group_cham_cong_ke_toan',
    'cham_cong_tinh_luong.group_cham_cong_quan_tri',
    'base.group_system',
]

# Màu hiển thị trên calendar theo loại lịch (số màu chuẩn của Odoo calendar 0-11)
LOAI_LICH_COLOR = {
    'hop': 1,               # đỏ nhạt
    'cong_viec': 4,         # xanh dương nhạt
    'chot_cong': 3,         # vàng
    'thanh_toan_luong': 10, # xanh lá
    'su_kien_phong_ban': 6, # hồng
    'khac': 8,              # tím than
}


class HrMeetingCalendar(models.Model):
    _name = 'hr.meeting.calendar'
    _description = 'Lịch cuộc họp'
    _order = 'thoi_gian_bat_dau desc'

    name = fields.Char(string='Tiêu đề cuộc họp', required=True)
    loai_lich = fields.Selection(
        [
            ('hop', 'Họp'),
            ('cong_viec', 'Công việc'),
            ('chot_cong', 'Chốt công'),
            ('thanh_toan_luong', 'Thanh toán lương'),
            ('su_kien_phong_ban', 'Sự kiện phòng ban'),
            ('khac', 'Khác'),
        ],
        string='Loại lịch',
        required=True,
        default='hop',
    )
    thoi_gian_bat_dau = fields.Datetime(string='Thời gian bắt đầu', required=True)
    thoi_gian_ket_thuc = fields.Datetime(string='Thời gian kết thúc', required=True)
    ca_ngay = fields.Boolean(string='Cả ngày')
    nhan_vien_phu_trach_id = fields.Many2one('nhan_vien', string='Nhân viên phụ trách')
    phong_ban_id = fields.Many2one('don_vi', string='Phòng ban')
    nguoi_tham_du_ids = fields.Many2many(
        'nhan_vien',
        'hr_meeting_attendee_rel',
        'meeting_id',
        'nhan_vien_id',
        string='Người tham dự',
    )
    dia_diem = fields.Char(string='Địa điểm')
    noi_dung = fields.Text(string='Nội dung')
    state = fields.Selection(
        [
            ('du_kien', 'Dự kiến'),
            ('xac_nhan', 'Đã xác nhận'),
            ('hoan_thanh', 'Hoàn thành'),
            ('huy', 'Đã hủy'),
        ],
        string='Trạng thái',
        default='du_kien',
        required=True,
    )
    ghi_chu = fields.Text(string='Ghi chú')
    # Màu hiển thị trên calendar (tự tính theo loại lịch)
    mau_sac = fields.Integer(string='Màu', compute='_compute_mau_sac', store=True)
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

    @api.depends('loai_lich')
    def _compute_mau_sac(self):
        for record in self:
            record.mau_sac = LOAI_LICH_COLOR.get(record.loai_lich, 8)

    @api.constrains('thoi_gian_bat_dau', 'thoi_gian_ket_thuc')
    def _check_thoi_gian(self):
        for record in self:
            if record.thoi_gian_bat_dau and record.thoi_gian_ket_thuc \
                    and record.thoi_gian_ket_thuc < record.thoi_gian_bat_dau:
                raise ValidationError('Thời gian kết thúc phải sau thời gian bắt đầu.')

    # ------------------------------------------------------------------
    # Nút trạng thái
    # ------------------------------------------------------------------
    def action_xac_nhan(self):
        """Xác nhận lịch họp + gửi email thông báo cho người tham dự (nếu bật)."""
        for record in self:
            record.state = 'xac_nhan'
            record._gui_email_thong_bao_hop()
        return True

    def action_hoan_thanh(self):
        self.write({'state': 'hoan_thanh'})
        return True

    def action_huy(self):
        self.write({'state': 'huy'})
        return True

    def action_dat_ve_du_kien(self):
        self.write({'state': 'du_kien'})
        return True

    # ------------------------------------------------------------------
    # Liên kết module chấm công / tính lương theo loại lịch
    # ------------------------------------------------------------------
    def action_mo_cham_cong(self):
        """Lịch 'Chốt công' → mở dữ liệu chấm công của tháng diễn ra sự kiện."""
        self.ensure_one()
        ngay = fields.Datetime.context_timestamp(self, self.thoi_gian_bat_dau).date()
        action = self.env.ref('cham_cong_tinh_luong.action_cham_cong').sudo().read()[0]
        action['domain'] = [
            ('ngay_cham_cong', '>=', ngay.replace(day=1)),
            ('ngay_cham_cong', '<=', ngay),
        ]
        return action

    def action_mo_bang_luong(self):
        """Lịch 'Thanh toán lương' → mở bảng lương tháng của sự kiện."""
        self.ensure_one()
        ngay = fields.Datetime.context_timestamp(self, self.thoi_gian_bat_dau).date()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Bảng lương tháng %s/%s' % (ngay.month, ngay.year),
            'res_model': 'hr.payroll.line',
            'view_mode': 'tree,form',
            'domain': [('thang', '=', str(ngay.month)), ('nam', '=', ngay.year)],
        }

    # ==================================================================
    # PANEL "THÔNG BÁO CHẤM CÔNG" bên phải màn hình Lịch
    # (JS gọi RPC 2 method dưới đây; số liệu lấy từ helper dùng chung
    #  của model cham_cong nên luôn khớp với dashboard/danh sách)
    # ==================================================================
    @api.model
    def _panel_user_is_manager(self):
        return any(self.env.user.has_group(g) for g in PANEL_MANAGER_GROUPS)

    @api.model
    def _panel_get_payday(self, thang, nam):
        """Ngày tính lương/chốt công của tháng: ƯU TIÊN đọc từ lịch họp loại
        'Chốt công'/'Thanh toán lương'; không có thì mặc định ngày cuối tháng."""
        start = date(int(nam), int(thang), 1)
        last_day = py_calendar.monthrange(int(nam), int(thang))[1]
        end = date(int(nam), int(thang), last_day)
        meeting = self.sudo().search([
            ('loai_lich', 'in', ['chot_cong', 'thanh_toan_luong']),
            ('state', '!=', 'huy'),
            ('thoi_gian_bat_dau', '>=', '%s 00:00:00' % start),
            ('thoi_gian_bat_dau', '<=', '%s 23:59:59' % end),
        ], order='thoi_gian_bat_dau asc', limit=1)
        if meeting:
            local_dt = fields.Datetime.context_timestamp(meeting, meeting.thoi_gian_bat_dau)
            return {
                'date_str': local_dt.strftime('%d/%m/%Y'),
                'source': meeting.name,
                'meeting_id': meeting.id,
            }
        return {
            'date_str': end.strftime('%d/%m/%Y'),
            'source': 'Cuối tháng (mặc định)',
            'meeting_id': False,
        }

    @api.model
    def get_attendance_panel_stats(self, thang, nam):
        """Số liệu cho panel: đếm bản ghi chấm công bất thường của ĐÚNG tháng
        đang xem trên lịch (không lấy toàn bộ dữ liệu). Dữ liệu thật, không hard-code."""
        Att = self.env['cham_cong'].sudo()
        stats = Att._get_attendance_warning_stats(str(int(thang)), int(nam))
        counts = {s['status']: s['count'] for s in stats}
        can_manage = self._panel_user_is_manager()

        # 3-5 thông báo gần nhất (chỉ HR/Kế toán/Quản trị thấy chi tiết tên người)
        recent = []
        if can_manage:
            status_labels = dict(Att.WARNING_STATUS_LABELS)
            records = Att.search(
                Att._get_attendance_warning_domain(str(int(thang)), int(nam)),
                order='ngay_cham_cong desc, id desc', limit=5,
            )
            recent = [{
                'ten': r.nhan_vien_id.ho_va_ten or '',
                'ngay': r.ngay_cham_cong.strftime('%d/%m') if r.ngay_cham_cong else '',
                'trang_thai': status_labels.get(r.trang_thai, r.trang_thai),
                'status_key': r.trang_thai,
            } for r in records]

        return {
            'thang': int(thang),
            'nam': int(nam),
            'late': counts.get('di_muon', 0),
            'early': counts.get('ve_som', 0),
            'absent': counts.get('nghi_khong_phep', 0),
            'missing': counts.get('thieu_cong', 0),
            'total_warnings': sum(counts.values()),
            'payday': self._panel_get_payday(thang, nam),
            'can_manage': can_manage,
            'recent': recent,
        }

    # Map trạng thái chấm công -> màu hiển thị trên panel theo ngày
    # (key selection thực tế của model cham_cong, đã kiểm tra trong _fields)
    DAY_STATUS_COLORS = {
        'di_lam': 'green',        # đúng giờ
        'tang_ca': 'green',
        'di_muon': 'red',
        've_som': 'yellow',
        'thieu_cong': 'purple',
        'nua_ngay': 'blue',
        'nghi': 'gray',           # các loại vắng mặt
        'nghi_co_phep': 'gray',
        'nghi_khong_phep': 'gray',
    }

    @api.model
    def get_attendance_day_data(self, date_str):
        """Dữ liệu chấm công của MỘT NGÀY (panel cập nhật khi click ngày trên lịch).

        Input: date_str dạng 'YYYY-MM-DD'.
        Output: {date, date_display, summary{...}, records[...], can_manage}
        Phân quyền: HR/Kế toán/Quản trị thấy toàn bộ; nhân viên thường chỉ
        thấy bản ghi của chính mình.
        """
        day = fields.Date.from_string(date_str)
        can_manage = self._panel_user_is_manager()
        Att = self.env['cham_cong'].sudo()

        domain = [('ngay_cham_cong', '=', day), ('state', '!=', 'huy')]
        if not can_manage:
            # Nhân viên thường: chỉ xem chấm công của chính mình
            domain.append(('nhan_vien_id.user_id', '=', self.env.uid))
        records = Att.search(domain, order='gio_vao asc, id asc')

        status_labels = dict(Att._fields['trang_thai'].selection)
        record_data = []
        summary = {'total': 0, 'on_time': 0, 'late': 0, 'early_leave': 0,
                   'absent': 0, 'missing': 0}
        for rec in records:
            status = rec.trang_thai
            summary['total'] += 1
            if status in ('di_lam', 'tang_ca'):
                summary['on_time'] += 1
            elif status == 'di_muon':
                summary['late'] += 1
            elif status == 've_som':
                summary['early_leave'] += 1
            elif status in ('nghi', 'nghi_co_phep', 'nghi_khong_phep'):
                summary['absent'] += 1
            elif status == 'thieu_cong':
                summary['missing'] += 1
            record_data.append({
                'id': rec.id,
                'employee_name': rec.nhan_vien_id.ho_va_ten or '',
                'department': rec.phong_ban_id.ten_don_vi or 'Chưa có phòng ban',
                # _format_local_time trả 'HH:MM' theo giờ công ty, hoặc 'Chưa có'
                'check_in': rec._format_local_time(rec.gio_vao),
                'check_out': rec._format_local_time(rec.gio_ra),
                'status_key': status,
                'status_label': ('Đi làm đúng giờ' if status == 'di_lam'
                                 else status_labels.get(status, status)),
                'color': self.DAY_STATUS_COLORS.get(status, 'neutral'),
                'note': rec.ly_do_di_muon or rec.ghi_chu or '',
            })

        return {
            'date': date_str,
            'date_display': day.strftime('%d/%m/%Y'),
            'summary': summary,
            'records': record_data,
            'can_manage': can_manage,
        }

    @api.model
    def get_attendance_panel_full(self, date_str, thang, nam):
        """Gộp 1 RPC cho panel: dữ liệu NGÀY được chọn + tổng quan THÁNG đang xem."""
        return {
            'day': self.get_attendance_day_data(date_str),
            'month': self.get_attendance_panel_stats(thang, nam),
        }

    @api.model
    def get_attendance_panel_action(self, kind, thang, nam):
        """Action khi bấm card: mở danh sách CÙNG DOMAIN với số liệu trên card."""
        if not self._panel_user_is_manager():
            return False  # nhân viên thường: card không mở danh sách
        Att = self.env['cham_cong']
        thang_s, nam_i = str(int(thang)), int(nam)
        kind_statuses = {
            'late': ['di_muon'],
            'early': ['ve_som'],
            'absent': ['nghi_khong_phep'],
            'warnings': None,  # toàn bộ bất thường
        }
        if kind in kind_statuses:
            domain = Att._get_attendance_warning_domain(thang_s, nam_i, kind_statuses[kind])
            titles = {'late': 'Đi muộn', 'early': 'Về sớm', 'absent': 'Vắng không phép',
                      'warnings': 'Chấm công bất thường'}
            return {
                'type': 'ir.actions.act_window',
                'name': '%s tháng %s/%s' % (titles[kind], thang_s, nam_i),
                'res_model': 'cham_cong',
                'view_mode': 'tree,form',
                'domain': domain,
            }
        if kind == 'payday':
            payday = self._panel_get_payday(thang, nam)
            if payday['meeting_id']:
                return {
                    'type': 'ir.actions.act_window',
                    'name': 'Lịch chốt công / tính lương',
                    'res_model': 'hr.meeting.calendar',
                    'view_mode': 'form',
                    'res_id': payday['meeting_id'],
                }
            return {
                'type': 'ir.actions.act_window',
                'name': 'Bảng lương tháng %s/%s' % (thang_s, nam_i),
                'res_model': 'bang_luong',
                'view_mode': 'tree,form',
                'domain': [('thang', '=', thang_s), ('nam', '=', nam_i)],
            }
        return False

    # ------------------------------------------------------------------
    # Email thông báo lịch họp
    # ------------------------------------------------------------------
    def _gui_email_thong_bao_hop(self):
        """Gửi email cho từng người tham dự có email.
        Gửi lỗi → lưu trạng thái 'loi', KHÔNG crash hệ thống."""
        ICP = self.env['ir.config_parameter'].sudo()
        enabled = (ICP.get_param('meeting_notification_enabled') or '').lower() in ('true', '1', 'yes')
        if not enabled:
            return  # tính năng thông báo lịch họp đang tắt

        notifier = self.env['notification.service']
        loai_labels = dict(self._fields['loai_lich'].selection)
        for record in self:
            attendees = record.nguoi_tham_du_ids.filtered(lambda e: e.email)
            if not attendees:
                record.email_trang_thai = 'loi'
                _logger.warning('[Lịch họp] "%s" không có người tham dự nào có email.', record.name)
                continue

            start_local = fields.Datetime.context_timestamp(record, record.thoi_gian_bat_dau)
            end_local = fields.Datetime.context_timestamp(record, record.thoi_gian_ket_thuc)
            subject = '[Odoo] Thông báo lịch họp: %s' % record.name
            body = (
                'THÔNG BÁO LỊCH HỌP\n\n'
                'Tiêu đề: %s\n'
                'Loại lịch: %s\n'
                'Bắt đầu: %s\n'
                'Kết thúc: %s\n'
                'Địa điểm: %s\n'
                'Phụ trách: %s\n'
                'Nội dung: %s\n\n'
                'Vui lòng tham dự đúng giờ.'
            ) % (
                record.name,
                loai_labels.get(record.loai_lich, ''),
                start_local.strftime('%H:%M %d/%m/%Y'),
                end_local.strftime('%H:%M %d/%m/%Y'),
                record.dia_diem or 'Chưa xác định',
                record.nhan_vien_phu_trach_id.ho_va_ten or 'Chưa phân công',
                record.noi_dung or '',
            )

            all_ok = True
            for attendee in attendees:
                result = notifier.send_email_notification(subject, body, attendee.email)
                if not result.get('ok'):
                    all_ok = False
            record.email_trang_thai = 'da_gui' if all_ok else 'loi'

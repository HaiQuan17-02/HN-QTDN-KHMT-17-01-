# -*- coding: utf-8 -*-

import logging
from datetime import datetime, timedelta, time

import pytz

from odoo import api, fields, models
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)

DEFAULT_TIMEZONE = 'Asia/Ho_Chi_Minh'
SHIFT_STANDARD_HOURS = {
    'hanh_chinh': 8.0,
    'sang': 8.0,
    'chieu': 8.0,
    'toi': 8.0,
}
# Giờ bắt đầu ca theo giờ địa phương, dùng để tính số phút đi muộn
SHIFT_START_HOURS = {
    'hanh_chinh': 8.0,
    'sang': 6.0,
    'chieu': 14.0,
    'toi': 22.0,
}
# Giờ kết thúc ca theo giờ địa phương, dùng để phát hiện về sớm
SHIFT_END_HOURS = {
    'hanh_chinh': 17.0,
    'sang': 14.0,
    'chieu': 22.0,
    'toi': 30.0,
}
# Các trạng thái nghỉ/đặc thù do người dùng chọn thủ công — KHÔNG tự tính đè
MANUAL_STATUSES = ('nghi', 'nghi_co_phep', 'nghi_khong_phep', 'nua_ngay', 'tang_ca')
# Sự kiện + cờ chống gửi lặp tương ứng với từng trạng thái bất thường
STATUS_EVENT_MAP = {
    'di_muon': ('attendance_late', 'late_notification_sent'),
    'thieu_cong': ('attendance_missing', 'missing_notification_sent'),
    've_som': ('attendance_early_leave', 'early_leave_notification_sent'),
}


class ChamCong(models.Model):
    _name = 'cham_cong'
    _inherit = ['nhan_vien_thong_tin.mixin']
    _description = 'Chấm công'
    _order = 'ngay_cham_cong desc, gio_vao desc, id desc'

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        if 'nhan_vien_id' in fields_list and not res.get('nhan_vien_id'):
            employee = self.env['nhan_vien'].search(
                [('user_id', '=', self.env.user.id)], limit=1
            )
            if employee:
                res['nhan_vien_id'] = employee.id
        return res

    nhan_vien_id = fields.Many2one(
        'nhan_vien',
        string='Nhân viên',
        required=True,
        ondelete='cascade',
    )
    ma_nhan_vien = fields.Char(
        string='Mã nhân viên',
        related='nhan_vien_id.ma_dinh_danh',
        store=True,
        readonly=True,
    )
    ngay_cham_cong = fields.Date(
        string='Ngày chấm công',
        required=True,
        default=lambda self: fields.Date.context_today(self),
    )
    ca_lam_viec = fields.Selection(
        [
            ('hanh_chinh', 'Hành chính'),
            ('sang', 'Ca sáng'),
            ('chieu', 'Ca chiều'),
            ('toi', 'Ca tối'),
        ],
        string='Ca làm việc',
        required=True,
        default='hanh_chinh',
    )
    gio_vao = fields.Datetime(string='Giờ vào (đầy đủ)')
    gio_ra = fields.Datetime(string='Giờ ra (đầy đủ)')
    # ------------------------------------------------------------------
    # Field nhập GIỜ THUẦN (widget float_time): người dùng chọn "Ngày chấm công"
    # một lần, sau đó chỉ nhập 08:15 / 17:30 — không phải chọn lại ngày trong
    # datetime picker. Hệ thống tự ghép ngày + giờ thành Datetime (múi giờ VN).
    # Quy ước: 0.0 = chưa nhập giờ.
    # ------------------------------------------------------------------
    gio_vao_float = fields.Float(
        string='Giờ vào',
        compute='_compute_gio_vao_float',
        inverse='_inverse_gio_float',
        digits=(16, 2),
        help='Chỉ nhập giờ:phút (ví dụ 08:15). Ngày lấy từ "Ngày chấm công".',
    )
    gio_ra_float = fields.Float(
        string='Giờ ra',
        compute='_compute_gio_ra_float',
        inverse='_inverse_gio_float',
        digits=(16, 2),
        help='Chỉ nhập giờ:phút (ví dụ 17:30). Ngày lấy từ "Ngày chấm công".',
    )
    so_gio_lam = fields.Float(
        string='Số giờ làm',
        compute='_compute_so_gio_lam',
        store=True,
        digits=(16, 2),
    )
    so_gio_tang_ca = fields.Float(
        string='Số giờ tăng ca',
        compute='_compute_so_gio_tang_ca',
        store=True,
        digits=(16, 2),
    )
    loai_cong = fields.Selection(
        [
            ('cong_thuong', 'Công thường'),
            ('cong_phep', 'Công phép'),
            ('cong_khong_luong', 'Công không lương'),
            ('cong_tang_ca', 'Công tăng ca'),
        ],
        string='Loại công',
        required=True,
        default='cong_thuong',
    )
    ly_do_di_muon = fields.Text(string='Lý do đi muộn')
    trang_thai = fields.Selection(
        [
            ('di_lam', 'Đi làm'),
            ('nua_ngay', 'Nửa ngày'),
            ('nghi_co_phep', 'Nghỉ có phép'),
            ('nghi_khong_phep', 'Nghỉ không phép'),
            ('di_muon', 'Đi muộn'),
            ('ve_som', 'Về sớm'),
            ('thieu_cong', 'Thiếu công'),
            ('nghi', 'Nghỉ'),
            ('tang_ca', 'Tăng ca'),
        ],
        string='Trạng thái công',
        required=True,
        default='di_lam',
        help='Trạng thái được hệ thống TỰ TÍNH từ giờ vào/giờ ra. '
             'Chỉ chọn thủ công với các trạng thái nghỉ, nửa ngày, tăng ca.',
    )
    so_ngay_cong = fields.Float(
        string='Số ngày công quy đổi',
        compute='_compute_so_ngay_cong',
        store=True,
        digits=(16, 2),
    )
    state = fields.Selection(
        [
            ('nhap', 'Nháp'),
            ('xac_nhan', 'Đã xác nhận'),
            ('huy', 'Hủy'),
        ],
        string='Trạng thái',
        required=True,
        default='nhap',
    )
    ghi_chu = fields.Text(string='Ghi chú')
    auto_update_status = fields.Boolean(
        string='Tự tính trạng thái theo giờ',
        default=True,
        help='Bật (mặc định): hệ thống tự xác định Đi làm / Đi muộn / Về sớm / '
             'Thiếu công từ giờ vào - giờ ra; sửa giờ là trạng thái đổi theo ngay. '
             'Tắt: giữ nguyên trạng thái do người dùng chọn thủ công, hệ thống '
             'không ghi đè. Các trạng thái Nghỉ / Nửa ngày / Tăng ca luôn được '
             'tôn trọng vì không suy ra được từ giờ.',
    )
    notification_sent = fields.Boolean(string='Đã gửi cảnh báo', default=False)
    # Cờ chống gửi lặp riêng cho từng loại cảnh báo
    late_notification_sent = fields.Boolean(string='Đã gửi cảnh báo đi muộn', default=False)
    missing_notification_sent = fields.Boolean(string='Đã gửi cảnh báo thiếu công', default=False)
    early_leave_notification_sent = fields.Boolean(string='Đã gửi cảnh báo về sớm', default=False)
    # Theo dõi chi tiết TỪNG KÊNH cho cảnh báo đi muộn (phục vụ demo + gửi lại)
    late_email_sent = fields.Boolean(
        string='Đã gửi email cảnh báo đi muộn', default=False, readonly=True, copy=False)
    late_telegram_sent = fields.Boolean(
        string='Đã gửi Telegram cảnh báo đi muộn', default=False, readonly=True, copy=False)
    late_warning_sent_at = fields.Datetime(
        string='Thời gian gửi cảnh báo đi muộn', readonly=True, copy=False)

    @api.depends('gio_vao', 'gio_ra', 'trang_thai', 'ca_lam_viec')
    def _compute_so_gio_lam(self):
        for record in self:
            if record.trang_thai in ('nghi', 'nghi_co_phep', 'nghi_khong_phep'):
                record.so_gio_lam = 0.0
            elif record.gio_vao and record.gio_ra and record.gio_ra >= record.gio_vao:
                delta = record.gio_ra - record.gio_vao
                hours = delta.total_seconds() / 3600.0
                if record.ca_lam_viec == 'hanh_chinh':
                    local_in = record._utc_to_local(record.gio_vao)
                    local_out = record._utc_to_local(record.gio_ra)
                    lunch_start = local_in.replace(hour=12, minute=0, second=0, microsecond=0)
                    lunch_end = lunch_start + timedelta(hours=1)
                    overlap = max(0, (min(local_out, lunch_end) - max(local_in, lunch_start)).total_seconds())
                    hours -= overlap / 3600.0
                record.so_gio_lam = round(max(0, hours), 2)
            else:
                record.so_gio_lam = 0.0

    @api.depends('so_gio_lam', 'ca_lam_viec')
    def _compute_so_gio_tang_ca(self):
        for record in self:
            std_hours = SHIFT_STANDARD_HOURS.get(record.ca_lam_viec, 8.0)
            if record.so_gio_lam > std_hours:
                record.so_gio_tang_ca = round(record.so_gio_lam - std_hours, 2)
            else:
                record.so_gio_tang_ca = 0.0

    @api.depends('trang_thai')
    def _compute_so_ngay_cong(self):
        for record in self:
            if record.trang_thai == 'nua_ngay':
                record.so_ngay_cong = 0.5
            elif record.trang_thai in ('nghi', 'nghi_co_phep', 'nghi_khong_phep'):
                record.so_ngay_cong = 0.0
            else:
                record.so_ngay_cong = 1.0

    def action_xac_nhan(self):
        """Xác nhận bản ghi: KHÔNG đổi trạng thái công (đi muộn giữ nguyên đi muộn);
        nếu bản ghi bất thường (đi muộn/thiếu công/về sớm) chưa gửi cảnh báo thì gửi."""
        self.write({'state': 'xac_nhan'})
        if not self.env.context.get('skip_attendance_alert'):
            self._send_attendance_alert()
        return True

    def action_draft(self):
        self.write({'state': 'nhap'})

    def action_huy(self):
        self.write({'state': 'huy'})

    @api.constrains('nhan_vien_id', 'ngay_cham_cong', 'ca_lam_viec')
    def _check_unique_cham_cong(self):
        for record in self:
            if not record.nhan_vien_id or not record.ngay_cham_cong or not record.ca_lam_viec:
                continue
            domain = [
                ('id', '!=', record.id),
                ('nhan_vien_id', '=', record.nhan_vien_id.id),
                ('ngay_cham_cong', '=', record.ngay_cham_cong),
                ('ca_lam_viec', '=', record.ca_lam_viec),
            ]
            if self.search(domain, limit=1):
                raise ValidationError('Một nhân viên không được có 2 bản ghi chấm công cùng ngày và cùng ca làm việc.')

    @api.constrains('trang_thai', 'ly_do_di_muon')
    def _check_ly_do_di_muon(self):
        for record in self:
            if record.trang_thai == 'di_muon' and not record.ly_do_di_muon:
                raise ValidationError('Nếu đi muộn thì phải nhập lý do đi muộn.')

    @api.model
    def _local_datetime_to_utc_naive(self, day_value, hour_value):
        """Convert a local date + time string into a UTC-naive datetime for storage."""
        if not day_value or not hour_value:
            return False
        if isinstance(day_value, str):
            day_value = fields.Date.from_string(day_value)
        try:
            hh, mm = (hour_value.strip().split(':') + ['0'])[:2]
            local_dt = datetime(day_value.year, day_value.month, day_value.day, int(hh), int(mm))
        except (ValueError, TypeError):
            return False
        tz_name = self.env.user.tz or self.env.context.get('tz') or DEFAULT_TIMEZONE
        try:
            tz = pytz.timezone(tz_name)
        except Exception:  # noqa: BLE001
            tz = pytz.timezone(DEFAULT_TIMEZONE)
        localized = tz.localize(local_dt, is_dst=None)
        return localized.astimezone(pytz.UTC).replace(tzinfo=None)

    @api.constrains('gio_vao', 'gio_ra')
    def _check_gio_ra_sau_gio_vao(self):
        for record in self:
            if record.gio_vao and record.gio_ra and record.gio_ra < record.gio_vao:
                raise ValidationError('Giờ ra phải lớn hơn hoặc bằng giờ vào.')

    # ==================================================================
    # Thông báo cảnh báo tự động (Telegram + Email)
    # ==================================================================
    @api.model
    def _get_company_timezone(self):
        """Múi giờ CÔNG TY dùng cho nghiệp vụ chấm công (giờ ca, đi muộn, về sớm).
        KHÔNG dùng múi giờ của user đang thao tác — nếu không, user/cron có timezone
        khác (vd Brussels) sẽ phân loại sai toàn bộ trạng thái công.
        Cấu hình qua ir.config_parameter: attendance_timezone (mặc định Asia/Ho_Chi_Minh)."""
        tz_name = self.env['ir.config_parameter'].sudo().get_str(
            'attendance_timezone', DEFAULT_TIMEZONE,
        )
        try:
            return pytz.timezone(tz_name)
        except Exception:  # noqa: BLE001
            return pytz.timezone(DEFAULT_TIMEZONE)

    def _utc_to_local(self, dt_value):
        """Chuyển datetime UTC-naive sang GIỜ CÔNG TY (không phải giờ user)."""
        if not dt_value:
            return False
        return pytz.UTC.localize(dt_value).astimezone(self._get_company_timezone())

    def _format_local_time(self, dt_value):
        local_dt = self._utc_to_local(dt_value)
        return local_dt.strftime('%H:%M') if local_dt else 'Chưa có'

    # ==================================================================
    # Ghép "Ngày chấm công" + giờ float (08.25 = 08:15) thành Datetime UTC
    # ==================================================================
    def _float_to_utc(self, day, hour_float):
        """Chuyển (ngày, giờ dạng float theo giờ VN) -> Datetime UTC-naive để lưu DB.
        Trả về False nếu chưa nhập ngày hoặc giờ (quy ước giờ <= 0 là chưa nhập)."""
        if not day or not hour_float or hour_float <= 0:
            return False
        hour_float = min(hour_float, 23.99)
        hh = int(hour_float)
        mm = int(round((hour_float - hh) * 60))
        if mm >= 60:
            hh, mm = hh + 1, 0
        local_dt = datetime(day.year, day.month, day.day, min(hh, 23), mm)
        # Giờ nhập trên form hiểu theo GIỜ CÔNG TY (nhất quán với phân loại ca)
        tz = self._get_company_timezone()
        return tz.localize(local_dt).astimezone(pytz.UTC).replace(tzinfo=None)

    # LƯU Ý: 2 compute tách riêng có chủ đích — nếu dùng chung một hàm compute,
    # cache-miss của field này sẽ recompute và GHI ĐÈ giá trị người dùng vừa nhập
    # ở field kia trong cùng một lệnh write.
    @api.depends('gio_vao')
    def _compute_gio_vao_float(self):
        """Hiển thị giờ vào dạng HH:MM (float_time) từ Datetime đã lưu."""
        for record in self:
            local_in = record._utc_to_local(record.gio_vao)
            record.gio_vao_float = (local_in.hour + local_in.minute / 60.0) if local_in else 0.0

    @api.depends('gio_ra')
    def _compute_gio_ra_float(self):
        """Hiển thị giờ ra dạng HH:MM (float_time) từ Datetime đã lưu."""
        for record in self:
            local_out = record._utc_to_local(record.gio_ra)
            record.gio_ra_float = (local_out.hour + local_out.minute / 60.0) if local_out else 0.0

    def _inverse_gio_float(self):
        """Inverse CHUNG cho cả 2 field giờ.
        QUAN TRỌNG 1: đọc cả 2 giá trị float vào biến cục bộ TRƯỚC khi ghi.
        QUAN TRỌNG 2: ghi bằng write() + context skip_attendance_alert — nếu gán
        trực tiếp, write() lồng bên trong sẽ kích hoạt tự tính trạng thái SỚM
        (vals lúc đó chỉ có gio_vao/gio_ra) và ĐÈ MẤT trạng thái người dùng vừa
        chọn thủ công. Hook ở create/write tầng ngoài mới là nơi quyết định
        có tự tính hay không."""
        for record in self:
            vao_f = record.gio_vao_float
            ra_f = record.gio_ra_float
            record.with_context(skip_attendance_alert=True).write({
                'gio_vao': record._float_to_utc(record.ngay_cham_cong, vao_f),
                'gio_ra': record._float_to_utc(record.ngay_cham_cong, ra_f),
            })

    @api.onchange('ngay_cham_cong', 'ca_lam_viec', 'gio_vao', 'gio_ra',
                  'gio_vao_float', 'gio_ra_float', 'auto_update_status')
    def _onchange_gio_float(self):
        """Nhập/sửa giờ trên form: ghép ngày + giờ ngay lập tức và TỰ NHẢY
        trạng thái (Đi muộn / Về sớm / Thiếu công / Đi làm) để người dùng
        thấy trước khi lưu — cùng một bộ quy tắc với create/write."""
        for record in self:
            # Đọc float vào biến cục bộ trước khi gán (xem chú thích _inverse_gio_float)
            vao_f = record.gio_vao_float
            ra_f = record.gio_ra_float
            record.gio_vao = record._float_to_utc(record.ngay_cham_cong, vao_f)
            record.gio_ra = record._float_to_utc(record.ngay_cham_cong, ra_f)
            if not record.auto_update_status:
                continue  # người dùng khóa tự tính — không đụng trạng thái
            # Tôn trọng trạng thái nghỉ/nửa ngày/tăng ca do người dùng chọn thủ công
            if record.trang_thai in MANUAL_STATUSES:
                continue
            new_status = record._tinh_trang_thai_tu_dong()
            if new_status:
                record.trang_thai = new_status

    def _get_so_phut_di_muon(self):
        """Số phút đi muộn so với giờ bắt đầu ca (theo giờ địa phương)."""
        self.ensure_one()
        if not self.gio_vao:
            return 0
        local_in = self._utc_to_local(self.gio_vao)
        start_hour = SHIFT_START_HOURS.get(self.ca_lam_viec, 8.0)
        shift_start_minutes = int(start_hour * 60)
        actual_minutes = local_in.hour * 60 + local_in.minute + (local_in.date() - self.ngay_cham_cong).days * 1440
        return max(0, actual_minutes - shift_start_minutes)

    @api.model
    def _get_late_grace_minutes(self):
        """Số phút cho phép đi muộn — cấu hình attendance_late_grace_minutes, mặc định 5."""
        raw = self.env['ir.config_parameter'].sudo().get_str('attendance_late_grace_minutes', '5')
        try:
            return max(0, int(raw))
        except (ValueError, TypeError):
            return 5

    def _tinh_trang_thai_tu_dong(self):
        """
        Tự tính trạng thái công từ giờ vào/giờ ra (timezone người dùng).
        Ưu tiên: Thiếu công > Đi muộn > Về sớm > Đi làm.
        Trả về mã trạng thái hoặc False nếu không đủ dữ liệu để tính.
        """
        self.ensure_one()
        if not self.gio_vao:
            return False

        # 1. Thiếu công: không có giờ ra, hoặc tổng giờ làm thấp hơn giờ chuẩn của ca
        expected_hours = SHIFT_STANDARD_HOURS.get(self.ca_lam_viec, 8.0)
        if not self.gio_ra:
            return 'thieu_cong'
        if self.so_gio_lam < expected_hours:
            return 'thieu_cong'

        grace = self._get_late_grace_minutes()
        # Dùng helper có fallback Asia/Ho_Chi_Minh — context_timestamp sẽ rơi về UTC
        # khi user không có timezone (vd: cron chạy bằng user hệ thống) gây phân loại sai.
        local_in = self._utc_to_local(self.gio_vao)
        local_out = self._utc_to_local(self.gio_ra)

        # 2. Đi muộn: giờ vào > giờ bắt đầu ca + số phút cho phép
        start_minutes = int(SHIFT_START_HOURS.get(self.ca_lam_viec, 8.0) * 60)
        in_minutes = local_in.hour * 60 + local_in.minute + (local_in.date() - self.ngay_cham_cong).days * 1440
        if in_minutes > start_minutes + grace:
            return 'di_muon'

        # 3. Về sớm: giờ ra < giờ kết thúc ca
        end_minutes = int(SHIFT_END_HOURS.get(self.ca_lam_viec, 17.0) * 60)
        out_minutes = local_out.hour * 60 + local_out.minute + (local_out.date() - self.ngay_cham_cong).days * 1440
        if out_minutes < end_minutes:
            return 've_som'

        # 4. Bình thường
        return 'di_lam'

    def _auto_update_trang_thai(self):
        """Áp trạng thái tự tính từ giờ vào/ra lên bản ghi.
        NGUYÊN TẮC (theo nghiệp vụ chấm công): giờ vào/giờ ra là nguồn sự thật
        — trạng thái Đi làm/Đi muộn/Về sớm/Thiếu công LUÔN bám theo giờ,
        trừ khi:
          - auto_update_status = False (người dùng chủ động khóa để chọn tay), hoặc
          - trạng thái thuộc nhóm nghỉ/nửa ngày/tăng ca (không suy được từ giờ).
        """
        for record in self:
            if not record.auto_update_status:
                continue  # đã khóa tự tính — giữ nguyên trạng thái thủ công
            if record.trang_thai in MANUAL_STATUSES:
                continue  # nghỉ/nửa ngày/tăng ca là lựa chọn nghiệp vụ — tôn trọng
            new_status = record._tinh_trang_thai_tu_dong()
            if not new_status:
                continue
            vals = {}
            if new_status != record.trang_thai:
                vals['trang_thai'] = new_status
            # Constraint bắt buộc có lý do khi đi muộn — tự điền nếu người dùng chưa nhập
            if new_status == 'di_muon' and not record.ly_do_di_muon:
                vals['ly_do_di_muon'] = 'Hệ thống tự ghi nhận từ giờ vào (chưa cập nhật lý do).'
            if vals:
                record.with_context(skip_attendance_alert=True).write(vals)

    def _recompute_attendance_values(self):
        """Hàm DÙNG CHUNG cho onchange / create / write / import:
        đồng bộ trạng thái công theo giờ. Các cột số (số giờ làm, tăng ca,
        ngày công quy đổi) là compute store nên tự tính lại theo @api.depends,
        không cần gọi tay ở đây."""
        self._auto_update_trang_thai()

    def _build_alert_message(self, alert_status):
        """Nội dung tin nhắn Telegram (email KHÔNG dùng nội dung này — email đi theo mail.template)."""
        self.ensure_one()
        status_labels = {
            'di_muon': 'Đi muộn',
            'thieu_cong': 'Thiếu công',
            've_som': 'Về sớm',
        }
        return (
            '[CẢNH BÁO CHẤM CÔNG]\n\n'
            'Nhân viên: %s\n'
            'Phòng ban: %s\n'
            'Ngày: %s\n'
            'Giờ vào: %s\n'
            'Giờ ra: %s\n'
            'Trạng thái: %s\n'
            'Số phút đi muộn: %s\n\n'
            'Vui lòng kiểm tra và xử lý trên hệ thống Odoo.'
        ) % (
            self.nhan_vien_id.ho_va_ten or '',
            self.phong_ban_id.ten_don_vi or 'Chưa có',
            self.ngay_cham_cong.strftime('%d/%m/%Y') if self.ngay_cham_cong else '',
            self._format_local_time(self.gio_vao),
            self._format_local_time(self.gio_ra),
            status_labels.get(alert_status, alert_status),
            self._get_so_phut_di_muon() if alert_status == 'di_muon' else 0,
        )

    # ==================================================================
    # Cảnh báo ĐI MUỘN — theo dõi riêng từng kênh Email/Telegram
    # ==================================================================
    def _is_late_attendance(self):
        """True nếu bản ghi là đi muộn (đọc đúng field/key selection thực tế)."""
        self.ensure_one()
        return 'trang_thai' in self._fields and self.trang_thai == 'di_muon'

    def _get_late_rule(self):
        """Quy tắc thông báo active cho sự kiện đi muộn (lấy rule đầu tiên)."""
        return self.env['notification.service'].sudo()._get_notification_rules('attendance_late')[:1]

    def _send_late_email_warning(self):
        """Gửi email cảnh báo đi muộn bằng mail.template (KHÔNG plain text).
        Trả về True/False. Không crash — thiếu email/template chỉ log warning."""
        self.ensure_one()
        notifier = self.env['notification.service'].sudo()
        rule = self._get_late_rule()
        if rule and not rule.email_enabled:
            return False  # admin tắt kênh email cho sự kiện này
        # Template lấy từ rule; fallback tìm theo tên template có sẵn
        template = rule.email_template_id if rule else self.env['mail.template']
        if not template:
            template = self.env['mail.template'].sudo().search(
                [('model', '=', 'cham_cong'), ('name', 'ilike', 'Cảnh báo chấm công')], limit=1)
        if not template:
            _logger.warning('[Chấm công] Chưa có mẫu email cảnh báo đi muộn — bỏ qua kênh email.')
            return False
        email_to = notifier._get_email_recipients(rule, self) if rule \
            else notifier._get_email_config()['hr_email']
        if not email_to:
            _logger.warning('[Chấm công] Chưa cấu hình email HR nhận cảnh báo — bỏ qua kênh email.')
            return False
        ok = notifier.send_email_by_template(self, template, email_to=email_to)
        notifier.log_notification(
            'email', email_to, '[Cảnh báo đi muộn - template: %s]' % template.name,
            {'ok': ok, 'error': None if ok else 'Gửi email cảnh báo đi muộn thất bại — xem log server.'},
            event_code='attendance_late', rule=rule or None, record=self,
        )
        return ok

    def _send_late_telegram_warning(self):
        """Gửi Telegram cảnh báo đi muộn (token/chat_id từ ir.config_parameter,
        không hard-code). Trả về True/False, lỗi API chỉ ghi log."""
        self.ensure_one()
        notifier = self.env['notification.service'].sudo()
        rule = self._get_late_rule()
        if rule and not rule.telegram_enabled:
            return False
        message = self._build_alert_message('di_muon')
        result = notifier.send_telegram_message(message)
        if not result.get('skipped'):
            notifier.log_notification(
                'telegram', notifier._get_telegram_config()['chat_id'], message,
                result, event_code='attendance_late', rule=rule or None, record=self,
            )
        return bool(result.get('ok'))

    def _send_late_warning_notifications(self):
        """Gửi cảnh báo đi muộn qua CẢ email + Telegram, chống gửi trùng từng kênh.
        Truyền context force_resend_late_warning=True để gửi lại."""
        force = self.env.context.get('force_resend_late_warning')
        for record in self:
            if not record._is_late_attendance() or record.state == 'huy':
                continue
            vals = {}
            email_ok = telegram_ok = False
            if force or not record.late_email_sent:
                email_ok = record._send_late_email_warning()
                if email_ok:
                    vals['late_email_sent'] = True
            if force or not record.late_telegram_sent:
                telegram_ok = record._send_late_telegram_warning()
                if telegram_ok:
                    vals['late_telegram_sent'] = True
            if email_ok or telegram_ok:
                vals.update({
                    'late_warning_sent_at': fields.Datetime.now(),
                    'late_notification_sent': True,
                    'notification_sent': True,
                })
            if vals:
                record.with_context(skip_attendance_alert=True).write(vals)

    def action_gui_lai_canh_bao_di_muon(self):
        """Nút 'Gửi lại cảnh báo đi muộn' trên form (bỏ qua cờ chống trùng)."""
        self.with_context(force_resend_late_warning=True)._send_late_warning_notifications()
        return True

    def _send_attendance_alert(self):
        """
        Gửi cảnh báo chấm công bất thường:
            - Đi muộn  → bộ hàm chuyên trách (theo dõi riêng email/telegram).
            - Thiếu công / Về sớm → hệ thống Quy tắc thông báo chung.
        Chống gửi lặp bằng cờ riêng từng loại. Không raise — lỗi ghi log + nhật ký.
        """
        notifier = self.env['notification.service'].sudo()
        for record in self:
            if record.state == 'huy':
                continue
            # Đi muộn: đường gửi chuyên trách, cờ chống trùng theo TỪNG KÊNH
            if record._is_late_attendance():
                if not record.late_notification_sent or self.env.context.get('force_resend_late_warning'):
                    record._send_late_warning_notifications()
                continue
            event_info = STATUS_EVENT_MAP.get(record.trang_thai)
            if not event_info:
                continue  # trạng thái bình thường/nghỉ — không cảnh báo
            event_code, sent_flag = event_info
            if record[sent_flag]:
                continue  # đã gửi loại cảnh báo này rồi — không gửi lặp
            # Chưa có rule active cho sự kiện: giữ cờ False để cron gửi lại
            # sau khi admin tạo/kích hoạt quy tắc.
            if not notifier._get_notification_rules(event_code):
                _logger.info('[Chấm công] Chưa có quy tắc thông báo cho sự kiện %s — bỏ qua.', event_code)
                continue
            message = record._build_alert_message(record.trang_thai)
            # Telegram gửi text; Email gửi theo template cấu hình trong rule
            notifier.send_notification_by_event(event_code, record, telegram_message=message)
            record.with_context(skip_attendance_alert=True).write({
                sent_flag: True,
                'notification_sent': True,
            })

    @api.model_create_multi
    def create(self, vals_list):
        """Tạo bằng UI, code hay import đều tự tính trạng thái theo giờ
        (muốn giữ trạng thái thủ công thì truyền auto_update_status=False)."""
        records = super().create(vals_list)
        if not self.env.context.get('skip_attendance_alert'):
            records._recompute_attendance_values()
            records._send_attendance_alert()
        return records

    def write(self, vals):
        result = super().write(vals)
        # Các field ảnh hưởng đến trạng thái/cảnh báo (gồm cả ô nhập giờ float
        # — inverse sẽ ghi vào gio_vao/gio_ra — và công tắc tự tính)
        alert_fields = {'trang_thai', 'gio_vao', 'gio_ra', 'ca_lam_viec',
                        'gio_vao_float', 'gio_ra_float', 'ngay_cham_cong',
                        'auto_update_status'}
        if not self.env.context.get('skip_attendance_alert') and alert_fields.intersection(vals.keys()):
            # LUÔN tự tính lại trạng thái theo giờ (giờ vào/ra là nguồn sự thật):
            # 08:00 không thể là "Đi muộn", 08:30 phải thành "Đi muộn", sửa
            # 08:30 -> 08:00 phải tự đổi lại. Ai muốn giữ trạng thái thủ công
            # thì tắt "Tự tính trạng thái theo giờ" (auto_update_status=False).
            self._recompute_attendance_values()
            self._send_attendance_alert()
        return result


    # ==================================================================
    # Thống kê cảnh báo trong tháng — DÙNG CHUNG cho dashboard/biểu đồ và
    # action mở danh sách, đảm bảo số liệu biểu đồ luôn khớp danh sách.
    # ==================================================================
    # Trạng thái bất thường được tính là "cảnh báo" + nhãn hiển thị
    WARNING_STATUS_LABELS = [
        ('di_muon', 'Đi muộn'),
        ('ve_som', 'Về sớm'),
        ('thieu_cong', 'Thiếu giờ công'),
        ('nghi_khong_phep', 'Vắng mặt (không phép)'),
    ]

    @api.model
    def _get_attendance_warning_domain(self, thang, nam, statuses=None):
        """Domain chuẩn: bản ghi chấm công bất thường trong đúng tháng/năm
        (từ ngày đầu tháng đến hết tháng, loại bản ghi đã hủy)."""
        from .nhan_vien_thong_tin_mixin import get_month_range
        start_date, end_date = get_month_range(thang, nam)
        if statuses is None:
            statuses = [key for key, _label in self.WARNING_STATUS_LABELS]
        return [
            ('ngay_cham_cong', '>=', start_date),
            ('ngay_cham_cong', '<', end_date),
            ('state', '!=', 'huy'),
            ('trang_thai', 'in', statuses),
        ]

    @api.model
    def _get_attendance_warning_stats(self, thang, nam):
        """Đếm số bản ghi bất thường theo loại trong tháng — nguồn số liệu
        DUY NHẤT cho biểu đồ 'Phân bổ cảnh báo chấm công'."""
        domain = self._get_attendance_warning_domain(thang, nam)
        groups = self.read_group(domain, ['trang_thai'], ['__count'])
        counts = dict(groups)
        return [
            {'status': key, 'label': label, 'count': counts.get(key, 0)}
            for key, label in self.WARNING_STATUS_LABELS
        ]

    @api.model
    def cron_send_attendance_alerts(self):
        """Cron hàng ngày: quét các bản ghi bất thường trong ngày chưa gửi đủ cảnh báo."""
        today = fields.Date.context_today(self)
        records = self.search([
            ('ngay_cham_cong', '=', today),
            ('state', '!=', 'huy'),
            ('trang_thai', 'in', list(STATUS_EVENT_MAP.keys())),
            '|', '|',
            ('late_notification_sent', '=', False),
            ('missing_notification_sent', '=', False),
            ('early_leave_notification_sent', '=', False),
        ])
        _logger.info('[Cron cảnh báo chấm công] Kiểm tra %s bản ghi của ngày %s.', len(records), today)
        records._send_attendance_alert()
        return True

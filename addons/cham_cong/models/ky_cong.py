# -*- coding: utf-8 -*-
from datetime import date, datetime
import calendar
import pytz
from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError


class KyCong(models.Model):
    _name = 'cham_cong.ky_cong'
    _description = 'Kỳ chấm công tháng'
    _rec_name = 'ten_ky'
    _order = 'nam desc, thang desc'

    ten_ky = fields.Char('Tên kỳ công', compute='_compute_ten_ky', store=True)
    thang = fields.Integer('Tháng', required=True, default=lambda self: date.today().month)
    nam = fields.Integer('Năm', required=True, default=lambda self: date.today().year)
    cong_chuan = fields.Float('Công chuẩn (ngày)', digits=(5, 1), default=26.0, required=True)
    gio_cong_chuan = fields.Float('Giờ công chuẩn (giờ)', default=208.0, required=True)
    he_so_ot = fields.Float('Hệ số OT ngày thường', default=1.5, required=True)
    trang_thai = fields.Selection([('dang_mo', 'Đang mở'), ('da_khoa', 'Đã khóa')], string='Trạng thái kỳ', default='dang_mo', required=True)
    bang_cong_ids = fields.One2many('cham_cong.bang_cong', 'ky_cong_id', string='Bảng công nhân viên')
    tong_nhan_vien = fields.Integer('Tổng nhân viên', compute='_compute_kpis', store=True)
    so_da_duyet = fields.Integer('Đã duyệt', compute='_compute_kpis', store=True)
    so_cho_duyet = fields.Integer('Chờ duyệt', compute='_compute_kpis', store=True)
    so_can_ra_soat = fields.Integer('Cần rà soát', compute='_compute_kpis', store=True)
    tong_gio_ot = fields.Float('Tổng giờ OT', compute='_compute_kpis', store=True)

    _ky_unique = models.Constraint('UNIQUE(thang, nam)', 'Kỳ chấm công tháng/năm này đã tồn tại.')

    def _is_hr_admin(self):
        u = self.env.user
        return u.has_group('hr.group_hr_user') or u.has_group('base.group_system')

    def _check_hr_admin(self):
        if not self._is_hr_admin():
            raise AccessError('Chỉ Quản trị viên (Admin / Nhân sự) mới có quyền thực hiện thao tác này.')

    @api.depends('thang', 'nam')
    def _compute_ten_ky(self):
        for rec in self:
            rec.ten_ky = f"Kỳ {rec.thang:02d}/{rec.nam}"

    @api.depends('bang_cong_ids.trang_thai', 'bang_cong_ids.gio_ot')
    def _compute_kpis(self):
        for rec in self:
            lines = rec.bang_cong_ids
            rec.tong_nhan_vien = len(lines)
            rec.so_da_duyet = len(lines.filtered(lambda l: l.trang_thai in ('da_duyet', 'da_khoa')))
            rec.so_cho_duyet = len(lines.filtered(lambda l: l.trang_thai == 'cho_duyet'))
            rec.so_can_ra_soat = len(lines.filtered(lambda l: l.trang_thai == 'can_ra_soat'))
            rec.tong_gio_ot = round(sum(lines.mapped('gio_ot')), 2)

    def _get_period_bounds_utc(self):
        self.ensure_one()
        tz = pytz.timezone('Asia/Ho_Chi_Minh')
        last_day = calendar.monthrange(self.nam, self.thang)[1]
        start_local = tz.localize(datetime(self.nam, self.thang, 1, 0, 0, 0))
        end_local = tz.localize(datetime(self.nam, self.thang, last_day, 23, 59, 59))
        return (
            start_local.astimezone(pytz.utc).replace(tzinfo=None),
            end_local.astimezone(pytz.utc).replace(tzinfo=None),
        )

    def _sync_employee_line(self, employee):
        self.ensure_one()
        if self.trang_thai == 'da_khoa':
            return False
        start_utc, end_utc = self._get_period_bounds_utc()
        atts = self.env['hr.attendance'].sudo().search([
            ('employee_id', '=', employee.id),
            ('check_in', '>=', start_utc),
            ('check_in', '<=', end_utc),
        ])
        shift = employee.ca_lam_viec_id or self.env['cham_cong.ca_lam_viec'].sudo().search([], limit=1)
        worked_hrs = round(sum(atts.mapped('worked_hours')), 2)
        ot_hrs = round(sum(atts.mapped('gio_ot')), 2)
        late_count = len(atts.filtered('la_di_tre'))
        missing_out = len(atts.filtered(lambda a: not a.check_out))

        # Compute actual workdays from attendance sessions (>=6h -> 1.0 day, >=3h -> 0.5 day)
        worked_days = 0.0
        for a in atts:
            if not a.check_out:
                continue
            wh = a.worked_hours or 0.0
            if wh >= 6.0:
                worked_days += 1.0
            elif wh >= 3.0:
                worked_days += 0.5
            elif wh > 0:
                worked_days += round(wh / 8.0, 2)
        worked_days = min(self.cong_chuan, round(worked_days, 1))

        line = self.env['cham_cong.bang_cong'].sudo().search([
            ('ky_cong_id', '=', self.id), ('employee_id', '=', employee.id),
        ], limit=1)
        if line:
            if line.trang_thai != 'da_khoa' and atts:
                vals = {
                    'ca_lam_viec_id': shift.id if shift else False,
                    'so_lan_quen_cham_cong': missing_out,
                }
                if worked_days > line.cong_thuc_te:
                    vals['cong_thuc_te'] = worked_days
                    vals['gio_cong'] = worked_hrs
                    vals['nghi_khong_luong'] = max(0.0, round(self.cong_chuan - worked_days - (line.cong_phep_le or 0.0), 1))
                if late_count > line.so_lan_di_tre:
                    vals['so_lan_di_tre'] = late_count
                if ot_hrs > line.gio_ot_150:
                    vals['gio_ot_150'] = ot_hrs
                if not line.ghi_chu or line.ghi_chu == 'Chưa có dữ liệu chấm công':
                    vals['ghi_chu'] = f"Đã ghi nhận {len(atts)} phiên ({worked_hrs:g}h)"
                line.write(vals)
        else:
            unpaid = max(0.0, round(self.cong_chuan - worked_days, 1))
            line = self.env['cham_cong.bang_cong'].sudo().create({
                'ky_cong_id': self.id,
                'employee_id': employee.id,
                'ca_lam_viec_id': shift.id if shift else False,
                'cong_thuc_te': worked_days,
                'cong_phep_le': 0.0,
                'nghi_khong_luong': unpaid if worked_days > 0 else 0.0,
                'gio_cong': worked_hrs,
                'gio_ot_150': ot_hrs,
                'so_lan_di_tre': late_count,
                'so_lan_quen_cham_cong': missing_out,
                'trang_thai': 'cho_duyet',
                'ghi_chu': 'Đủ công chuẩn' if worked_days >= self.cong_chuan else (
                    f"Đã ghi nhận {len(atts)} phiên ({worked_hrs:g}h)" if atts else 'Chưa có dữ liệu chấm công'
                ),
            })
        return line

    def action_sync_all(self):
        self._check_hr_admin()
        for ky in self:
            if ky.trang_thai == 'da_khoa':
                raise UserError('Kỳ công đã khóa, không thể đồng bộ.')
            for emp in self.env['hr.employee'].sudo().search([('active', '=', True)]):
                ky._sync_employee_line(emp)
        return True

    def action_approve_all_pending(self):
        self._check_hr_admin()
        for ky in self:
            if ky.trang_thai == 'da_khoa':
                raise UserError('Kỳ công đã khóa.')
            ky.bang_cong_ids.filtered(lambda l: l.trang_thai == 'cho_duyet').action_approve()
        return True

    @api.model
    def get_daily_logs_data(self, filter_type='all', date_str=None, department_id=None, method='all', search=None):
        """Dữ liệu cho màn hình Nhật ký chấm công ngày (4 KPIs + lọc phương thức + Side Drawer)."""
        is_admin = self._is_hr_admin()
        domain = []
        if not is_admin:
            domain.append(('employee_id.user_id', '=', self.env.uid))
        if date_str:
            domain.append(('date', '=', date_str))
        if is_admin and department_id:
            domain.append(('employee_id.department_id', '=', int(department_id)))
        if is_admin and method and method != 'all':
            domain.append(('phuong_thuc_in', '=', method))
        if is_admin and search:
            s = search.strip()
            domain += ['|', ('employee_id.barcode', 'ilike', s), ('employee_id.name', 'ilike', s)]

        atts = self.env['hr.attendance'].sudo().search(domain, order='check_in desc, id desc', limit=250)
        tz_default = pytz.timezone('Asia/Ho_Chi_Minh')
        rows = []
        cnt_full = 0
        cnt_short = 0
        cnt_pending = 0

        for a in atts:
            emp = a.employee_id
            tz = pytz.timezone(emp.tz or 'Asia/Ho_Chi_Minh') if emp else tz_default
            local_in = pytz.utc.localize(a.check_in).astimezone(tz) if a.check_in else None
            local_out = pytz.utc.localize(a.check_out).astimezone(tz) if a.check_out else None
            missing_out = not bool(a.check_out)

            # Use shift-aware net hours & day credit from hr.attendance (rules 1-4)
            if missing_out or not local_in or not local_out:
                wh = 0.0
                day_credit = 0.0
            else:
                wh = round(a.so_gio_lam_thuc or 0.0, 1)
                day_credit = round(a.cong_ngay or 0.0, 1)

            late_min = int(a.phut_di_tre or 0)
            is_late = bool(a.la_di_tre or late_min > 0)
            shift = a._get_employee_shift()
            std_day_credit = (shift.cong_chuan_ngay if shift else 1.0) or 1.0
            std_day_hrs = (shift.so_gio_chuan_ngay if shift else 8.0) or 8.0

            if missing_out:
                day_credit = 0.0
                status = 'pending'
                status_note = a.ghi_chu_kiosk or 'Chưa ghi nhận giờ ra (Thiếu Check-out)'
                cnt_pending += 1
            elif day_credit >= std_day_credit and not is_late:
                status = 'full'
                status_note = a.ghi_chu_kiosk or 'Đủ công chuẩn'
                cnt_full += 1
            elif day_credit >= std_day_credit and is_late:
                status = 'short'
                status_note = a.ghi_chu_kiosk or f'Đủ giờ nhưng đi muộn {late_min} phút'
                cnt_short += 1
            else:
                status = 'short'
                status_note = a.ghi_chu_kiosk or f'Thiếu giờ ({wh}h / {std_day_hrs:g}h)'
                cnt_short += 1

            method_code = a.phuong_thuc_in or 'manual'
            conf_str = f"{a.do_khop_in:.1f}%" if (method_code == 'face' and a.do_khop_in) else ''
            if method_code == 'face':
                method_label = f"Face ID ({conf_str})" if conf_str else "Face ID"
            elif method_code == 'pin':
                method_label = "Mã NV"
            else:
                method_label = "Thủ công"

            rows.append({
                'id': a.id,
                'employee_id': emp.id,
                'ma_nv': emp.barcode or f'EMP{emp.id:03d}',
                'ten_nv': emp.name or '',
                'department_name': emp.department_id.name or 'Chưa phân phòng',
                'ngay': local_in.strftime('%d/%m/%Y') if local_in else (a.date.strftime('%d/%m/%Y') if a.date else ''),
                'ngay_iso': local_in.strftime('%Y-%m-%d') if local_in else (a.date.strftime('%Y-%m-%d') if a.date else ''),
                'method_code': method_code,
                'confidence': conf_str,
                'phuong_thuc': method_label,
                'gio_vao': local_in.strftime('%H:%M') if local_in else '',
                'gio_ra': local_out.strftime('%H:%M') if local_out else '',
                'missing_out': missing_out,
                'so_gio_lam': wh,
                'cong_ngay': day_credit,
                'phut_di_tre': late_min,
                'la_di_tre': is_late,
                'status': status,
                'status_note': status_note,
                'anh_in_url': f'/web/image/hr.attendance/{a.id}/anh_check_in' if a.anh_check_in else '',
                'anh_out_url': f'/web/image/hr.attendance/{a.id}/anh_check_out' if a.anh_check_out else '',
            })

        total_cnt = len(rows)
        if filter_type in ('full', 'short', 'pending'):
            rows = [r for r in rows if r['status'] == filter_type]
        elif filter_type == 'can_xu_ly':
            rows = [r for r in rows if r['status'] == 'pending']
        elif filter_type == 'di_muon':
            rows = [r for r in rows if r['la_di_tre']]

        depts = self.env['hr.department'].sudo().search([], order='name asc') if is_admin else self.env['hr.department']
        emps_payload = []
        if is_admin:
            emps = self.env['hr.employee'].sudo().search([('active', '=', True)], order='barcode asc, name asc', limit=200)
            emps_payload = [{
                'id': e.id,
                'ma_nv': e.barcode or f'EMP{e.id:03d}',
                'name': e.name,
                'department_name': e.department_id.name or '',
            } for e in emps]

        return {
            'is_admin': is_admin,
            'counts': {
                'all': total_cnt,
                'full': cnt_full,
                'short': cnt_short,
                'pending': cnt_pending,
                'can_xu_ly': cnt_pending,
                'di_muon': cnt_short,
            },
            'departments': [{'id': d.id, 'name': d.name} for d in depts],
            'employees': emps_payload,
            'rows': rows,
        }

    def _parse_hm_to_utc(self, base_date, hm_str, tz_name='Asia/Ho_Chi_Minh'):
        if not hm_str or ':' not in hm_str:
            return False
        parts = hm_str.strip().split(':')
        hh, mm = int(parts[0]), int(parts[1])
        tz = pytz.timezone(tz_name or 'Asia/Ho_Chi_Minh')
        local_dt = tz.localize(datetime(base_date.year, base_date.month, base_date.day, hh, mm, 0))
        return local_dt.astimezone(pytz.utc).replace(tzinfo=None)

    @api.model
    def update_daily_attendance(self, att_id, check_in_hm=None, check_out_hm=None, method=None, note=None, quick_full_day=False):
        self._check_hr_admin()
        att = self.env['hr.attendance'].sudo().browse(int(att_id))
        if not att.exists():
            raise UserError('Không tìm thấy lượt chấm công.')

        tz_name = att.employee_id.tz or 'Asia/Ho_Chi_Minh'
        tz = pytz.timezone(tz_name)
        base_date = pytz.utc.localize(att.check_in).astimezone(tz).date() if att.check_in else date.today()

        if quick_full_day:
            check_in_hm = '08:00'
            check_out_hm = '17:30'
            note = note or 'Admin duyệt đủ công chuẩn (1.0)'

        vals = {}
        if check_in_hm:
            vals['check_in'] = self._parse_hm_to_utc(base_date, check_in_hm, tz_name)
        if check_out_hm == '':
            vals['check_out'] = False
        elif check_out_hm:
            co_utc = self._parse_hm_to_utc(base_date, check_out_hm, tz_name)
            ci_utc = vals.get('check_in', att.check_in)
            if ci_utc and co_utc <= ci_utc:
                raise UserError('Giờ ra phải lớn hơn giờ vào.')
            vals['check_out'] = co_utc
        if method in ('face', 'pin', 'manual'):
            vals['phuong_thuc_in'] = method
            if vals.get('check_out') or att.check_out:
                vals['phuong_thuc_out'] = method
        if note is not None:
            vals['ghi_chu_kiosk'] = note.strip()

        if vals:
            att.write(vals)
        return {'ok': True, 'id': att.id}

    @api.model
    def create_manual_attendance(self, employee_id, date_str, check_in_hm='08:00', check_out_hm='17:30', note='Chấm công bù'):
        self._check_hr_admin()
        emp = self.env['hr.employee'].sudo().browse(int(employee_id))
        if not emp.exists():
            raise UserError('Không tìm thấy nhân viên đã chọn.')
        if not date_str:
            raise UserError('Vui lòng chọn ngày chấm công bù.')
        y, m, d = [int(x) for x in date_str.split('-')]
        base_date = date(y, m, d)
        tz_name = emp.tz or 'Asia/Ho_Chi_Minh'
        ci_utc = self._parse_hm_to_utc(base_date, check_in_hm or '08:00', tz_name)
        co_utc = self._parse_hm_to_utc(base_date, check_out_hm, tz_name) if check_out_hm else False
        if co_utc and ci_utc and co_utc <= ci_utc:
            raise UserError('Giờ ra phải lớn hơn giờ vào.')

        vals = {
            'employee_id': emp.id,
            'check_in': ci_utc,
            'phuong_thuc_in': 'manual',
            'liveness_in': 'none',
            'ghi_chu_kiosk': (note or 'Chấm công bù').strip(),
        }
        if co_utc:
            vals['check_out'] = co_utc
            vals['phuong_thuc_out'] = 'manual'
            vals['liveness_out'] = 'none'
        rec = self.env['hr.attendance'].sudo().with_context(no_split_attendance=True).create(vals)
        return {'ok': True, 'id': rec.id}

    @api.model
    def get_dashboard_data(self, ky_id=None, department_id=None, status=None, search=None):
        is_admin = self._is_hr_admin()
        kys = self.sudo().search([], order='nam desc, thang desc')
        if not kys:
            if is_admin:
                today = date.today()
                ky = self.sudo().create({'thang': today.month, 'nam': today.year})
                ky.action_sync_all()
                kys = ky
            else:
                return {'is_admin': False, 'periods': [], 'current_period': None, 'kpis': {'total': 0, 'approved': 0, 'review': 0, 'pending': 0, 'total_ot': 0, 'my_days': 0, 'my_late': 0}, 'departments': [], 'shifts': [], 'lines': []}
        else:
            ky = self.sudo().browse(int(ky_id)) if ky_id else kys[0]
            if not ky.exists():
                ky = kys[0]
        domain = [('ky_cong_id', '=', ky.id)]
        if is_admin:
            if department_id:
                domain.append(('department_id', '=', int(department_id)))
            if status and status != 'all':
                domain.append(('trang_thai', '=', status))
            if search:
                s = search.strip()
                domain += ['|', ('ma_nv', 'ilike', s), ('ten_nv', 'ilike', s)]
            all_lines = ky.bang_cong_ids
            depts = self.env['hr.department'].sudo().search([], order='name asc')
            shifts = self.env['cham_cong.ca_lam_viec'].sudo().search([('active', '=', True)], order='gio_bat_dau asc')
        else:
            domain.append(('employee_id.user_id', '=', self.env.uid))
            all_lines = self.env['cham_cong.bang_cong'].sudo().search([('ky_cong_id', '=', ky.id), ('employee_id.user_id', '=', self.env.uid)])
            depts = self.env['hr.department']
            shifts = self.env['cham_cong.ca_lam_viec']
        lines = self.env['cham_cong.bang_cong'].sudo().search(domain, order='ma_nv asc, ten_nv asc')
        pending_requests = self.env['cham_cong.don_giai_trinh'].sudo().search_count(
            [('trang_thai', '=', 'cho_duyet')] + ([] if is_admin else [('employee_id.user_id', '=', self.env.uid)])
        )
        return {
            'is_admin': is_admin,
            'pending_requests': pending_requests,
            'periods': [{'id': k.id, 'name': k.ten_ky, 'trang_thai': k.trang_thai} for k in kys],
            'current_period': {
                'id': ky.id, 'name': ky.ten_ky, 'thang': ky.thang, 'nam': ky.nam,
                'cong_chuan': ky.cong_chuan, 'gio_cong_chuan': ky.gio_cong_chuan,
                'he_so_ot': ky.he_so_ot, 'trang_thai': ky.trang_thai,
            },
            'kpis': {
                'total': len(all_lines),
                'approved': len(all_lines.filtered(lambda l: l.trang_thai in ('da_duyet', 'da_khoa'))),
                'review': len(all_lines.filtered(lambda l: l.trang_thai == 'can_ra_soat')),
                'pending': len(all_lines.filtered(lambda l: l.trang_thai == 'cho_duyet')),
                'total_ot': round(sum(all_lines.mapped('gio_ot')), 1),
                'my_days': round(sum(all_lines.mapped('cong_thuc_te')), 1) if not is_admin else 0,
                'my_late': sum(all_lines.mapped('so_lan_di_tre')) if not is_admin else 0,
            },
            'departments': [{'id': d.id, 'name': d.name} for d in depts],
            'shifts': [{'id': s.id, 'name': s.display_label} for s in shifts],
            'lines': [l._to_dict() for l in lines],
        }


class BangCong(models.Model):
    _name = 'cham_cong.bang_cong'
    _description = 'Dòng bảng công tháng nhân viên'
    _rec_name = 'display_name_custom'
    _order = 'ma_nv asc, id asc'

    ky_cong_id = fields.Many2one('cham_cong.ky_cong', string='Kỳ công', required=True, ondelete='cascade', index=True)
    employee_id = fields.Many2one('hr.employee', string='Nhân viên', required=True, ondelete='cascade', index=True)
    ma_nv = fields.Char('Mã NV', compute='_compute_ma_nv', store=True)
    ten_nv = fields.Char('Họ tên', related='employee_id.name', store=True)
    department_id = fields.Many2one('hr.department', related='employee_id.department_id', string='Phòng ban', store=True)
    chuc_danh = fields.Char('Chức danh', related='employee_id.job_title', store=True)
    ca_lam_viec_id = fields.Many2one('cham_cong.ca_lam_viec', string='Ca làm việc')
    display_name_custom = fields.Char('Tên', compute='_compute_display_name_custom')

    # Day-based metrics matching Screenshot 3
    cong_chuan = fields.Float('Công chuẩn', related='ky_cong_id.cong_chuan', store=True)
    cong_thuc_te = fields.Float('Công thực tế', digits=(5, 1), default=0.0)
    cong_phep_le = fields.Float('Công phép/lễ', digits=(5, 1), default=0.0)
    nghi_khong_luong = fields.Float('Nghỉ không lương', digits=(5, 1), default=0.0)
    gio_cong = fields.Float('Giờ công', digits=(7, 2), default=0.0)

    # 3-tier OT hours matching Screenshot 3 (150% / 200% / 300%)
    gio_ot_150 = fields.Float('OT 150% (ngày thường)', digits=(6, 1), default=0.0)
    gio_ot_200 = fields.Float('OT 200% (cuối tuần)', digits=(6, 1), default=0.0)
    gio_ot_300 = fields.Float('OT 300% (ngày lễ)', digits=(6, 1), default=0.0)
    gio_ot = fields.Float('Tổng OT (giờ)', digits=(7, 2), compute='_compute_tong_ot', store=True)

    so_lan_di_tre = fields.Integer('Đi muộn (lần)', default=0)
    so_lan_quen_cham_cong = fields.Integer('Quên chấm công (lần)', default=0)

    trang_thai = fields.Selection(
        [('cho_duyet', 'Chưa chốt'), ('da_duyet', 'Đã duyệt'), ('can_ra_soat', 'Cần rà soát'), ('da_khoa', 'Đã chốt')],
        string='Trạng thái', default='cho_duyet', required=True,
    )
    ghi_chu = fields.Char('Ghi chú trạng thái')
    ly_do_ra_soat = fields.Text('Lý do rà soát / khiếu nại')
    nguon_ra_soat = fields.Selection([('noi_bo', 'Nội bộ'), ('tinh_luong', 'Từ Tính lương'), ('nhan_vien', 'Khiếu nại nhân viên')], string='Nguồn rà soát')
    so_mau_khuon_mat = fields.Integer('Mẫu khuôn mặt', related='employee_id.so_mau_khuon_mat')

    _line_unique = models.Constraint('UNIQUE(ky_cong_id, employee_id)', 'Mỗi nhân viên chỉ có một dòng trong một kỳ công.')

    @api.depends('employee_id.barcode')
    def _compute_ma_nv(self):
        for rec in self:
            rec.ma_nv = rec.sudo().employee_id.barcode or (f'EMP{rec.employee_id.id:03d}' if rec.employee_id else '')

    @api.depends('gio_ot_150', 'gio_ot_200', 'gio_ot_300')
    def _compute_tong_ot(self):
        for rec in self:
            rec.gio_ot = round((rec.gio_ot_150 or 0.0) + (rec.gio_ot_200 or 0.0) + (rec.gio_ot_300 or 0.0), 2)

    def _is_hr_admin(self):
        u = self.env.user
        return u.has_group('hr.group_hr_user') or u.has_group('base.group_system')

    def _check_hr_admin(self):
        if not self._is_hr_admin():
            raise AccessError('Chỉ Quản trị viên (Admin / Nhân sự) mới có quyền thực hiện thao tác này.')

    @api.depends('ma_nv', 'ten_nv', 'ky_cong_id.ten_ky')
    def _compute_display_name_custom(self):
        for rec in self:
            rec.display_name_custom = f"{rec.ma_nv or ''} - {rec.ten_nv or ''} ({rec.ky_cong_id.ten_ky or ''})"

    def _to_dict(self):
        self.ensure_one()
        return {
            'id': self.id, 'employee_id': self.employee_id.id, 'ma_nv': self.ma_nv or f"EMP{self.employee_id.id:03d}",
            'ten_nv': self.ten_nv or '', 'department_id': self.department_id.id if self.department_id else False,
            'department_name': self.department_id.name or '', 'chuc_danh': self.chuc_danh or '',
            'ca_lam_viec_id': self.ca_lam_viec_id.id if self.ca_lam_viec_id else False,
            'ca_lam_viec': self.ca_lam_viec_id.display_label if self.ca_lam_viec_id else 'Chưa phân ca',
            'cong_chuan': round(self.cong_chuan or 26.0, 1),
            'cong_thuc_te': round(self.cong_thuc_te or 0.0, 1),
            'cong_phep_le': round(self.cong_phep_le or 0.0, 1),
            'nghi_khong_luong': round(self.nghi_khong_luong or 0.0, 1),
            'gio_cong': round(self.gio_cong or 0.0, 2),
            'gio_ot_150': round(self.gio_ot_150 or 0.0, 1),
            'gio_ot_200': round(self.gio_ot_200 or 0.0, 1),
            'gio_ot_300': round(self.gio_ot_300 or 0.0, 1),
            'gio_ot': round(self.gio_ot or 0.0, 1),
            'so_lan_di_tre': self.so_lan_di_tre or 0,
            'so_lan_quen_cham_cong': self.so_lan_quen_cham_cong or 0,
            'trang_thai': self.trang_thai, 'ghi_chu': self.ghi_chu or '',
            'ly_do_ra_soat': self.ly_do_ra_soat or '', 'nguon_ra_soat': self.nguon_ra_soat or '',
            'da_dang_ky_khuon_mat': self.so_mau_khuon_mat > 0,
        }

    def action_approve(self):
        self._check_hr_admin()
        for rec in self:
            if rec.trang_thai == 'da_khoa':
                raise UserError('Bản ghi đã chốt khóa, không thể thay đổi.')
            paid_days = (rec.cong_thuc_te or 0.0) + (rec.cong_phep_le or 0.0)
            note = rec.ghi_chu
            if not note or rec.trang_thai == 'can_ra_soat' or note.startswith(('Thiếu', 'Từ Tính lương', 'Nội bộ', 'Cần rà soát', 'Khiếu nại')):
                note = 'Đủ công chuẩn' if paid_days >= rec.cong_chuan else f"Đã duyệt ({paid_days:g}/{rec.cong_chuan:g} công)"
            rec.write({'trang_thai': 'da_duyet', 'ghi_chu': note, 'nguon_ra_soat': False, 'ly_do_ra_soat': False})
        return True

    def action_mark_review(self, reason='', source='noi_bo'):
        self._check_hr_admin()
        for rec in self:
            if rec.trang_thai == 'da_khoa':
                raise UserError('Bản ghi đã chốt khóa cùng kỳ lương.')
            prefix = {'tinh_luong': 'Từ Tính lương', 'nhan_vien': 'Khiếu nại NV'}.get(source, 'Nội bộ')
            note = f"{prefix}: {reason.strip()}" if reason and reason.strip() else f"Cần rà soát ({prefix})"
            rec.write({'trang_thai': 'can_ra_soat', 'ly_do_ra_soat': reason.strip() if reason else '', 'nguon_ra_soat': source, 'ghi_chu': note})
        return True

    def action_submit_complaint(self, reason=''):
        for rec in self:
            if not self._is_hr_admin() and rec.employee_id.user_id.id != self.env.uid:
                raise AccessError('Bạn chỉ có thể khiếu nại bảng công của chính mình.')
            if rec.trang_thai == 'da_khoa':
                raise UserError('Kỳ công đã chốt, vui lòng liên hệ trực tiếp Admin.')
            text = (reason or '').strip()
            if not text:
                raise UserError('Vui lòng nhập nội dung khiếu nại.')
            rec.sudo().write({'trang_thai': 'can_ra_soat', 'ly_do_ra_soat': text, 'nguon_ra_soat': 'nhan_vien', 'ghi_chu': f'Khiếu nại NV: {text}'})
            self.env['cham_cong.don_giai_trinh'].sudo().create({
                'employee_id': rec.employee_id.id,
                'loai_don': 'khieu_nai',
                'ngay_phat_sinh': date.today(),
                'ly_do': text,
                'bang_chung': f'Gửi từ {rec.ky_cong_id.ten_ky}',
            })
        return True

    def action_update_values(self, cong_thuc_te=None, cong_phep_le=None, nghi_khong_luong=None,
                             gio_ot_150=None, gio_ot_200=None, gio_ot_300=None,
                             so_lan_di_tre=None, ca_lam_viec_id=None, ghi_chu=None):
        self._check_hr_admin()
        self.ensure_one()
        if self.trang_thai == 'da_khoa':
            raise UserError('Bản ghi đã chốt khóa, không thể sửa.')
        vals = {}
        if cong_thuc_te is not None:
            vals['cong_thuc_te'] = max(0.0, float(cong_thuc_te))
            vals['gio_cong'] = round(vals['cong_thuc_te'] * 8.0, 2)
        if cong_phep_le is not None:
            vals['cong_phep_le'] = max(0.0, float(cong_phep_le))
        if nghi_khong_luong is not None:
            vals['nghi_khong_luong'] = max(0.0, float(nghi_khong_luong))
        if gio_ot_150 is not None:
            vals['gio_ot_150'] = max(0.0, float(gio_ot_150))
        if gio_ot_200 is not None:
            vals['gio_ot_200'] = max(0.0, float(gio_ot_200))
        if gio_ot_300 is not None:
            vals['gio_ot_300'] = max(0.0, float(gio_ot_300))
        if so_lan_di_tre is not None:
            vals['so_lan_di_tre'] = max(0, int(so_lan_di_tre))
        if ca_lam_viec_id:
            vals['ca_lam_viec_id'] = int(ca_lam_viec_id)
        if ghi_chu is not None:
            vals['ghi_chu'] = ghi_chu.strip()
        self.write(vals)
        return self._to_dict()

    def get_sessions(self):
        self.ensure_one()
        if not self._is_hr_admin() and self.employee_id.user_id.id != self.env.uid:
            raise AccessError('Bạn chỉ được xem phiên chấm công của chính mình.')
        start_utc, end_utc = self.ky_cong_id._get_period_bounds_utc()
        tz = pytz.timezone(self.employee_id.tz or 'Asia/Ho_Chi_Minh')
        atts = self.env['hr.attendance'].sudo().search([
            ('employee_id', '=', self.employee_id.id),
            ('check_in', '>=', start_utc), ('check_in', '<=', end_utc),
        ], order='check_in desc')
        liveness_map = dict(self.env['hr.attendance']._fields['liveness_in'].selection)
        method_map = dict(self.env['hr.attendance']._fields['phuong_thuc_in'].selection)
        def fmt_dt(dt):
            return pytz.utc.localize(dt).astimezone(tz).strftime('%d/%m/%Y %H:%M:%S') if dt else ''
        sessions = [{
            'id': a.id, 'check_in': fmt_dt(a.check_in), 'check_out': fmt_dt(a.check_out),
            'worked_hours': round(a.worked_hours or 0.0, 2), 'phut_di_tre': a.phut_di_tre, 'gio_ot': round(a.gio_ot or 0.0, 2),
            'phuong_thuc_in': method_map.get(a.phuong_thuc_in, a.phuong_thuc_in or ''),
            'phuong_thuc_out': method_map.get(a.phuong_thuc_out, a.phuong_thuc_out or ''),
            'liveness_in': liveness_map.get(a.liveness_in, ''), 'liveness_out': liveness_map.get(a.liveness_out, ''),
            'do_khop_in': a.do_khop_in, 'do_khop_out': a.do_khop_out,
            'anh_in_url': f'/web/image/hr.attendance/{a.id}/anh_check_in' if a.anh_check_in else '',
            'anh_out_url': f'/web/image/hr.attendance/{a.id}/anh_check_out' if a.anh_check_out else '',
        } for a in atts]
        return {'line': self._to_dict(), 'sessions': sessions}

# -*- coding: utf-8 -*-
from datetime import date, timedelta
from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError


def _format_float_hour(value):
    hours = int(value or 0)
    minutes = int(round(((value or 0) - hours) * 60))
    if minutes == 60:
        hours += 1
        minutes = 0
    return f"{hours:02d}:{minutes:02d}"


def _float_to_minutes(value):
    return int(round(float(value or 0.0) * 60))


class CaLamViec(models.Model):
    _name = 'cham_cong.ca_lam_viec'
    _description = 'Ca làm việc & Quy tắc chấm công'
    _rec_name = 'display_label'
    _order = 'sequence asc, gio_bat_dau asc, ma_ca asc'

    sequence = fields.Integer('Thứ tự', default=10)
    ma_ca = fields.Char('Mã ca', required=True)
    ten_ca = fields.Char('Tên ca', required=True)
    display_label = fields.Char('Tên hiển thị', compute='_compute_display_label', store=True)
    loai_ca = fields.Selection(
        [
            ('co_dinh', 'Hành chính cố định'),
            ('linh_hoat', 'Hành chính linh hoạt'),
            ('xoay_ca', 'Ca xoay (Sáng / Chiều)'),
            ('ban_thoi_gian', 'Bán thời gian (Part-time)'),
        ],
        string='Loại ca', required=True, default='co_dinh',
    )

    # Khung giờ làm & nghỉ giữa ca (Quy tắc 2)
    gio_bat_dau = fields.Float('Giờ bắt đầu', required=True, default=8.0)
    gio_ket_thuc = fields.Float('Giờ kết thúc', required=True, default=17.5)
    gio_vao_linh_hoat_toi_da = fields.Float('Giờ vào tối đa (Ca linh hoạt)', default=0.0)
    nghi_trua_bat_dau = fields.Float('Nghỉ giữa ca từ', default=12.0)
    nghi_trua_ket_thuc = fields.Float('Nghỉ giữa ca đến', default=13.5)
    gio_nghi_trua = fields.Float('Tổng nghỉ giữa ca (giờ)', default=1.5)

    so_gio_chuan_ngay = fields.Float('Số giờ chuẩn / ngày', compute='_compute_so_gio_chuan_ngay', store=True)
    cong_chuan_ngay = fields.Float('Công chuẩn / ca', digits=(4, 1), default=1.0)
    gio_cong_chuan_thang = fields.Float('Giờ công chuẩn / tháng', default=208.0)

    # Quy tắc 1: Grace Period
    phut_an_han = fields.Integer('Ân hạn đi muộn (phút)', default=5)
    # Quy tắc 3: Check-in / Check-out Window
    phut_check_in_som_toi_da = fields.Integer('Check-in sớm tối đa (phút)', default=60)
    tu_dong_dong_phien_2359 = fields.Boolean('Tự đánh dấu Cần xử lý sau 23:59', default=True)

    # Quy tắc đặc thù theo phòng ban
    he_so_ot = fields.Float('Hệ số OT mặc định', default=1.5)
    cho_phep_ngoai_le_cong_tac = fields.Boolean('Cho phép đơn Công tác / Gặp khách (ngoại lệ Kiosk)', default=False)
    yeu_cau_duyet_ot_truoc = fields.Boolean('Yêu cầu duyệt đơn OT trước', default=False)
    xoay_ngay_nghi_tuan = fields.Boolean('Xoay ngày nghỉ trong tuần (không mặc định CN = OT 200%)', default=False)
    mien_phat_di_muon = fields.Boolean('Miễn phạt đi muộn tự động', default=False)

    phu_hop_cho = fields.Char('Phù hợp cho')
    department_ids = fields.Many2many(
        'hr.department', 'cham_cong_ca_department_rel', 'ca_id', 'department_id',
        string='Phòng ban áp dụng mặc định',
    )
    active = fields.Boolean('Hoạt động', default=True)
    ghi_chu = fields.Text('Quy tắc & Ghi chú')

    _ma_ca_unique = models.Constraint('UNIQUE(ma_ca)', 'Mã ca làm việc phải là duy nhất.')

    @api.depends('ma_ca', 'ten_ca', 'gio_bat_dau', 'gio_ket_thuc', 'loai_ca', 'gio_vao_linh_hoat_toi_da')
    def _compute_display_label(self):
        for rec in self:
            start = _format_float_hour(rec.gio_bat_dau)
            end = _format_float_hour(rec.gio_ket_thuc)
            if rec.loai_ca == 'linh_hoat' and rec.gio_vao_linh_hoat_toi_da:
                flex_end = _format_float_hour(rec.gio_vao_linh_hoat_toi_da)
                rec.display_label = f"[{rec.ma_ca}] {rec.ten_ca} (Vào {start}–{flex_end}, đủ 8h)"
            else:
                rec.display_label = f"[{rec.ma_ca}] {rec.ten_ca} ({start} – {end})"

    @api.depends('gio_bat_dau', 'gio_ket_thuc', 'gio_nghi_trua')
    def _compute_so_gio_chuan_ngay(self):
        for rec in self:
            duration = (rec.gio_ket_thuc - rec.gio_bat_dau) - (rec.gio_nghi_trua or 0.0)
            rec.so_gio_chuan_ngay = max(0.0, round(duration, 2))

    def compute_work_metrics(self, local_in, local_out=None):
        """Áp dụng đầy đủ 4 quy tắc: Grace Period, Tách nghỉ giữa ca, Linh hoạt, Miễn phạt muộn."""
        self.ensure_one()
        if not local_in:
            return {'late_min': 0, 'is_late': False, 'net_hours': 0.0, 'day_credit': 0.0, 'ot_hours': 0.0}

        in_m = local_in.hour * 60 + local_in.minute
        # Quy tắc 1: Grace Period + Ca linh hoạt
        if self.mien_phat_di_muon:
            late_min = 0
        else:
            if self.loai_ca == 'linh_hoat' and (self.gio_vao_linh_hoat_toi_da or 0.0) > self.gio_bat_dau:
                ref_start_m = _float_to_minutes(self.gio_vao_linh_hoat_toi_da)
            else:
                ref_start_m = _float_to_minutes(self.gio_bat_dau)
            grace_m = int(self.phut_an_han or 0)
            if in_m > (ref_start_m + grace_m):
                late_min = max(0, in_m - ref_start_m)
            else:
                late_min = 0

        if not local_out:
            return {'late_min': late_min, 'is_late': late_min > 0, 'net_hours': 0.0, 'day_credit': 0.0, 'ot_hours': 0.0}

        # Quy tắc 2: Tách rõ giờ nghỉ giữa ca (trừ phần giao nhau)
        total_min = max(0.0, (local_out - local_in).total_seconds() / 60.0)
        break_deduct_min = 0.0
        if (self.gio_nghi_trua or 0.0) > 0:
            out_m = local_out.hour * 60 + local_out.minute
            if local_out.date() > local_in.date():
                out_m += 24 * 60
            b_start = _float_to_minutes(self.nghi_trua_bat_dau)
            b_end = _float_to_minutes(self.nghi_trua_ket_thuc)
            if b_end > b_start:
                overlap = max(0, min(out_m, b_end) - max(in_m, b_start))
                break_deduct_min = min(overlap, _float_to_minutes(self.gio_nghi_trua))
            elif total_min >= 300:
                # Ca xoay ăn ca 30 phút (không cố định khung giờ) -> trừ đúng 30p nếu làm >= 5h
                break_deduct_min = _float_to_minutes(self.gio_nghi_trua)

        net_hours = round(max(0.0, (total_min - break_deduct_min) / 60.0), 2)
        std_hours = self.so_gio_chuan_ngay or 8.0
        std_credit = self.cong_chuan_ngay or 1.0

        if self.loai_ca == 'ban_thoi_gian' or std_credit <= 0.5:
            day_credit = std_credit if net_hours >= (std_hours - 0.5) else 0.0
        else:
            if net_hours >= (std_hours - 0.5):
                day_credit = 1.0
            elif net_hours >= (std_hours * 0.5):
                day_credit = 0.5
            else:
                day_credit = 0.0

        ot_hours = 0.0
        if not self.yeu_cau_duyet_ot_truoc and net_hours > std_hours:
            raw_ot = net_hours - std_hours
            if raw_ot >= 0.25:
                ot_hours = round(raw_ot, 2)

        return {
            'late_min': late_min,
            'is_late': late_min > 0,
            'net_hours': net_hours,
            'day_credit': day_credit,
            'ot_hours': ot_hours,
        }

    def validate_kiosk_checkin_window(self, local_now):
        """Quy tắc 3: Kiosk chỉ nhận Check-in sớm tối đa N phút (mặc định 60p) trước giờ bắt đầu ca."""
        self.ensure_one()
        max_early = int(self.phut_check_in_som_toi_da or 0)
        if max_early <= 0:
            return True, ''
        now_m = local_now.hour * 60 + local_now.minute
        start_m = _float_to_minutes(self.gio_bat_dau)
        earliest_m = start_m - max_early
        if now_m < earliest_m:
            return False, (
                f"Bạn đến quá sớm cho ca {self.ma_ca} ({_format_float_hour(self.gio_bat_dau)}). "
                f"Hệ thống chỉ nhận Check-in sớm tối đa {max_early} phút (từ {_format_float_hour(earliest_m / 60.0)})."
            )
        return True, ''

    def action_apply_to_departments(self):
        """Gán ca làm việc này làm ca mặc định cho tất cả nhân viên thuộc các phòng ban đã chọn."""
        if not (self.env.user.has_group('hr.group_hr_user') or self.env.user.has_group('base.group_system')):
            raise AccessError('Chỉ Quản trị viên / Phòng Nhân sự mới có quyền phân ca.')
        today = date.today()
        phan_ca = self.env['cham_cong.phan_ca'].sudo()
        updated = 0
        for ca in self:
            if not ca.department_ids:
                continue
            emps = self.env['hr.employee'].sudo().search([('department_id', 'in', ca.department_ids.ids)])
            for emp in emps:
                if emp.ca_lam_viec_id.id != ca.id:
                    phan_ca.assign_shift_effective(emp, ca, effective_date=today, ghi_chu=f'Áp dụng tự động theo phòng ban ({ca.ma_ca})')
                    updated += 1
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'Phân ca theo phòng ban',
                'message': f'Đã cập nhật ca hiệu lực từ hôm nay cho {updated} nhân viên.',
                'type': 'success',
            },
        }


class PhanCaHieuLuc(models.Model):
    """Quy tắc 4: Lịch sử phân ca & đổi ca có ngày hiệu lực (effective_date) không làm sai công quá khứ."""
    _name = 'cham_cong.phan_ca'
    _description = 'Lịch phân ca & Đổi ca có ngày hiệu lực'
    _order = 'effective_date desc, id desc'

    employee_id = fields.Many2one('hr.employee', string='Nhân viên', required=True, ondelete='cascade', index=True)
    ma_nv = fields.Char('Mã NV', compute='_compute_emp_info', store=True)
    department_id = fields.Many2one('hr.department', related='employee_id.department_id', string='Phòng ban', store=True)
    ca_lam_viec_id = fields.Many2one('cham_cong.ca_lam_viec', string='Ca làm việc áp dụng', required=True, ondelete='restrict')
    effective_date = fields.Date('Ngày hiệu lực', required=True, default=fields.Date.context_today, index=True)
    end_date = fields.Date('Đến ngày (tùy chọn)')
    ngay_nghi_tuan = fields.Selection(
        [
            ('sun', 'Chủ nhật (Mặc định)'),
            ('mon', 'Thứ 2'),
            ('tue', 'Thứ 3'),
            ('wed', 'Thứ 4'),
            ('thu', 'Thứ 5'),
            ('fri', 'Thứ 6'),
            ('sat', 'Thứ 7'),
        ],
        string='Ngày nghỉ cố định trong tuần', default='sun',
    )
    ghi_chu = fields.Char('Lý do / Ghi chú phân ca')

    @api.depends('employee_id.barcode')
    def _compute_emp_info(self):
        for rec in self:
            rec.ma_nv = rec.sudo().employee_id.barcode or (f'EMP{rec.employee_id.id:03d}' if rec.employee_id else '')

    @api.model
    def get_effective_shift(self, employee, target_date):
        """Lấy đúng ca làm việc có hiệu lực tại ngày target_date (Quy tắc 4)."""
        if not employee:
            return self.env['cham_cong.ca_lam_viec']
        d = target_date or date.today()
        rec = self.sudo().search([
            ('employee_id', '=', employee.id),
            ('effective_date', '<=', d),
            '|', ('end_date', '=', False), ('end_date', '>=', d),
        ], order='effective_date desc, id desc', limit=1)
        if rec:
            return rec.ca_lam_viec_id
        if employee.ca_lam_viec_id:
            return employee.ca_lam_viec_id
        if employee.department_id:
            dept_ca = self.env['cham_cong.ca_lam_viec'].sudo().search(
                [('department_ids', 'in', [employee.department_id.id]), ('active', '=', True)], limit=1
            )
            if dept_ca:
                return dept_ca
        return self.env['cham_cong.ca_lam_viec'].sudo().search([('active', '=', True)], order='sequence asc, id asc', limit=1)

    @api.model
    def assign_shift_effective(self, employee, ca, effective_date=None, ngay_nghi_tuan='sun', ghi_chu=''):
        eff = effective_date or date.today()
        existing = self.sudo().search([
            ('employee_id', '=', employee.id),
            ('effective_date', '=', eff),
        ], limit=1)
        vals = {
            'ca_lam_viec_id': ca.id,
            'ngay_nghi_tuan': ngay_nghi_tuan or 'sun',
            'ghi_chu': ghi_chu or '',
        }
        if existing:
            existing.write(vals)
            rec = existing
        else:
            vals.update({'employee_id': employee.id, 'effective_date': eff})
            rec = self.sudo().create(vals)
        if eff <= date.today() and employee.ca_lam_viec_id.id != ca.id:
            employee.with_context(skip_auto_shift=True).sudo().write({'ca_lam_viec_id': ca.id})
        return rec

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        today = date.today()
        for r in records:
            if r.effective_date and r.effective_date <= today and r.employee_id and r.employee_id.ca_lam_viec_id.id != r.ca_lam_viec_id.id:
                r.employee_id.with_context(skip_auto_shift=True).sudo().write({'ca_lam_viec_id': r.ca_lam_viec_id.id})
        return records

    def write(self, vals):
        res = super().write(vals)
        today = date.today()
        if 'ca_lam_viec_id' in vals or 'effective_date' in vals:
            for r in self:
                if r.effective_date and r.effective_date <= today and r.employee_id:
                    latest = self.sudo().search([
                        ('employee_id', '=', r.employee_id.id),
                        ('effective_date', '<=', today),
                    ], order='effective_date desc, id desc', limit=1)
                    if latest and r.employee_id.ca_lam_viec_id.id != latest.ca_lam_viec_id.id:
                        r.employee_id.with_context(skip_auto_shift=True).sudo().write({'ca_lam_viec_id': latest.ca_lam_viec_id.id})
        return res

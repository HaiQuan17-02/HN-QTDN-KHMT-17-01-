# -*- coding: utf-8 -*-
from datetime import datetime, timedelta
import pytz
from odoo import api, fields, models


class HrAttendance(models.Model):
    _inherit = 'hr.attendance'

    ca_lam_viec_id = fields.Many2one('cham_cong.ca_lam_viec', string='Ca áp dụng')
    phuong_thuc_in = fields.Selection(
        [('face', 'Khuôn mặt (Kiosk)'), ('pin', 'Mã NV + PIN'), ('manual', 'Thủ công')],
        string='Phương thức vào',
        default='manual',
    )
    phuong_thuc_out = fields.Selection(
        [('face', 'Khuôn mặt (Kiosk)'), ('pin', 'Mã NV + PIN'), ('manual', 'Thủ công')],
        string='Phương thức ra',
        default='manual',
    )
    liveness_in = fields.Selection(
        [('blink', 'Chớp mắt'), ('head_turn', 'Cử động đầu'), ('pin', 'Mã PIN'), ('none', 'Không')],
        string='Xác thực người thật (Vào)',
        default='none',
    )
    liveness_out = fields.Selection(
        [('blink', 'Chớp mắt'), ('head_turn', 'Cử động đầu'), ('pin', 'Mã PIN'), ('none', 'Không')],
        string='Xác thực người thật (Ra)',
        default='none',
    )
    do_khop_in = fields.Float('Độ khớp khuôn mặt vào (%)', digits=(5, 1))
    do_khop_out = fields.Float('Độ khớp khuôn mặt ra (%)', digits=(5, 1))
    anh_check_in = fields.Image('Ảnh chụp Check-in', max_width=640, max_height=640)
    anh_check_out = fields.Image('Ảnh chụp Check-out', max_width=640, max_height=640)
    so_gio_lam_thuc = fields.Float('Số giờ làm thực (đã trừ nghỉ)', digits=(6, 2), compute='_compute_cham_cong_metrics', store=True)
    cong_ngay = fields.Float('Công ngày', digits=(4, 1), compute='_compute_cham_cong_metrics', store=True)
    phut_di_tre = fields.Integer('Đi trễ (phút)', compute='_compute_cham_cong_metrics', store=True)
    la_di_tre = fields.Boolean('Đi trễ', compute='_compute_cham_cong_metrics', store=True)
    gio_ot = fields.Float('Giờ OT', digits=(6, 2), compute='_compute_cham_cong_metrics', store=True)
    ghi_chu_kiosk = fields.Char('Ghi chú Kiosk')

    def _get_employee_shift(self):
        """Quy tắc 4: ưu tiên ca đã chốt trên bản ghi, sau đó tra lịch phân ca theo đúng ngày check_in (effective_date)."""
        self.ensure_one()
        if self.ca_lam_viec_id:
            return self.ca_lam_viec_id
        target_date = None
        if self.check_in:
            tz = pytz.timezone((self.employee_id.tz if self.employee_id else None) or 'Asia/Ho_Chi_Minh')
            target_date = pytz.utc.localize(self.check_in).astimezone(tz).date()
        return self.env['cham_cong.phan_ca'].sudo().get_effective_shift(self.employee_id, target_date)

    @api.depends('check_in', 'check_out', 'ca_lam_viec_id', 'employee_id.ca_lam_viec_id')
    def _compute_cham_cong_metrics(self):
        for rec in self:
            shift = rec._get_employee_shift()
            if not rec.check_in or not shift:
                rec.so_gio_lam_thuc = 0.0
                rec.cong_ngay = 0.0
                rec.phut_di_tre = 0
                rec.la_di_tre = False
                rec.gio_ot = 0.0
                continue

            tz_name = rec.employee_id.tz or 'Asia/Ho_Chi_Minh'
            tz = pytz.timezone(tz_name)
            local_in = pytz.utc.localize(rec.check_in).astimezone(tz)
            local_out = pytz.utc.localize(rec.check_out).astimezone(tz) if rec.check_out else None

            metrics = shift.compute_work_metrics(local_in, local_out)
            rec.so_gio_lam_thuc = metrics['net_hours']
            rec.cong_ngay = metrics['day_credit']
            rec.phut_di_tre = metrics['late_min']
            rec.la_di_tre = metrics['is_late']
            rec.gio_ot = metrics['ot_hours']

    @api.model
    def cron_flag_missing_checkouts(self):
        """Quy tắc 3: Sau 23:59 tự động đánh dấu các phiên quên Check-out của ngày trước sang trạng thái Cần xử lý."""
        tz = pytz.timezone('Asia/Ho_Chi_Minh')
        today_start_local = datetime.now(tz).replace(hour=0, minute=0, second=0, microsecond=0)
        today_start_utc = today_start_local.astimezone(pytz.utc).replace(tzinfo=None)
        open_atts = self.sudo().search([
            ('check_out', '=', False),
            ('check_in', '<', today_start_utc),
        ])
        for att in open_atts:
            shift = att._get_employee_shift()
            if shift and not shift.tu_dong_dong_phien_2359:
                continue
            if not att.ghi_chu_kiosk:
                att.write({'ghi_chu_kiosk': 'Quên Check-out (tự đánh dấu Cần xử lý sau 23:59)'})
        return len(open_atts)

    def _sync_monthly_timesheet(self):
        if self.env.context.get('skip_bang_cong_sync'):
            return
        ky_model = self.env['cham_cong.ky_cong'].sudo()
        for rec in self:
            if not rec.employee_id or not rec.check_in:
                continue
            tz = pytz.timezone(rec.employee_id.tz or 'Asia/Ho_Chi_Minh')
            local_in = pytz.utc.localize(rec.check_in).astimezone(tz)
            ky = ky_model.search([
                ('thang', '=', local_in.month),
                ('nam', '=', local_in.year),
            ], limit=1)
            if ky and ky.trang_thai != 'da_khoa':
                ky._sync_employee_line(rec.employee_id)

    @api.model_create_multi
    def create(self, vals_list):
        phan_ca = self.env['cham_cong.phan_ca'].sudo()
        emp_model = self.env['hr.employee'].sudo()
        for vals in vals_list:
            # Chốt luôn ca_lam_viec_id theo đúng effective_date ngay lúc tạo để đổi ca sau này không làm sai công ngày cũ!
            if not vals.get('ca_lam_viec_id') and vals.get('employee_id'):
                emp = emp_model.browse(vals['employee_id'])
                ci = vals.get('check_in')
                target_d = None
                if ci:
                    ci_dt = fields.Datetime.to_datetime(ci)
                    tz = pytz.timezone(emp.tz or 'Asia/Ho_Chi_Minh')
                    target_d = pytz.utc.localize(ci_dt).astimezone(tz).date()
                shift = phan_ca.get_effective_shift(emp, target_d)
                if shift:
                    vals['ca_lam_viec_id'] = shift.id
        records = super().create(vals_list)
        records._sync_monthly_timesheet()
        return records

    def write(self, vals):
        res = super().write(vals)
        if any(k in vals for k in ('check_in', 'check_out', 'worked_hours', 'ca_lam_viec_id', 'state')):
            self._sync_monthly_timesheet()
        return res

# -*- coding: utf-8 -*-
from datetime import date, datetime
import pytz
from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError


class DonGiaiTrinh(models.Model):
    _name = 'cham_cong.don_giai_trinh'
    _description = 'Đơn giải trình, nghỉ phép và đăng ký tăng ca'
    _order = 'trang_thai asc, ngay_phat_sinh desc, id desc'

    employee_id = fields.Many2one('hr.employee', string='Nhân viên', required=True, ondelete='cascade', index=True)
    ma_nv = fields.Char('Mã NV', compute='_compute_emp_info', store=True)
    ten_nv = fields.Char('Họ tên', compute='_compute_emp_info', store=True)
    department_id = fields.Many2one('hr.department', related='employee_id.department_id', string='Phòng ban', store=True)

    loai_don = fields.Selection(
        [
            ('quen_cham_cong', 'Quên chấm công ra'),
            ('cong_tac', 'Đi gặp khách / Công tác (Ngoại lệ Kiosk)'),
            ('nghi_phep', 'Xin nghỉ phép năm (Hưởng lương)'),
            ('tang_ca_150', 'Đăng ký tăng ca ngày thường (OT 150%)'),
            ('tang_ca_200', 'Đăng ký tăng ca cuối tuần (OT 200%)'),
            ('tang_ca_300', 'Đăng ký tăng ca ngày lễ (OT 300%)'),
            ('khieu_nai', 'Khiếu nại bảng công / lương'),
        ],
        string='Loại đơn', required=True, default='quen_cham_cong',
    )
    ngay_phat_sinh = fields.Date('Ngày phát sinh', required=True, default=fields.Date.context_today)
    so_ngay = fields.Float('Số ngày (nghỉ phép / bổ sung công)', digits=(4, 1), default=1.0)
    so_gio_ot = fields.Float('Số giờ OT đăng ký', digits=(5, 1), default=0.0)
    gio_ra_bo_sung = fields.Char('Giờ ra bổ sung (HH:MM)', default='17:30')
    ly_do = fields.Text('Lý do', required=True)
    bang_chung = fields.Char('Bằng chứng đính kèm / mô tả')
    trang_thai = fields.Selection(
        [('cho_duyet', 'Chờ duyệt'), ('da_duyet', 'Đã duyệt'), ('tu_choi', 'Từ chối')],
        string='Trạng thái', default='cho_duyet', required=True, index=True,
    )
    nguoi_duyet_id = fields.Many2one('res.users', string='Người xử lý', readonly=True)
    ngay_xu_ly = fields.Datetime('Thời gian xử lý', readonly=True)
    ghi_chu_duyet = fields.Char('Ghi chú của Admin')

    @api.depends('employee_id.barcode', 'employee_id.name')
    def _compute_emp_info(self):
        for rec in self:
            emp = rec.sudo().employee_id
            rec.ma_nv = emp.barcode or (f'EMP{emp.id:03d}' if emp else '')
            rec.ten_nv = emp.name or ''

    def _is_hr_admin(self):
        u = self.env.user
        return u.has_group('hr.group_hr_user') or u.has_group('base.group_system')

    def _check_hr_admin(self):
        if not self._is_hr_admin():
            raise AccessError('Chỉ Quản trị viên (Admin / Nhân sự) mới có quyền duyệt hoặc từ chối đơn.')

    def _to_dict(self):
        self.ensure_one()
        type_map = dict(self._fields['loai_don'].selection)
        return {
            'id': self.id,
            'employee_id': self.employee_id.id,
            'ma_nv': self.ma_nv or f'EMP{self.employee_id.id:03d}',
            'ten_nv': self.ten_nv or '',
            'department_name': self.department_id.name or '',
            'loai_don': self.loai_don,
            'loai_don_label': type_map.get(self.loai_don, self.loai_don).upper(),
            'ngay_phat_sinh': self.ngay_phat_sinh.strftime('%d/%m/%Y') if self.ngay_phat_sinh else '',
            'so_ngay': self.so_ngay,
            'so_gio_ot': self.so_gio_ot,
            'gio_ra_bo_sung': self.gio_ra_bo_sung or '',
            'ly_do': self.ly_do or '',
            'bang_chung': self.bang_chung or '',
            'trang_thai': self.trang_thai,
            'ghi_chu_duyet': self.ghi_chu_duyet or '',
        }

    def _apply_to_timesheet(self):
        """Tự động cập nhật bảng công tháng (và phiên chấm công thiếu check-out) khi Admin duyệt đơn."""
        self.ensure_one()
        d = self.ngay_phat_sinh or date.today()
        ky = self.env['cham_cong.ky_cong'].sudo().search([('thang', '=', d.month), ('nam', '=', d.year)], limit=1)
        if not ky or ky.trang_thai == 'da_khoa':
            return
        bc = self.env['cham_cong.bang_cong'].sudo().search([
            ('ky_cong_id', '=', ky.id),
            ('employee_id', '=', self.employee_id.id),
        ], limit=1)
        if not bc or bc.trang_thai == 'da_khoa':
            return

        if self.loai_don == 'cong_tac':
            add_days = self.so_ngay or 1.0
            new_actual = min(ky.cong_chuan, round((bc.cong_thuc_te or 0.0) + add_days, 1))
            bc.write({
                'cong_thuc_te': new_actual,
                'nghi_khong_luong': max(0.0, round(ky.cong_chuan - new_actual - (bc.cong_phep_le or 0.0), 1)),
                'ghi_chu': f'Đã duyệt đơn Công tác / Gặp khách (+{add_days:g} công ngày {d.strftime("%d/%m")})',
            })
        elif self.loai_don == 'quen_cham_cong':
            # Close missing check-out on hr.attendance if present on that date
            att = self.env['hr.attendance'].sudo().search([
                ('employee_id', '=', self.employee_id.id),
                ('date', '=', d),
                ('check_out', '=', False),
            ], limit=1)
            if att:
                tz = pytz.timezone(self.employee_id.tz or 'Asia/Ho_Chi_Minh')
                try:
                    hh, mm = [int(x) for x in (self.gio_ra_bo_sung or '17:30').split(':')[:2]]
                except Exception:
                    hh, mm = 17, 30
                local_out = tz.localize(datetime(d.year, d.month, d.day, hh, mm, 0))
                out_utc = local_out.astimezone(pytz.utc).replace(tzinfo=None)
                if out_utc > att.check_in:
                    att.with_context(skip_bang_cong_sync=True).write({
                        'check_out': out_utc,
                        'out_mode': 'manual',
                        'ghi_chu_kiosk': f'Đã duyệt bổ sung Check-out ({self.gio_ra_bo_sung or "17:30"})',
                    })
            add_days = self.so_ngay or 1.0
            new_actual = min(ky.cong_chuan, round((bc.cong_thuc_te or 0.0) + add_days, 1))
            new_unpaid = max(0.0, round(ky.cong_chuan - new_actual - (bc.cong_phep_le or 0.0), 1))
            bc.write({
                'cong_thuc_te': new_actual,
                'nghi_khong_luong': new_unpaid,
                'gio_cong': round(new_actual * 8.0, 2),
                'ghi_chu': f'Đã duyệt giải trình quên chấm công ngày {d.strftime("%d/%m")}',
            })
        elif self.loai_don == 'nghi_phep':
            add_days = self.so_ngay or 1.0
            new_leave = round((bc.cong_phep_le or 0.0) + add_days, 1)
            new_unpaid = max(0.0, round(ky.cong_chuan - (bc.cong_thuc_te or 0.0) - new_leave, 1))
            bc.write({
                'cong_phep_le': new_leave,
                'nghi_khong_luong': new_unpaid,
                'ghi_chu': f'Đã duyệt {add_days:g} ngày phép ({d.strftime("%d/%m")})',
            })
        elif self.loai_don in ('tang_ca_150', 'tang_ca_200', 'tang_ca_300'):
            hrs = self.so_gio_ot or 2.0
            field_name = {'tang_ca_150': 'gio_ot_150', 'tang_ca_200': 'gio_ot_200', 'tang_ca_300': 'gio_ot_300'}[self.loai_don]
            bc.write({
                field_name: round((bc[field_name] or 0.0) + hrs, 1),
                'ghi_chu': f'Đã duyệt OT +{hrs:g}h ({d.strftime("%d/%m")})',
            })

    def action_approve_request(self, note=''):
        self._check_hr_admin()
        for rec in self:
            if rec.trang_thai != 'cho_duyet':
                continue
            rec.write({
                'trang_thai': 'da_duyet',
                'nguoi_duyet_id': self.env.uid,
                'ngay_xu_ly': fields.Datetime.now(),
                'ghi_chu_duyet': (note or '').strip(),
            })
            rec._apply_to_timesheet()
        return True

    def action_reject_request(self, note=''):
        self._check_hr_admin()
        for rec in self:
            if rec.trang_thai != 'cho_duyet':
                continue
            rec.write({
                'trang_thai': 'tu_choi',
                'nguoi_duyet_id': self.env.uid,
                'ngay_xu_ly': fields.Datetime.now(),
                'ghi_chu_duyet': (note or 'Không đủ điều kiện duyệt').strip(),
            })
        return True

    @api.model
    def submit_my_request(self, loai_don, ngay_phat_sinh, ly_do, bang_chung='', so_ngay=1.0, so_gio_ot=0.0, gio_ra_bo_sung='17:30'):
        emp = self.env['hr.employee'].sudo().search([('user_id', '=', self.env.uid)], limit=1)
        if not emp:
            raise UserError('Tài khoản của bạn chưa được liên kết với hồ sơ nhân viên.')
        if not (ly_do or '').strip():
            raise UserError('Vui lòng nhập lý do giải trình / đề xuất.')
        rec = self.sudo().create({
            'employee_id': emp.id,
            'loai_don': loai_don,
            'ngay_phat_sinh': ngay_phat_sinh or date.today(),
            'ly_do': ly_do.strip(),
            'bang_chung': (bang_chung or '').strip(),
            'so_ngay': float(so_ngay or 1.0),
            'so_gio_ot': float(so_gio_ot or 0.0),
            'gio_ra_bo_sung': (gio_ra_bo_sung or '17:30').strip(),
        })
        return rec._to_dict()

    @api.model
    def get_requests_data(self, status='all'):
        is_admin = self._is_hr_admin()
        domain = []
        if not is_admin:
            domain.append(('employee_id.user_id', '=', self.env.uid))
        all_recs = self.sudo().search(domain)
        if status and status != 'all':
            domain.append(('trang_thai', '=', status))
        recs = self.sudo().search(domain, order='trang_thai asc, ngay_phat_sinh desc, id desc')
        return {
            'is_admin': is_admin,
            'counts': {
                'all': len(all_recs),
                'cho_duyet': len(all_recs.filtered(lambda r: r.trang_thai == 'cho_duyet')),
                'da_duyet': len(all_recs.filtered(lambda r: r.trang_thai == 'da_duyet')),
                'tu_choi': len(all_recs.filtered(lambda r: r.trang_thai == 'tu_choi')),
            },
            'items': [r._to_dict() for r in recs],
        }

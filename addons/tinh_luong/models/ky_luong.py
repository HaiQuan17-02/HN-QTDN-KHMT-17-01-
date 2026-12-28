# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError


class KyLuong(models.Model):
    _name = 'tinh_luong.ky_luong'
    _description = 'Kỳ lương tháng'
    _rec_name = 'ten_ky'
    _order = 'nam desc, thang desc'

    ky_cong_id = fields.Many2one('cham_cong.ky_cong', string='Kỳ công liên kết', required=True, ondelete='restrict')
    ten_ky = fields.Char('Tên kỳ lương', compute='_compute_ten_ky', store=True)
    thang = fields.Integer('Tháng', related='ky_cong_id.thang', store=True)
    nam = fields.Integer('Năm', related='ky_cong_id.nam', store=True)

    cong_chuan = fields.Float('Công chuẩn (ngày)', digits=(5, 1), default=26.0, required=True)
    gio_cong_chuan = fields.Float('Giờ công chuẩn (giờ)', default=208.0, required=True)
    he_so_ot = fields.Float('Hệ số OT ngày thường', default=1.5, required=True)
    phu_cap_an_trua_ngay = fields.Float('Phụ cấp ăn trưa / ngày (VNĐ)', digits=(16, 0), default=35000)
    ty_le_bao_hiem = fields.Float('Tỷ lệ BHXH/BHYT/BHTN (%)', digits=(5, 2), default=10.5)
    phat_di_tre = fields.Float('Phạt đi muộn / lần (VNĐ)', digits=(16, 0), default=50000)

    trang_thai = fields.Selection([('dang_tinh', 'Đang tính toán'), ('da_chot', 'Đã chốt')], string='Trạng thái', default='dang_tinh', required=True)
    bang_luong_ids = fields.One2many('tinh_luong.bang_luong', 'ky_luong_id', string='Bảng lương chi tiết')
    tong_thuc_linh = fields.Float('Tổng thực lĩnh (VNĐ)', digits=(16, 0), compute='_compute_totals', store=True)

    _ky_luong_unique = models.Constraint('UNIQUE(ky_cong_id)', 'Kỳ lương cho kỳ công này đã tồn tại.')

    def _is_hr_admin(self):
        u = self.env.user
        return u.has_group('hr.group_hr_user') or u.has_group('base.group_system')

    def _check_hr_admin(self):
        if not self._is_hr_admin():
            raise AccessError('Chỉ Quản trị viên (Admin / Nhân sự) mới có quyền thực hiện thao tác này.')

    @api.depends('thang', 'nam')
    def _compute_ten_ky(self):
        for rec in self:
            rec.ten_ky = f"Bảng lương Kỳ {rec.thang:02d}/{rec.nam}"

    @api.depends('bang_luong_ids.thuc_linh')
    def _compute_totals(self):
        for rec in self:
            rec.tong_thuc_linh = round(sum(rec.bang_luong_ids.mapped('thuc_linh')))

    def action_recalculate(self):
        self._check_hr_admin()
        for ky in self:
            if ky.trang_thai == 'da_chot':
                raise UserError('Kỳ lương đã chốt, không thể chạy lại.')
            bl_model = self.env['tinh_luong.bang_luong'].sudo()
            for bc in ky.ky_cong_id.bang_cong_ids:
                emp = bc.employee_id
                vals = {
                    'bang_cong_id': bc.id,
                    'luong_co_ban': emp.luong_co_ban or 0.0,
                    'phu_cap': emp.phu_cap or 0.0,
                    'cong_thuc_te': bc.cong_thuc_te or 0.0,
                    'cong_phep_le': bc.cong_phep_le or 0.0,
                    'nghi_khong_luong': bc.nghi_khong_luong or 0.0,
                    'gio_cong': bc.gio_cong or 0.0,
                    'gio_ot_150': bc.gio_ot_150 or 0.0,
                    'gio_ot_200': bc.gio_ot_200 or 0.0,
                    'gio_ot_300': bc.gio_ot_300 or 0.0,
                    'gio_ot': bc.gio_ot or 0.0,
                    'so_lan_di_tre': bc.so_lan_di_tre or 0,
                }
                existing = bl_model.search([('ky_luong_id', '=', ky.id), ('employee_id', '=', emp.id)], limit=1)
                if existing:
                    existing.write(vals)
                else:
                    vals.update({'ky_luong_id': ky.id, 'employee_id': emp.id})
                    bl_model.create(vals)
        return True

    def action_close_period(self):
        self._check_hr_admin()
        for ky in self:
            if ky.trang_thai == 'da_chot':
                raise UserError('Kỳ lương đã được chốt trước đó.')
            not_ready = ky.bang_luong_ids.filtered(lambda l: l.trang_thai_cong not in ('da_duyet', 'da_khoa'))
            if not_ready:
                sample = ', '.join(not_ready[:5].mapped('ma_nv'))
                raise UserError(f'Còn {len(not_ready)} nhân sự chưa được duyệt bảng công ({sample}...). Vui lòng duyệt hết trước khi chốt kỳ lương.')
            ky.ky_cong_id.bang_cong_ids.write({'trang_thai': 'da_khoa'})
            ky.ky_cong_id.write({'trang_thai': 'da_khoa'})
            ky.write({'trang_thai': 'da_chot'})
            eval_model = self.env['tinh_luong.ho_so_danh_gia'].sudo()
            for bl in ky.bang_luong_ids:
                paid_days = (bl.cong_thuc_te or 0.0) + (bl.cong_phep_le or 0.0)
                if bl.so_lan_di_tre == 0 and paid_days >= ky.cong_chuan:
                    xep_loai, nhan_xet = 'xuat_sac', f'Chuyên cần xuất sắc: đủ {paid_days:g}/{ky.cong_chuan:g} công, 0 lần đi muộn, OT {bl.gio_ot:g}h.'
                elif bl.so_lan_di_tre <= 2 and paid_days >= ky.cong_chuan - 2:
                    xep_loai, nhan_xet = 'tot', f'Đạt yêu cầu: {paid_days:g}/{ky.cong_chuan:g} công, đi muộn {bl.so_lan_di_tre} lần, OT {bl.gio_ot:g}h.'
                else:
                    xep_loai, nhan_xet = 'can_cai_thien', f'Cần cải thiện chuyên cần: {paid_days:g}/{ky.cong_chuan:g} công, đi muộn {bl.so_lan_di_tre} lần.'
                existing = eval_model.search([('ky_luong_id', '=', ky.id), ('employee_id', '=', bl.employee_id.id)], limit=1)
                ev = {'gio_cong': bl.gio_cong, 'gio_ot': bl.gio_ot, 'so_lan_di_tre': bl.so_lan_di_tre, 'thuc_linh': bl.thuc_linh, 'xep_loai': xep_loai, 'nhan_xet': nhan_xet}
                if existing:
                    existing.write(ev)
                else:
                    ev.update({'ky_luong_id': ky.id, 'employee_id': bl.employee_id.id})
                    eval_model.create(ev)
        return True

    @api.model
    def get_dashboard_data(self, ky_luong_id=None, department_id=None, status=None, search=None):
        is_admin = self._is_hr_admin()
        kys = self.sudo().search([], order='nam desc, thang desc')
        if not kys:
            if is_admin:
                kc = self.env['cham_cong.ky_cong'].sudo().search([], order='nam desc, thang desc', limit=1)
                if not kc:
                    return {'is_admin': True, 'periods': [], 'current_period': None, 'summary': {}, 'departments': [], 'lines': []}
                ky = self.sudo().create({'ky_cong_id': kc.id, 'cong_chuan': kc.cong_chuan or 26.0})
                ky.action_recalculate()
                kys = ky
            else:
                return {'is_admin': False, 'periods': [], 'current_period': None, 'summary': {}, 'departments': [], 'lines': []}
        else:
            ky = self.sudo().browse(int(ky_luong_id)) if ky_luong_id else kys[0]
            if not ky.exists():
                ky = kys[0]
        domain = [('ky_luong_id', '=', ky.id)]
        if is_admin:
            if department_id:
                domain.append(('department_id', '=', int(department_id)))
            if status and status != 'all':
                domain.append(('trang_thai_cong', '=', status))
            if search:
                s = search.strip()
                domain += ['|', ('ma_nv', 'ilike', s), ('ten_nv', 'ilike', s)]
            all_lines = ky.bang_luong_ids
            depts = self.env['hr.department'].sudo().search([], order='name asc')
        else:
            domain.append(('employee_id.user_id', '=', self.env.uid))
            all_lines = self.env['tinh_luong.bang_luong'].sudo().search([('ky_luong_id', '=', ky.id), ('employee_id.user_id', '=', self.env.uid)])
            depts = self.env['hr.department']
        lines = self.env['tinh_luong.bang_luong'].sudo().search(domain, order='ma_nv asc, ten_nv asc')
        filtered_net = round(sum(lines.mapped('thuc_linh')))
        return {
            'is_admin': is_admin,
            'periods': [{'id': k.id, 'name': k.ten_ky, 'trang_thai': k.trang_thai} for k in kys],
            'current_period': {
                'id': ky.id, 'name': ky.ten_ky, 'thang': ky.thang, 'nam': ky.nam,
                'cong_chuan': ky.cong_chuan, 'phu_cap_an_trua_ngay': ky.phu_cap_an_trua_ngay,
                'ty_le_bao_hiem': ky.ty_le_bao_hiem, 'phat_di_tre': ky.phat_di_tre, 'trang_thai': ky.trang_thai,
            },
            'summary': {
                'total': len(all_lines),
                'approved': len(all_lines.filtered(lambda l: l.trang_thai_cong in ('da_duyet', 'da_khoa'))),
                'pending': len(all_lines.filtered(lambda l: l.trang_thai_cong == 'cho_duyet')),
                'review': len(all_lines.filtered(lambda l: l.trang_thai_cong == 'can_ra_soat')),
                'total_net': round(sum(all_lines.mapped('thuc_linh'))),
                'filtered_net': filtered_net,
                'total_ot_phu_cap': round(sum(all_lines.mapped('tong_ot_phu_cap'))),
                'total_khau_tru': round(sum(all_lines.mapped('tong_khau_tru'))),
            },
            'departments': [{'id': d.id, 'name': d.name} for d in depts],
            'lines': [l._to_dict() for l in lines],
        }


class BangLuong(models.Model):
    _name = 'tinh_luong.bang_luong'
    _description = 'Dòng bảng lương tháng nhân viên'
    _order = 'ma_nv asc, id asc'

    ky_luong_id = fields.Many2one('tinh_luong.ky_luong', string='Kỳ lương', required=True, ondelete='cascade', index=True)
    bang_cong_id = fields.Many2one('cham_cong.bang_cong', string='Bảng công liên kết', ondelete='set null')
    employee_id = fields.Many2one('hr.employee', string='Nhân viên', required=True, ondelete='cascade', index=True)
    ma_nv = fields.Char('Mã NV', compute='_compute_ma_nv', store=True)
    ten_nv = fields.Char('Họ tên', related='employee_id.name', store=True)
    department_id = fields.Many2one('hr.department', related='employee_id.department_id', string='Phòng ban', store=True)
    chuc_danh = fields.Char('Chức danh', related='employee_id.job_title', store=True)

    luong_co_ban = fields.Float('Lương cơ bản', digits=(16, 0), default=0.0)
    phu_cap = fields.Float('Phụ cấp cố định', digits=(16, 0), default=0.0)
    cong_thuc_te = fields.Float('Công thực tế', digits=(5, 1), default=0.0)
    cong_phep_le = fields.Float('Công phép/lễ', digits=(5, 1), default=0.0)
    nghi_khong_luong = fields.Float('Nghỉ không lương', digits=(5, 1), default=0.0)
    gio_cong = fields.Float('Giờ công', digits=(7, 2), default=0.0)
    gio_ot_150 = fields.Float('OT 150% (h)', digits=(6, 1), default=0.0)
    gio_ot_200 = fields.Float('OT 200% (h)', digits=(6, 1), default=0.0)
    gio_ot_300 = fields.Float('OT 300% (h)', digits=(6, 1), default=0.0)
    gio_ot = fields.Float('Tổng OT (h)', digits=(7, 2), default=0.0)
    so_lan_di_tre = fields.Integer('Số lần đi muộn', default=0)

    don_gia_ngay = fields.Float('Đơn giá ngày', digits=(16, 2), compute='_compute_salary', store=True)
    don_gia_gio = fields.Float('Đơn giá giờ', digits=(16, 2), compute='_compute_salary', store=True)
    tien_cong = fields.Float('(A) Lương công', digits=(16, 0), compute='_compute_salary', store=True)
    tien_ot_150 = fields.Float('OT 150%', digits=(16, 0), compute='_compute_salary', store=True)
    tien_ot_200 = fields.Float('OT 200%', digits=(16, 0), compute='_compute_salary', store=True)
    tien_ot_300 = fields.Float('OT 300%', digits=(16, 0), compute='_compute_salary', store=True)
    tien_ot = fields.Float('Tổng tiền OT', digits=(16, 0), compute='_compute_salary', store=True)
    phu_cap_an_trua = fields.Float('Phụ cấp ăn trưa', digits=(16, 0), compute='_compute_salary', store=True)
    tong_ot_phu_cap = fields.Float('(B) OT & Phụ cấp', digits=(16, 0), compute='_compute_salary', store=True)
    tong_thu_nhap = fields.Float('Tổng thu nhập (GROSS)', digits=(16, 0), compute='_compute_salary', store=True)
    khau_tru_bh = fields.Float('BHXH/BHYT/BHTN (10.5%)', digits=(16, 0), compute='_compute_salary', store=True)
    khau_tru_tre = fields.Float('Phạt đi muộn', digits=(16, 0), compute='_compute_salary', store=True)
    tong_khau_tru = fields.Float('(C) Tổng khấu trừ', digits=(16, 0), compute='_compute_salary', store=True)
    thuc_linh = fields.Float('Thực lĩnh (NET)', digits=(16, 0), compute='_compute_salary', store=True)

    trang_thai_cong = fields.Selection(related='bang_cong_id.trang_thai', string='Trạng thái công', store=False)
    ghi_chu_cong = fields.Char(related='bang_cong_id.ghi_chu', string='Ghi chú công', store=False)

    _bl_unique = models.Constraint('UNIQUE(ky_luong_id, employee_id)', 'Mỗi nhân viên chỉ có một dòng lương mỗi kỳ.')

    @api.depends('employee_id.barcode')
    def _compute_ma_nv(self):
        for rec in self:
            rec.ma_nv = rec.sudo().employee_id.barcode or (f'EMP{rec.employee_id.id:03d}' if rec.employee_id else '')

    def _is_hr_admin(self):
        u = self.env.user
        return u.has_group('hr.group_hr_user') or u.has_group('base.group_system')

    @api.depends(
        'luong_co_ban', 'phu_cap', 'cong_thuc_te', 'cong_phep_le',
        'gio_ot_150', 'gio_ot_200', 'gio_ot_300', 'so_lan_di_tre',
        'ky_luong_id.cong_chuan', 'ky_luong_id.phu_cap_an_trua_ngay',
        'ky_luong_id.ty_le_bao_hiem', 'ky_luong_id.phat_di_tre',
    )
    def _compute_salary(self):
        for rec in self:
            std_days = rec.ky_luong_id.cong_chuan or 26.0
            meal_rate = rec.ky_luong_id.phu_cap_an_trua_ngay if rec.ky_luong_id.phu_cap_an_trua_ngay is not None else 35000.0
            ins_rate = (rec.ky_luong_id.ty_le_bao_hiem if rec.ky_luong_id.ty_le_bao_hiem is not None else 10.5) / 100.0
            late_rate = rec.ky_luong_id.phat_di_tre if rec.ky_luong_id.phat_di_tre is not None else 50000.0

            base = rec.luong_co_ban or 0.0
            daily = base / std_days if std_days > 0 else 0.0
            hourly = daily / 8.0
            paid_days = (rec.cong_thuc_te or 0.0) + (rec.cong_phep_le or 0.0)

            luong_cong = round(daily * paid_days)
            ot150 = round((rec.gio_ot_150 or 0.0) * hourly * 1.5)
            ot200 = round((rec.gio_ot_200 or 0.0) * hourly * 2.0)
            ot300 = round((rec.gio_ot_300 or 0.0) * hourly * 3.0)
            tong_ot = ot150 + ot200 + ot300
            an_trua = round((rec.cong_thuc_te or 0.0) * meal_rate)
            fixed_allow = round(rec.phu_cap or 0.0)
            b_total = tong_ot + an_trua + fixed_allow
            gross = luong_cong + b_total

            bh = round(base * ins_rate)
            phat = round((rec.so_lan_di_tre or 0) * late_rate)
            c_total = bh + phat
            net = gross - c_total

            rec.don_gia_ngay = daily
            rec.don_gia_gio = hourly
            rec.tien_cong = luong_cong
            rec.tien_ot_150 = ot150
            rec.tien_ot_200 = ot200
            rec.tien_ot_300 = ot300
            rec.tien_ot = tong_ot
            rec.phu_cap_an_trua = an_trua
            rec.tong_ot_phu_cap = b_total
            rec.tong_thu_nhap = gross
            rec.khau_tru_bh = bh
            rec.khau_tru_tre = phat
            rec.tong_khau_tru = c_total
            rec.thuc_linh = net

    def action_request_review(self, reason=''):
        if not self._is_hr_admin():
            raise AccessError('Chỉ Quản trị viên (Admin / Nhân sự) mới có quyền gửi yêu cầu rà soát từ Tính lương.')
        for rec in self:
            if rec.ky_luong_id.trang_thai == 'da_chot':
                raise UserError('Kỳ lương đã chốt, không thể gửi yêu cầu rà soát.')
            if not rec.bang_cong_id:
                raise UserError('Chưa tìm thấy dòng bảng công liên kết.')
            rec.bang_cong_id.action_mark_review(reason=reason or 'Đề nghị rà soát từ bộ phận Tính lương', source='tinh_luong')
        return True

    def action_submit_complaint(self, reason=''):
        for rec in self:
            if not self._is_hr_admin() and rec.employee_id.user_id.id != self.env.uid:
                raise AccessError('Bạn chỉ có thể khiếu nại bảng lương của chính mình.')
            if rec.ky_luong_id.trang_thai == 'da_chot':
                raise UserError('Kỳ lương đã chốt, vui lòng liên hệ trực tiếp Admin.')
            if not rec.bang_cong_id:
                raise UserError('Chưa tìm thấy dòng bảng công liên kết.')
            rec.bang_cong_id.action_submit_complaint(reason=reason)
        return True

    def _to_dict(self):
        self.ensure_one()
        std_days = self.ky_luong_id.cong_chuan or 26.0
        paid_days = round((self.cong_thuc_te or 0.0) + (self.cong_phep_le or 0.0), 1)
        return {
            'id': self.id, 'employee_id': self.employee_id.id, 'ma_nv': self.ma_nv or f'EMP{self.employee_id.id:03d}',
            'ten_nv': self.ten_nv or '', 'department_name': self.department_id.name or '', 'chuc_danh': self.chuc_danh or '',
            'period_name': self.ky_luong_id.ten_ky,
            'period_short': f'{self.ky_luong_id.thang:02d}/{self.ky_luong_id.nam}',
            'cong_chuan': round(std_days, 1),
            'cong_thuc_te': round(self.cong_thuc_te or 0.0, 1),
            'cong_phep_le': round(self.cong_phep_le or 0.0, 1),
            'cong_huong_luong': paid_days,
            'phu_cap_an_trua_ngay': round(self.ky_luong_id.phu_cap_an_trua_ngay or 35000),
            'ty_le_bao_hiem': self.ky_luong_id.ty_le_bao_hiem or 10.5,
            'phat_di_tre': round(self.ky_luong_id.phat_di_tre or 50000),
            'luong_co_ban': round(self.luong_co_ban or 0),
            'phu_cap': round(self.phu_cap or 0),
            'don_gia_ngay': round(self.don_gia_ngay or 0),
            'don_gia_gio': round(self.don_gia_gio or 0),
            'tien_cong': round(self.tien_cong or 0),
            'gio_ot_150': round(self.gio_ot_150 or 0.0, 1),
            'gio_ot_200': round(self.gio_ot_200 or 0.0, 1),
            'gio_ot_300': round(self.gio_ot_300 or 0.0, 1),
            'tien_ot_150': round(self.tien_ot_150 or 0),
            'tien_ot_200': round(self.tien_ot_200 or 0),
            'tien_ot_300': round(self.tien_ot_300 or 0),
            'tien_ot': round(self.tien_ot or 0),
            'phu_cap_an_trua': round(self.phu_cap_an_trua or 0),
            'tong_ot_phu_cap': round(self.tong_ot_phu_cap or 0),
            'tong_thu_nhap': round(self.tong_thu_nhap or 0),
            'khau_tru_bh': round(self.khau_tru_bh or 0),
            'so_lan_di_tre': self.so_lan_di_tre or 0,
            'khau_tru_tre': round(self.khau_tru_tre or 0),
            'tong_khau_tru': round(self.tong_khau_tru or 0),
            'thuc_linh': round(self.thuc_linh or 0),
            'trang_thai_cong': self.trang_thai_cong or 'cho_duyet',
            'ghi_chu_cong': self.ghi_chu_cong or '',
        }

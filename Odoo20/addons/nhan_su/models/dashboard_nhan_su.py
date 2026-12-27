# -*- coding: utf-8 -*-

from odoo import api, fields, models


class DashboardNhanSu(models.Model):
    _name = 'dashboard_nhan_su'
    _description = 'Dashboard Quản lý Nhân sự'

    name = fields.Char(string='Tên', required=True, default='Dashboard nhân sự')

    tong_nhan_vien = fields.Integer(string='Tổng nhân viên', compute='_compute_stats')
    tong_don_vi = fields.Integer(string='Tổng đơn vị/phòng ban', compute='_compute_stats')
    tong_chuc_vu = fields.Integer(string='Tổng chức vụ', compute='_compute_stats')
    nhan_vien_co_chung_chi = fields.Integer(string='Nhân viên có chứng chỉ/bằng cấp', compute='_compute_stats')
    tong_lich_su_cong_tac = fields.Integer(string='Tổng lịch sử công tác', compute='_compute_stats')
    tong_loai_chung_chi = fields.Integer(string='Loại chứng chỉ/bằng cấp', compute='_compute_stats')
    recent_nhan_vien_ids = fields.Many2many(
        'nhan_vien',
        string='Nhân viên mới thêm gần đây',
        compute='_compute_stats',
    )

    @api.depends()
    def _compute_stats(self):
        tong_nv = self.env['nhan_vien'].search_count([])
        tong_dv = self.env['don_vi'].search_count([])
        tong_cv = self.env['chuc_vu'].search_count([])
        tong_ls = self.env['lich_su_cong_tac'].search_count([])
        tong_loai_cc = self.env['chung_chi_bang_cap'].search_count([])
        nv_co_cc = len(self.env['danh_sach_chung_chi_bang_cap'].read_group([], ['nhan_vien_id']))
        recent_nhan_vien_ids = self.env['nhan_vien'].search([], order='id desc', limit=5)
        for record in self:
            record.tong_nhan_vien = tong_nv
            record.tong_don_vi = tong_dv
            record.tong_chuc_vu = tong_cv
            record.nhan_vien_co_chung_chi = nv_co_cc
            record.tong_lich_su_cong_tac = tong_ls
            record.tong_loai_chung_chi = tong_loai_cc
            record.recent_nhan_vien_ids = recent_nhan_vien_ids

    def action_refresh(self):
        return {'type': 'ir.actions.client', 'tag': 'reload'}

    def action_open_nhan_vien(self):
        return self.env.ref('nhan_su.action_nhan_vien').read()[0]

    def action_create_nhan_vien(self):
        action = self.env.ref('nhan_su.action_nhan_vien').read()[0]
        action['view_mode'] = 'form'
        action['views'] = [(self.env.ref('nhan_su.view_nhan_vien_form').id, 'form')]
        action['target'] = 'current'
        action['context'] = dict(self.env.context, form_view_initial_mode='edit')
        return action

    def action_open_don_vi(self):
        return self.env.ref('nhan_su.action_don_vi').read()[0]

    def action_open_chuc_vu(self):
        return self.env.ref('nhan_su.action_chuc_vu').read()[0]

    def action_open_chung_chi(self):
        return self.env.ref('nhan_su.action_chung_chi_bang_cap').read()[0]

    def action_open_danh_sach_chung_chi(self):
        return self.env.ref('nhan_su.action_danh_sach_chung_chi_bang_cap').read()[0]

    def action_open_lich_su(self):
        return self.env.ref('nhan_su.action_lich_su_cong_tac').read()[0]

    # DNU_LINE_HR_V8 : server-side read-only HR analytics.
    def _dnu_hr8_check(self):
        from odoo.exceptions import AccessError
        u = self.env.user
        if not (u.has_group('nhan_su.group_nhan_su_nhan_su') or
                u.has_group('nhan_su.group_nhan_su_quan_tri')):
            raise AccessError('Bạn không có quyền xem Dashboard nhân sự.')

    @api.model
    def dnu_hr8_data(self, department_id=0):
        from datetime import date
        from collections import Counter
        from odoo.exceptions import UserError
        self._dnu_hr8_check()
        if type(department_id) is not int or department_id < 0:
            raise UserError('Phòng ban không hợp lệ.')
        today = fields.Date.context_today(self)
        employees = self.env['nhan_vien'].search_read(
            [], ['id','ho_va_ten','phong_ban_id','chuc_vu_id','trang_thai_lam_viec',
                 'ngay_vao_lam','user_id'], order='id desc', limit=10001)
        if len(employees)>10000:
            raise UserError('Có quá nhiều hồ sơ để hiển thị. Hãy dùng báo cáo nhân sự Odoo.')
        def rel(row, key):
            val = row.get(key)
            return (val[0], val[1]) if val else (0, 'Chưa phân bổ')
        def groups(rows, key):
            out = Counter(rel(r,key) for r in rows)
            return [{'id':i,'label':label,'value':n} for (i,label),n in
                    sorted(out.items(),key=lambda kv:(-kv[1],kv[0][1].casefold(),kv[0][0]))]
        options = groups(employees,'phong_ban_id')
        if department_id and department_id not in {r['id'] for r in options}:
            raise UserError('Không tìm thấy phòng ban trong phạm vi quyền của bạn.')
        rows = [r for r in employees if not department_id or rel(r,'phong_ban_id')[0]==department_id]
        ids = [r['id'] for r in rows]
        statuses = Counter(r.get('trang_thai_lam_viec') or '' for r in rows)
        counts = [('dang_lam_viec','Đang làm việc'),('tam_nghi','Tạm nghỉ'),('nghi_viec','Đã nghỉ việc')]
        status = [{'label':label,'value':statuses[k]} for k,label in counts]
        other = len(rows)-sum(s['value'] for s in status)
        if other: status.append({'label':'Chưa xác định','value':other})
        certs = self.env['danh_sach_chung_chi_bang_cap'].search_read(
            [('nhan_vien_id','in',ids)], ['nhan_vien_id'], limit=50001) if ids else []
        if len(certs)>50000: raise UserError('Có quá nhiều chứng chỉ để tổng hợp.')
        certified = len({r['nhan_vien_id'][0] for r in certs if r.get('nhan_vien_id')})
        months = []
        for offset in range(11,-1,-1):
            y,m = divmod(today.year*12+today.month-1-offset,12)
            months.append({'key':f'{y:04d}-{m+1:02d}','label':f'{m+1:02d}/{str(y)[-2:]}','value':0})
        month_index = {r['key']:r for r in months}
        missing_join = 0
        for r in rows:
            raw = r.get('ngay_vao_lam')
            if not raw:
                missing_join += 1
                continue
            joined = fields.Date.to_date(raw)
            if joined and joined<=today:
                key = joined.strftime('%Y-%m')
                if key in month_index: month_index[key]['value'] += 1
        return {
            'today': today.isoformat(), 'department': department_id, 'options': options,
            'total':len(rows), 'active':statuses['dang_lam_viec'],
            'departments':groups(rows,'phong_ban_id'), 'positions':groups(rows,'chuc_vu_id'),
            'catalog_departments': self.env['don_vi'].search_count([]),
            'catalog_positions': self.env['chuc_vu'].search_count([]),
            'cert_types':self.env['chung_chi_bang_cap'].search_count([]),
            'certified':certified, 'accounts':sum(bool(r.get('user_id')) for r in rows),
            'history':self.env['lich_su_cong_tac'].search_count([('nhan_vien_id','in',ids)]) if ids else 0,
            'status':status,'months':months,'missing_join':missing_join,
            'recent':[{'id':r['id'], 'name':r['ho_va_ten'] or 'Nhân viên',
                       'department':rel(r,'phong_ban_id')[1], 'position':rel(r,'chuc_vu_id')[1],
                       'joined':str(r['ngay_vao_lam']) if r.get('ngay_vao_lam') else '',
                       'status':dict(counts).get(r.get('trang_thai_lam_viec'),'Chưa xác định'),
                       'status_key':r.get('trang_thai_lam_viec') or '',
                       'account':bool(r.get('user_id'))} for r in rows[:8]],
        }

    @api.model
    def dnu_hr8_create_action(self):
        self._dnu_hr8_check()
        return self.action_create_nhan_vien()

    @api.model
    def open_dashboard(self):
        self._dnu_hr8_check()
        return {'name':'Dashboard nhân sự', 'type':'ir.actions.client',
                'tag':'dnu_native_hr.hr_analytics_v8', 'target':'current'}

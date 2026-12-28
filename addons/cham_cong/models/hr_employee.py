# -*- coding: utf-8 -*-
import secrets
import string
from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    ca_lam_viec_id = fields.Many2one('cham_cong.ca_lam_viec', string='Ca làm việc')
    trang_thai_hd = fields.Selection(
        [('chinh_thuc', 'Chính thức'), ('thu_viec', 'Thử việc'), ('thai_san', 'Thai sản')],
        string='Trạng thái hợp đồng', default='chinh_thuc',
    )
    khuon_mat_ids = fields.One2many('cham_cong.khuon_mat', 'employee_id', string='Mẫu khuôn mặt')
    so_mau_khuon_mat = fields.Integer('Số mẫu khuôn mặt', compute='_compute_face_stats', store=True)
    da_dang_ky_khuon_mat = fields.Boolean('Đã đăng ký khuôn mặt', compute='_compute_face_stats', store=True)

    @api.depends('khuon_mat_ids.active')
    def _compute_face_stats(self):
        for emp in self:
            count = len(emp.khuon_mat_ids.filtered('active'))
            emp.so_mau_khuon_mat = count
            emp.da_dang_ky_khuon_mat = count > 0

    def _check_hr_admin(self):
        u = self.env.user
        if not (u.has_group('hr.group_hr_user') or u.has_group('base.group_system')):
            raise AccessError('Chỉ Quản trị viên (Admin / Nhân sự) mới có quyền thực hiện thao tác này.')

    @api.model
    def _resolve_shift_by_dept_and_job(self, department=None, job=None, job_title=None):
        """Tự động chọn ca làm việc chuẩn theo Vị trí / Chức danh & Phòng ban (khớp bộ khung 5 ca)."""
        Ca = self.env['cham_cong.ca_lam_viec'].sudo()
        active_cas = Ca.search([('active', '=', True)], order='sequence asc, id asc')
        if not active_cas:
            return Ca
        by_code = {c.ma_ca: c for c in active_cas}

        pos_text = ' '.join(filter(None, [
            (job.name if job else '') or '',
            job_title or '',
        ])).lower()
        dept_text = ((department.name if department else '') or '').lower()

        # 1. Ưu tiên theo Vị trí / Chức danh đặc thù
        if any(k in pos_text for k in ('thực tập', 'intern', 'cộng tác viên', 'ctv', 'part-time', 'part time', 'bán thời gian')):
            if 'chiều' in pos_text and 'PART-02' in by_code:
                return by_code['PART-02']
            if 'PART-01' in by_code:
                return by_code['PART-01']

        if any(k in pos_text for k in ('it support', 'trực hệ thống', 'trực ca', 'cskh', 'chăm sóc khách hàng', 'tổng đài', 'vận hành', 'operator', 'ca chiều')):
            if 'ca chiều' in pos_text and 'CA-CHIEU' in by_code:
                return by_code['CA-CHIEU']
            if 'CA-SANG' in by_code:
                return by_code['CA-SANG']

        if any(k in pos_text for k in (
            'dev', 'lập trình', 'kỹ sư phần mềm', 'software', 'qa', 'qc', 'tester', 'kiểm thử',
            'business analyst', ' ba ', 'thiết kế', 'designer', 'ui/ux', 'product',
            'giám đốc', 'trưởng phòng', 'quản lý', 'manager', 'director', 'tech lead', 'team lead',
        )) or pos_text.strip() in ('ba', 'qa', 'qc', 'dev'):
            if 'HC-FLEX' in by_code:
                return by_code['HC-FLEX']

        # 2. Theo Phòng ban đã cấu hình trên Ca làm việc
        if department:
            dept_ca = active_cas.filtered(lambda c: department.id in c.department_ids.ids)[:1]
            if dept_ca:
                return dept_ca
            if any(k in dept_text for k in ('kỹ thuật', 'phần mềm', 'thiết kế', 'công nghệ', 'sản phẩm', 'marketing')):
                if 'HC-FLEX' in by_code:
                    return by_code['HC-FLEX']
            if any(k in dept_text for k in ('chăm sóc', 'cskh', 'vận hành', 'hỗ trợ', 'trực')):
                if 'CA-SANG' in by_code:
                    return by_code['CA-SANG']

        # 3. Mặc định khối văn phòng / Back-office / Nhân sự / Kế toán / Kinh doanh
        return by_code.get('HC-01') or active_cas[:1]

    @api.onchange('department_id', 'job_id', 'job_title')
    def _onchange_dept_job_assign_shift(self):
        for emp in self:
            shift = emp._resolve_shift_by_dept_and_job(
                department=emp.department_id,
                job=emp.job_id,
                job_title=emp.job_title,
            )
            if shift:
                emp.ca_lam_viec_id = shift.id

    @api.model_create_multi
    def create(self, vals_list):
        Dept = self.env['hr.department'].sudo()
        Job = self.env['hr.job'].sudo()
        for vals in vals_list:
            if not vals.get('ca_lam_viec_id'):
                dept = Dept.browse(vals['department_id']) if vals.get('department_id') else None
                job = Job.browse(vals['job_id']) if vals.get('job_id') else None
                shift = self._resolve_shift_by_dept_and_job(dept, job, vals.get('job_title'))
                if shift:
                    vals['ca_lam_viec_id'] = shift.id
        records = super().create(vals_list)
        phan_ca = self.env['cham_cong.phan_ca'].sudo()
        for emp in records:
            if emp.ca_lam_viec_id:
                phan_ca.assign_shift_effective(
                    emp, emp.ca_lam_viec_id,
                    ghi_chu='Tự động phân ca theo Phòng ban / Vị trí khi tạo hồ sơ',
                )
        return records

    def write(self, vals):
        # Nếu đổi phòng ban / vị trí mà KHÔNG chỉ định tay ca_lam_viec_id thì tự cập nhật ca tương ứng
        auto_assign = any(k in vals for k in ('department_id', 'job_id', 'job_title')) and 'ca_lam_viec_id' not in vals
        res = super().write(vals)
        if auto_assign and not self.env.context.get('skip_auto_shift'):
            phan_ca = self.env['cham_cong.phan_ca'].sudo()
            for emp in self:
                shift = emp._resolve_shift_by_dept_and_job(emp.department_id, emp.job_id, emp.job_title)
                if shift and emp.ca_lam_viec_id.id != shift.id:
                    emp.with_context(skip_auto_shift=True).sudo().write({'ca_lam_viec_id': shift.id})
                    phan_ca.assign_shift_effective(
                        emp, shift,
                        ghi_chu='Tự động cập nhật ca theo Phòng ban / Vị trí mới',
                    )
        elif 'ca_lam_viec_id' in vals and vals.get('ca_lam_viec_id') and not self.env.context.get('skip_auto_shift'):
            phan_ca = self.env['cham_cong.phan_ca'].sudo()
            ca = self.env['cham_cong.ca_lam_viec'].sudo().browse(vals['ca_lam_viec_id'])
            if ca.exists():
                for emp in self:
                    phan_ca.assign_shift_effective(emp, ca, ghi_chu='Cập nhật ca từ hồ sơ nhân viên')
        return res

    def action_open_face_enrollment(self):
        self.ensure_one()
        self._check_hr_admin()
        return {'type': 'ir.actions.act_url', 'url': f'/cham-cong/dang-ky?employee_id={self.id}', 'target': 'new'}

    @api.model
    def action_open_my_profile(self):
        return {
            'type': 'ir.actions.client',
            'name': 'Hồ sơ của tôi',
            'tag': 'cham_cong.my_profile',
        }

    @api.model
    def get_my_profile_data(self):
        """Trả về thông tin cá nhân & đánh giá của chính user đang đăng nhập (chỉ đọc)."""
        emp = self.sudo().search([('user_id', '=', self.env.uid)], limit=1)
        if not emp:
            return {
                'ok': False,
                'message': 'Tài khoản của bạn chưa được liên kết với hồ sơ nhân viên nào. Vui lòng liên hệ Admin.',
            }
        parts = (emp.name or 'NV').strip().split()
        initials = (parts[0][0] + (parts[-1][0] if len(parts) > 1 else '')).upper()
        evals = []
        if 'tinh_luong.ho_so_danh_gia' in self.env:
            sel_map = dict(self.env['tinh_luong.ho_so_danh_gia']._fields['xep_loai'].selection)
            for ev in self.env['tinh_luong.ho_so_danh_gia'].sudo().search([('employee_id', '=', emp.id)], order='nam desc, thang desc'):
                evals.append({
                    'id': ev.id,
                    'ky_luong': ev.ky_luong_id.ten_ky or f'{ev.thang:02d}/{ev.nam}',
                    'gio_cong': round(ev.gio_cong or 0.0, 2),
                    'gio_ot': round(ev.gio_ot or 0.0, 2),
                    'so_lan_di_tre': ev.so_lan_di_tre or 0,
                    'thuc_linh': round(ev.thuc_linh or 0.0),
                    'xep_loai_label': sel_map.get(ev.xep_loai, ev.xep_loai or ''),
                    'nhan_xet': ev.nhan_xet or '',
                })
        return {
            'ok': True,
            'employee': {
                'id': emp.id,
                'name': emp.name or '',
                'initials': initials,
                'avatar_url': f'/web/image/hr.employee/{emp.id}/avatar_128' if emp.image_128 else '',
                'ma_nv': emp.barcode or f'EMP{emp.id:03d}',
                'department': emp.department_id.name or '',
                'job': emp.job_title or emp.job_id.name or '',
                'work_email': emp.work_email or '',
                'private_email': emp.private_email or '',
                'phone': emp.mobile_phone or emp.work_phone or emp.private_phone or '',
                'birthday': emp.birthday.strftime('%d/%m/%Y') if emp.birthday else '',
                'place_of_birth': emp.place_of_birth or emp.private_city or '',
                'manager': emp.parent_id.name or '',
                'shift': emp.ca_lam_viec_id.display_label if emp.ca_lam_viec_id else '',
                'login': emp.user_id.login or '',
                'luong_co_ban': getattr(emp, 'luong_co_ban', 0) or 0,
                'phu_cap': getattr(emp, 'phu_cap', 0) or 0,
                'study_field': emp.study_field or '',
                'so_mau_khuon_mat': emp.so_mau_khuon_mat or 0,
            },
            'evaluations': evals,
        }

    def action_create_employee_user(self):
        """Giai đoạn 3: Admin tạo tài khoản Nhân viên bằng Email và gửi email kích hoạt để nhân viên tự đặt mật khẩu."""
        self.ensure_one()
        self._check_hr_admin()
        email = (self.work_email or self.private_email or '').strip().lower()
        if not email or '@' not in email:
            raise UserError('Vui lòng nhập Email công việc (hoặc Email cá nhân) hợp lệ cho nhân viên trước khi tạo tài khoản.')

        user_model = self.env['res.users'].sudo()
        existing_user = self.user_id
        if not existing_user:
            other_user = user_model.search([('login', '=ilike', email)], limit=1)
            if other_user:
                other_emp = self.sudo().search([('user_id', '=', other_user.id), ('id', '!=', self.id)], limit=1)
                if other_emp:
                    raise UserError(f'Email {email} đã được liên kết với nhân viên {other_emp.name}.')
                existing_user = other_user

        group_user = self.env.ref('base.group_user')
        group_att_own = self.env.ref('hr_attendance.group_hr_attendance_own')

        if existing_user:
            upd = {'email': email, 'active': True, 'name': self.name}
            # Upgrade Portal user -> Internal Employee role (never downgrade HR Admin!)
            if existing_user.share or not (existing_user.has_group('hr.group_hr_user') or existing_user.has_group('base.group_system')):
                if existing_user.share:
                    upd['group_ids'] = [(6, 0, [group_user.id, group_att_own.id])]
            existing_user.write(upd)
            user = existing_user
            if self.user_id.id != user.id:
                self.sudo().write({'user_id': user.id})
        else:
            # Random unusable initial password; employee MUST set their own password via activation link
            init_pwd = ''.join(secrets.choice(string.ascii_letters + string.digits) for _ in range(24))
            user = user_model.with_context(no_reset_password=True).create({
                'name': self.name,
                'login': email,
                'email': email,
                'password': init_pwd,
                'group_ids': [(6, 0, [group_user.id, group_att_own.id])],
            })
            self.sudo().write({'user_id': user.id})

        if not self.ca_lam_viec_id:
            ca = self._resolve_shift_by_dept_and_job(self.department_id, self.job_id, self.job_title)
            if ca:
                self.sudo().write({'ca_lam_viec_id': ca.id})
        if self.work_email != email:
            self.sudo().write({'work_email': email})
        ky = self.env['cham_cong.ky_cong'].sudo().search([], order='nam desc, thang desc', limit=1)
        if ky and ky.trang_thai != 'da_khoa':
            ky._sync_employee_line(self)
        res = self.env['cham_cong.email_service'].sudo().send_activation_email(self, user)
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'Kích hoạt tài khoản Nhân viên',
                'message': res['message'] if res['ok'] else f"Đã tạo tài khoản ({email}) nhưng lỗi gửi email: {res['message']}",
                'type': 'success' if res['ok'] else 'warning',
                'sticky': not res['ok'],
            },
        }

    def action_send_reset_password_email(self):
        """Giai đoạn 5: Gửi email đặt lại mật khẩu qua EmailService."""
        self.ensure_one()
        self._check_hr_admin()
        if not self.user_id:
            raise UserError('Nhân viên này chưa có tài khoản. Hãy bấm "Tạo tài khoản & Gửi email kích hoạt" trước.')
        res = self.env['cham_cong.email_service'].sudo().send_password_reset_email(self.user_id)
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'Đặt lại mật khẩu',
                'message': res['message'],
                'type': 'success' if res['ok'] else 'warning',
                'sticky': not res['ok'],
            },
        }

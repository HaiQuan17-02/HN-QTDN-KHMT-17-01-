# -*- coding: utf-8 -*-
import logging
from odoo import models

_logger = logging.getLogger(__name__)


class ResUsers(models.Model):
    _inherit = 'res.users'

    def _find_or_create_employee_for_invite(self, user):
        """Tìm hoặc tự động tạo hồ sơ nhân viên khi Admin Invite / tạo user mới."""
        emp_model = self.env['hr.employee'].sudo()
        email = (user.email or user.login or '').strip().lower()

        emp = emp_model.search([('user_id', '=', user.id)], limit=1)
        if not emp and email:
            emp = emp_model.search([
                ('user_id', '=', False),
                '|', ('work_email', '=ilike', email), ('private_email', '=ilike', email),
            ], limit=1)
            if emp:
                emp.write({'user_id': user.id})

        if not emp:
            ca = emp_model._resolve_shift_by_dept_and_job()
            emp = emp_model.create({
                'name': user.name or email.split('@')[0],
                'work_email': email,
                'user_id': user.id,
                'ca_lam_viec_id': ca.id if ca else False,
            })
        elif not emp.ca_lam_viec_id:
            ca = emp_model._resolve_shift_by_dept_and_job(emp.department_id, emp.job_id, emp.job_title)
            if ca:
                emp.write({'ca_lam_viec_id': ca.id})

        # Ensure internal employee role (never downgrade HR Admin!)
        if user.share:
            grp_user = self.env.ref('base.group_user')
            grp_att_own = self.env.ref('hr_attendance.group_hr_attendance_own')
            user.sudo().write({'group_ids': [(6, 0, [grp_user.id, grp_att_own.id])]})

        # Sync into latest open attendance period so dashboards show the new employee right away
        ky = self.env['cham_cong.ky_cong'].sudo().search([], order='nam desc, thang desc', limit=1)
        if ky and ky.trang_thai != 'da_khoa':
            ky._sync_employee_line(emp)

        return emp

    def _action_reset_password(self, signup_type='reset'):
        """Invite / tạo user mới -> luôn gửi link KÍCH HOẠT TÀI KHOẢN; Quên mật khẩu -> gửi link đặt lại mật khẩu."""
        email_svc = self.env['cham_cong.email_service'].sudo()
        if not email_svc.get_active_mail_server():
            return super()._action_reset_password(signup_type=signup_type)

        is_create_ctx = bool(self.env.context.get('create_user'))
        for user in self:
            addr = (user.email or user.login or '').strip()
            if not addr or '@' not in addr:
                continue
            # Invite / New user (chưa đăng nhập lần nào) => luôn gửi link kích hoạt 3 bước (/cham-cong/kich-hoat)
            is_new_invite = (signup_type == 'signup') or is_create_ctx or (user.state == 'new')
            if is_new_invite:
                emp = self._find_or_create_employee_for_invite(user)
                email_svc.send_activation_email(emp, user)
            else:
                email_svc.send_password_reset_email(user)
        return True

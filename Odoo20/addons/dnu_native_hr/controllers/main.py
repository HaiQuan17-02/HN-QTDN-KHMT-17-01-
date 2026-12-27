"""Only supplies session metadata. Existing business operations remain in their original modules."""
from datetime import timedelta
from odoo import http, fields
from odoo.http import request
from odoo.exceptions import AccessError, UserError
from odoo.addons.fbi_payroll_approval.models.approval import actor
from odoo.addons.dnu_attendance_review.models.review import role_for
from odoo.addons.fbi_payroll_approval.controllers.personal import own_employee
from odoo.addons.cc_studio import face_ai

MOD = 'cham_cong_tinh_luong.'

def internal():
    u = request.env.user
    if not u.active or not u.has_group('base.group_user'):
        raise AccessError('Chỉ dành cho người dùng nội bộ.')
    return u

def reply(values):
    return request.make_json_response(values, headers=[('Cache-Control', 'no-store'),
        ('X-Content-Type-Options', 'nosniff')])

class DNUNativeContext(http.Controller):
    @http.route('/dnu/native/session', type='http', auth='user', methods=['GET'])
    def session(self, **kw):
        u = internal()
        env = request.env
        own = own_employee(env)
        is_admin = u.has_group('base.group_system')
        is_hr = u.has_group('nhan_su.group_nhan_su_nhan_su') or u.has_group('nhan_su.group_nhan_su_quan_tri')
        pay = actor(u)
        review = role_for(u)
        role = own.dnu_workflow_role if own else ''
        from odoo.addons.dnu_org_workflow.models.policy import deputy_for
        deputy=deputy_for(env)
        is_deputy=bool(own and deputy and own.id==deputy.id)
        role_labels = {'staff':'Nhân viên','accounting_staff':'Kế toán viên',
            'head':'Trưởng phòng','chief':'Kế toán trưởng','director':'Giám đốc'}
        face_allowed = False
        try:
            face_ai._check_access()
            face_allowed = True
        except (AccessError, UserError):
            pass
        return reply({
            'csrf': request.csrf_token(), 'name': u.name,
            'role': 'admin' if is_admin else role or pay,
            'role_label': 'Quản trị' if is_admin else ('Phó trưởng phòng Nhân sự' if is_deputy else role_labels.get(role, 'Nhân viên')),
            'today': str((fields.Datetime.now()+timedelta(hours=7)).date()),
            'admin': is_admin, 'hr': is_hr,
            'payroll': pay in ('accountant','director','admin'), 'payroll_role': pay,
            'review': review != 'none', 'review_role': review,
            'director': role == 'director' and pay == 'director',
            'personal': bool(own and role != 'director'),
            'face': face_allowed and role != 'director',
            'face_admin': face_allowed and face_ai._admin(u),
            'own_id': own.id if own else 0,
        })

    @http.route('/dnu/native/face-context', type='http', auth='user', methods=['GET'])
    def face_context(self, **kw):
        u = face_ai._check_access()
        env = request.env
        employee = face_ai._own_employee(u)
        admin = face_ai._admin(u)
        today = (fields.Datetime.now()+face_ai.TZ).date()
        people = []
        if admin:
            # Same non-sudo employee scope as cc_studio.face_ai.
            people = [{'id': e.id, 'name': e.ho_va_ten, 'department': e.phong_ban_id.ten_don_vi or '',
                       'code': e.ma_dinh_danh or '', 'active': bool(e.user_id.active)}
                      for e in env['nhan_vien'].search([('user_id','!=',False),
                                ('trang_thai_lam_viec','=','dang_lam_viec')], order='ho_va_ten')]
        return reply({'admin':admin,'self':bool(employee),
            'self_id': employee.id if employee else 0,
            'registered': bool(employee and len(face_ai._own_template(employee))==1),
            'shift': face_ai._preferred_shift(employee,today),
            'name': employee.ho_va_ten if employee else u.name,
            'employees':people})

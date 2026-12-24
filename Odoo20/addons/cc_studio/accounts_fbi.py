import json
import logging
from pathlib import Path
from odoo import http, SUPERUSER_ID
from odoo.http import request
from odoo.exceptions import AccessDenied, AccessError, UserError

_logger = logging.getLogger(__name__)

def is_admin():
    u=request.env.user
    return bool(u.active and u.has_group('base.group_user') and u.has_group('base.group_system'))

def require_admin():
    if not is_admin():
        raise AccessError('Chỉ Quản trị hệ thống được quản lý tài khoản nhân viên.')

def reply(value):
    return request.make_response(json.dumps(value, ensure_ascii=False), headers=[
        ('Content-Type','application/json; charset=utf-8'),('Cache-Control','no-store'),
        ('X-Content-Type-Options','nosniff')])

def safe_target(user):
    env=request.env
    if not user or user.id in (SUPERUSER_ID,env.uid):
        return False
    protected={record.id for key in ('base.user_admin','base.user_root','base.public_user')
               if (record:=env.ref(key,raise_if_not_found=False))}
    return bool(user.id not in protected and user.has_group('base.group_user')
                and not user.has_group('base.group_system'))

def employee_row(e):
    u=e.user_id.sudo()
    return dict(id=e.id,name=e.ho_va_ten or '',code=e.ma_dinh_danh or '',
        team=e.phong_ban_id.ten_don_vi or '',position=e.chuc_vu_id.ten_chuc_vu or '',
        employment=e.trang_thai_lam_viec,linked=bool(u),uid=u.id or 0,
        login=u.login or '' if u else '',active=bool(u and u.active),allowed=safe_target(u))

def check_identity(admin_password):
    current=request.env.user
    if not isinstance(admin_password,str) or not admin_password or len(admin_password)>1024:
        raise UserError('Nhập mật khẩu hiện tại của Quản trị.')
    # Use Odoo password verification and the same login cooldown, never a SQL password change.
    try:
        with request.env['res.users']._assert_can_auth(current.login):
            result=current._check_credentials(
                {'type':'password','login':current.login,'password':admin_password},
                {'interactive':True})
            if not result or result.get('uid')!=current.id:
                raise AccessDenied()
    except AccessDenied:
        raise UserError('Không xác minh được mật khẩu Quản trị. Kiểm tra lại hoặc chờ nếu nhập sai nhiều lần.') from None

class FbiAccounts(http.Controller):
    @http.route('/cham-cong/accounts/allowed',type='http',auth='user',methods=['GET'])
    def allowed(self, **kw):
        return reply({'allowed':is_admin()})

    @http.route('/cham-cong/accounts',type='http',auth='user',methods=['GET'])
    def page(self, **kw):
        require_admin()
        html=Path(__file__).with_name('accounts_fbi.html').read_text(encoding='utf-8')
        return request.make_response(html.replace('FBI_ACCOUNT_CSRF_TOKEN',request.csrf_token()),headers=[
            ('Content-Type','text/html; charset=utf-8'),('Cache-Control','no-store'),
            ('X-Frame-Options','SAMEORIGIN'),('X-Content-Type-Options','nosniff'),
            ('Referrer-Policy','same-origin')])

    @http.route('/cham-cong/accounts/api',type='http',auth='user',methods=['POST'],csrf=True)
    def api(self,**p):
        require_admin()
        try:
            with request.env.cr.savepoint():
                return reply(self._handle(p))
        except UserError as exc:
            return reply({'error':str(exc)})
        except (ValueError,TypeError,KeyError,OverflowError):
            return reply({'error':'Yêu cầu không hợp lệ. Làm mới trang và thử lại.'})
        except Exception:
            # Do not echo exception text or log a request body containing passwords.
            _logger.error('FBI account operation failed for administrator uid=%s',request.env.uid)
            return reply({'error':'Không thực hiện được thao tác. Dữ liệu chưa thay đổi; kiểm tra cấu hình Odoo.'})

    def _handle(self,p):
        require_admin()
        env=request.env
        E=env['nhan_vien'].sudo().with_context(active_test=False)
        action=p.get('op')
        if action=='load':
            return {'rows':[employee_row(e) for e in E.search([],order='ho_va_ten,id')]}
        if action not in ('password','lock','retire','unlock','return'):
            raise UserError('Thao tác không hợp lệ.')
        eid=int(p.get('employee',0)); uid=int(p.get('account',0))
        if eid<=0 or uid<=0:
            raise UserError('Nhân viên chưa được liên kết tài khoản.')
        # Authenticate admin again before making a security-sensitive change.
        check_identity(p.get('admin_password'))
        env.cr.execute('SELECT id FROM nhan_vien WHERE id=%s FOR UPDATE',[eid])
        if not env.cr.fetchone():
            raise UserError('Không tìm thấy nhân viên.')
        emp=E.browse(eid).exists()
        emp.invalidate_recordset(['user_id','trang_thai_lam_viec'])
        target=emp.user_id.sudo()
        if not target or target.id!=uid:
            raise UserError('Tài khoản liên kết đã thay đổi. Vui lòng làm mới.')
        env.cr.execute('SELECT id FROM res_users WHERE id=%s FOR UPDATE',[uid])
        if not env.cr.fetchone():
            raise UserError('Không tìm thấy tài khoản.')
        target.invalidate_recordset()
        if not safe_target(target):
            raise UserError('Không thể thay đổi tài khoản hệ thống, tài khoản của bạn hoặc tài khoản không phải nhân viên nội bộ.')
        if E.search_count([('user_id','=',uid)])!=1:
            raise UserError('Tài khoản đang liên kết không hợp lệ, kiểm tra hồ sơ.')
        if p.get('expected_active')!=('1' if target.active else '0') or p.get('expected_employment')!=emp.trang_thai_lam_viec:
            raise UserError('Trạng thái đã thay đổi. Vui lòng làm mới danh sách.')
        if action=='password':
            pw=p.get('password',''); confirm=p.get('confirm','')
            if not isinstance(pw,str) or not 12<=len(pw)<=128 or pw!=pw.strip():
                raise UserError('Mật khẩu mới cần từ 12 đến 128 ký tự, không có khoảng trắng ở hai đầu.')
            if pw!=confirm:
                raise UserError('Hai mật khẩu mới chưa khớp.')
            target._change_password(pw)
            message='Đã đổi mật khẩu đăng nhập. Không gửi email.'
        elif action=='lock':
            if not target.active: raise UserError('Tài khoản đã khóa.')
            target.write({'active':False})
            message='Đã khóa đăng nhập. Hồ sơ và lịch sử công/lương vẫn được giữ.'
        elif action=='retire':
            # Do not unlink the user or employee; they are referenced by payroll and approvals.
            emp.write({'trang_thai_lam_viec':'nghi_viec'})
            target.write({'active':False})
            message='Đã chuyển nhân viên sang Đã nghỉ việc và khóa tài khoản.'
        elif action=='unlock':
            if target.active: raise UserError('Tài khoản đang hoạt động.')
            if emp.trang_thai_lam_viec=='nghi_viec':
                raise UserError('Nhân viên đã nghỉ việc. Chọn Tiếp nhận lại nếu thực sự quay lại làm.')
            target.write({'active':True})
            message='Đã mở khóa tài khoản.'
        else:
            if emp.trang_thai_lam_viec!='nghi_viec':
                raise UserError('Nhân viên chưa ở trạng thái Đã nghỉ việc.')
            emp.write({'trang_thai_lam_viec':'dang_lam_viec'})
            target.write({'active':True})
            message='Đã chuyển sang Đang làm việc và mở lại tài khoản.'
        _logger.info('FBI account admin: action=%s actor=%s employee=%s account=%s',action,env.uid,eid,uid)
        return {'message':message,'row':employee_row(emp)}

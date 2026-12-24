import json, re
from datetime import date, timedelta, datetime
from pathlib import Path
from odoo import http
from odoo.http import request
from odoo.exceptions import AccessError, UserError
from odoo.addons.cc_studio.portal import Studio, reply

ROOT=Path(__file__).parent
FIELDS=('ma_dinh_danh','ho_ten_dem','ten','email','so_dien_thoai','ngay_vao_lam','ngay_sinh','gioi_tinh','que_quan','dia_chi','trang_thai_lam_viec','ghi_chu')
ACTIONS=['nhan_su.action_dashboard_nhan_su_server','nhan_su.action_don_vi','nhan_su.action_chuc_vu','nhan_su.action_lich_su_cong_tac','nhan_su.action_danh_sach_chung_chi_bang_cap','hr_ai_payroll_calendar.action_hr_ai_chatbot_wizard','hr_ai_payroll_calendar.action_hr_company_rule','nhan_su.action_nhan_vien','nhan_su.action_chung_chi_bang_cap','hr_ai_payroll_calendar.action_hr_chatbot_history']
def allowed():
    u=request.env.user
    return u.has_group('nhan_su.group_nhan_su_quan_tri') or u.has_group('nhan_su.group_nhan_su_nhan_su')
def ensure(ok,msg):
    if not ok: raise UserError(msg)

class People(Studio):
    @http.route()
    def home(self,**kw):
        response=super().home(**kw)
        html=response.get_data(as_text=True)
        if allowed():
            html=html.replace("nav('team','users')",'''('<a href="/nhan-su">'+ic('users')+'Nhân viên</a>')''').replace('href="${D.links.people}">Thêm nhân viên','href="/nhan-su?new=1">Thêm nhân viên')
        extra=(ROOT/'toggle.html').read_text(encoding='utf8')
        response.set_data(html.replace('</html>',extra+'</html>'))
        return response

    @http.route('/nhan-su',type='http',auth='user',methods=['GET'])
    def directory(self,**kw):
        if not allowed(): raise AccessError('Cần quyền quản lý nhân sự.')
        page=(ROOT/'directory.html').read_text(encoding='utf8').replace('TOKEN_HERE',request.csrf_token())
        return request.make_response(page,headers=[('Content-Type','text/html; charset=utf-8'),('Cache-Control','no-store'),('X-Frame-Options','SAMEORIGIN')])

    @http.route('/nhan-su/data',type='http',auth='user',methods=['POST'],csrf=True)
    def data(self,**p):
        if not allowed(): return reply({'error':'Cần quyền quản lý nhân sự.'})
        try:
            with request.env.cr.savepoint():
                return reply(self._run(p))
        except UserError as ex: return reply({'error':str(ex)})
        except (ValueError,KeyError,TypeError): return reply({'error':'Kiểm tra ngày tháng, phòng ban và chức vụ.'})

    def _run(self,p):
        env=request.env
        M=env['nhan_vien']
        today=(datetime.utcnow()+timedelta(hours=7)).date()
        if p.get('op')=='load':
            def options(model):
                return [[x.id,x.display_name] for x in env[model].search([],order='ten_'+model)]
            def item(x):
                row={f:str(x[f] or '') for f in FIELDS}
                return dict(row,id=x.id,team=x.phong_ban_id.id,job=x.chuc_vu_id.id,name=x.ho_va_ten,stamp=str(x.write_date),sample=(x.ghi_chu or '').startswith('NHIP-MAU-100'))
            return dict(admin=env.user.has_group("base.group_system"),user=env.user.name,today=str(today),teams=options('don_vi'),jobs=options('chuc_vu'),links=['/odoo/action-'+str(env.ref(x).id) for x in ACTIONS],rows=[item(x) for x in M.search([],order='id desc')])
        ensure(p.get('op')=='save','Thao tác không hợp lệ.')
        old=M.browse(int(p.get('id') or 0)).exists()
        if p.get('id'):
            ensure(old and str(old.write_date)==p.get('stamp'),'Hồ sơ đã thay đổi. Hãy tải lại trước khi lưu.')
        vals={f:p.get(f,'').strip() or False for f in FIELDS}
        code=vals['ma_dinh_danh']
        ensure(code and len(code)<=40 and vals['ho_ten_dem'] and vals['ten'],'Điền mã nhân viên, họ đệm và tên.')
        ensure(not M.search_count([('ma_dinh_danh','=',code),('id','!=',old.id or 0)]),'Mã nhân viên đã tồn tại.')
        ensure(not vals['email'] or re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+',vals['email']),'Email chưa hợp lệ.')
        ensure(not vals['so_dien_thoai'] or re.fullmatch(r'\+?\d{9,15}',vals['so_dien_thoai']),'Điện thoại cần 9–15 chữ số.')
        if vals['ngay_sinh']:
            dob=date.fromisoformat(vals['ngay_sinh'])
            ensure(today.year-dob.year-((today.month,today.day)<(dob.month,dob.day))>=18,'Nhân viên phải đủ 18 tuổi.')
        start=date.fromisoformat(vals['ngay_vao_lam'])
        ensure(not vals['ngay_sinh'] or start>dob,'Ngày vào làm phải sau ngày sinh.')
        unit=env['don_vi'].browse(int(p['team'])).exists()
        job=env['chuc_vu'].browse(int(p['job'])).exists()
        ensure(unit and job,'Chọn phòng ban và chức vụ.')
        changed=not old or old.phong_ban_id!=unit or old.chuc_vu_id!=job
        if old:
            old.write(vals)
            emp=old
        else:
            emp=M.create(vals)
            ensure(not emp.user_id,'Có tài khoản trùng tên được liên kết tự động. Dùng biểu mẫu Odoo nâng cao để kiểm tra.')
        if changed:
            effective=max(start,today) if old else start
            if old:
                history=env['lich_su_cong_tac'].search([('nhan_vien_id','=',emp.id)],order='ngay_bat_dau desc, id desc',limit=1)
                ensure(not history.ngay_bat_dau or history.ngay_bat_dau<=effective,'Đã có lịch sử công tác tương lai. Kiểm tra quá trình công tác.')
                if history and not history.ngay_ket_thuc and history.ngay_bat_dau and history.ngay_bat_dau<effective:
                    history.write({'ngay_ket_thuc':effective-timedelta(days=1)})
            env['lich_su_cong_tac'].create(dict(nhan_vien_id=emp.id,don_vi_id=unit.id,chuc_vu_id=job.id,ngay_bat_dau=effective))
        pw=p.get('pw')
        if pw:
            ensure(env.user.has_group('base.group_system'),'Cần quyền quản trị hệ thống.')
            ensure(not emp.user_id and vals['email'] and len(pw.strip())>=12,'Kiểm tra email, mật khẩu hoặc tài khoản đã liên kết.')
            login=vals['email'].lower()
            U=env['res.users'].with_context(active_test=False,no_reset_password=True)
            ensure(not U.search_count([('login','=ilike',login)]),'Email đăng nhập đã tồn tại.')
            groups=['base.group_user','nhan_su.group_nhan_su_nhan_vien','cham_cong_tinh_luong.group_cham_cong_self_service']
            user=U.create(dict(name=emp.ho_va_ten,login=login,email=login,password=pw,tz='Asia/Ho_Chi_Minh',group_ids=[(6,0,[env.ref(g).id for g in groups])]))
            emp.write({'user_id':user.id})
        return {'saved':emp.id}

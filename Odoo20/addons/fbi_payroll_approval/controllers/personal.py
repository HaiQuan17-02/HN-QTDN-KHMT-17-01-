"""Employee-only published payroll, with server-side ownership and review-round checks."""
from pathlib import Path
from html import escape
from odoo import http
from odoo.http import request
from odoo.exceptions import AccessError, ValidationError, UserError
from .workbench import reply, pf
import logging
_logger=logging.getLogger(__name__)

def own_employee(env):
    if not env.user.active or not env.user.has_group('base.group_user'):
        return env['nhan_vien'].browse()
    emps=env['nhan_vien'].sudo().search([('user_id','=',env.uid)],limit=2)
    return emps if len(emps)==1 else env['nhan_vien'].browse()

def own_domain(env):
    employee=own_employee(env)
    if not employee:raise AccessError('Tài khoản chưa liên kết đúng một hồ sơ nhân viên.')
    if employee.dnu_workflow_role=='director':return [('id','=',0)] # DNU_DIRECTOR_EXCLUDE_PERSONAL_V2
    return [('nhan_vien_id','=',employee.id),('nhan_vien_id.user_id','=',env.uid),
            ('nhan_vien_id.ma_dinh_danh','not like','FBI-DEMO-KT-%'),
            '|','&','&',('fbi_recipient_id','=',env.uid),('fbi_published_at','!=',False),('state','in',['xac_nhan','da_thanh_toan']),
            '&',('state','=','da_thanh_toan'),('fbi_published_at','=',False)]

class FBIEmployeeReceipt(http.Controller):
    @http.route('/fbi/luong-cua-toi/board',type='http',auth='user',methods=['GET'])
    def board(self,embedded='0',**kw):
        own_domain(request.env)
        html=Path(__file__).with_name('personal.html').read_text(encoding='utf-8')
        html=html.replace('FBI_PERSONAL_CSRF',escape(request.csrf_token(),quote=True)).replace('FBI_PERSONAL_EMBED','1' if embedded=='1' else '0')
        return request.make_response(html,headers=[('Content-Type','text/html; charset=utf-8'),('Cache-Control','no-store'),('X-Frame-Options','SAMEORIGIN'),('X-Content-Type-Options','nosniff')])
    @http.route('/fbi/luong-cua-toi/data',type='http',auth='user',methods=['GET'])
    def data(self,**kw):
        try:
            env=request.env
            rows=[]
            for r in env['bang_luong'].sudo().search(own_domain(env),order='nam desc,thang_so desc,id desc',limit=120):
                rows.append({'id':r.id,'month':f'{r.nam}-{int(r.thang):02d}','name':r.nhan_vien_id.ho_va_ten,
                    'code':r.nhan_vien_id.ma_dinh_danh,'amounts':pf(r),'standard':r.so_ngay_cong_chuan,
                    'coursework_cutoff':str(r._fbi_coursework_cutoff() or ''),'state':r.state,'stage':r.fbi_stage,'employee_status':r.fbi_employee_status or '',
                    'published_at':str(r.fbi_published_at or ''),'round':r.fbi_review_round or 0,
                    'signer':r.fbi_approved_by.name or '','signed_at':str(r.fbi_approved_at or ''),
                    'paid_at':str(r.fbi_paid_at or ''),'payment_ref':r.fbi_payment_ref or '',
                    'feedback':[{k:h.get(k) for k in ('kind','text','user','at','round')} for h in r._fbi_feedback_events() if h.get('recipient')==env.uid]})
            return reply({'rows':rows})
        except AccessError as e:return reply({'error':str(e)},403)
        except Exception:
            _logger.exception('FBI employee receipt data failed')
            return reply({'error':'Không tải được phiếu lương cá nhân.'},500)
    @http.route('/fbi/luong-cua-toi/respond',type='http',auth='user',methods=['POST'],csrf=True)
    def respond(self,payroll_id='',decision='',message='',review_round='',**kw):
        try:
            env=request.env
            with env.cr.savepoint():
                try:pid=int(payroll_id);round_no=int(review_round)
                except (ValueError,TypeError):raise ValidationError('Phiếu không hợp lệ.')
                r=env['bang_luong'].sudo().search(own_domain(env)+[('id','=',pid),('fbi_recipient_id','=',env.uid),('fbi_published_at','!=',False),('state','=','xac_nhan')],limit=1)
                if not r:raise AccessError('Phiếu chưa gửi hoặc không thuộc tài khoản này.')
                r._fbi_employee_response(decision,message,round_no)
            return reply({'ok':True,'message':'Đã gửi phản hồi. Kế toán sẽ thấy trong bảng lương doanh nghiệp.'})
        except AccessError as e:return reply({'error':str(e)},403)
        except (ValidationError,UserError) as e:return reply({'error':str(e)},400)
        except Exception:
            _logger.exception('FBI employee receipt response failed')
            return reply({'error':'Chưa ghi được phản hồi. Vui lòng kiểm tra lại.'},500)

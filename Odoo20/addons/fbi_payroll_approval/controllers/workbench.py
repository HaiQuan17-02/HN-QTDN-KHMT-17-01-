"""FBI employee-shell payroll workbench; all data and operations are server authorized."""
import calendar
import json
import math
import re
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from odoo import http
from odoo.http import request
from odoo.exceptions import AccessError, ValidationError, UserError
from ..models.approval import actor, coursework_cutoff
from html import escape
import logging
_logger=logging.getLogger(__name__)

MOD='cham_cong_tinh_luong.'
PREFIX='FBI-DEMO-KT-'
TZ=timezone(timedelta(hours=7))
LEAVE={'nghi','nghi_co_phep','nghi_khong_phep'}
SHIFT={'hanh_chinh':'Hành chính','sang':'Ca sáng','chieu':'Ca chiều','toi':'Ca tối'}
STATUS={'di_lam':'Đi làm','di_muon':'Đi muộn','ve_som':'Về sớm','thieu_cong':'Thiếu công','nua_ngay':'Nửa ngày','nghi':'Nghỉ','nghi_co_phep':'Nghỉ có phép','nghi_khong_phep':'Nghỉ không phép','tang_ca':'Tăng ca'}
PAY_ST={'nhap':'Nháp','da_tinh':'Đã tính','xac_nhan':'Đã xác nhận','da_thanh_toan':'Đã thanh toán','huy':'Hủy'}
PAY_FIELDS=['tong_ngay_cong','tong_gio_lam','tong_gio_tang_ca','luong_co_ban','luong_theo_cong','tong_phu_cap','tien_tang_ca','tong_khen_thuong','tong_ky_luat','tien_bao_hiem','thue_tncn','khau_tru_khac','tong_khau_tru','tong_luong','thuc_linh']
class Invalid(Exception):pass
def require(env):
    role=actor(env.user)
    if role not in ('accountant','director','admin'):
        raise AccessError('Bạn không có quyền xem bảng lương doanh nghiệp.')
    return role
def reply(data,status=200):
    return request.make_response(json.dumps(data,ensure_ascii=False,allow_nan=False),
      headers=[('Content-Type','application/json; charset=utf-8'),('Cache-Control','no-store'),('X-Content-Type-Options','nosniff')], status=status)
def today_vn():return datetime.now(TZ).date()
def end_month(start):
    return date(start.year,start.month,calendar.monthrange(start.year,start.month)[1])
def period(month,today):
    if not month:month=today.strftime('%Y-%m')
    if not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])',month):raise Invalid('Kỳ lương không hợp lệ.')
    y,m=map(int,month.split('-'))
    if y<2000 or y>today.year or (y,m)>(today.year,today.month):raise Invalid('Không đối soát kỳ tương lai.')
    return date(y,m,1),end_month(date(y,m,1))
def number(n):
    try:n=float(n or 0);return round(n,2) if math.isfinite(n) else 0.0
    except (ValueError,TypeError):return 0.0
def clock(d):
    if not d:return ''
    return (d.replace(tzinfo=timezone.utc) if d.tzinfo is None else d).astimezone(TZ).strftime('%H:%M')
def local_datetime(d):
    if not d:return None
    return (d.replace(tzinfo=timezone.utc) if d.tzinfo is None else d).astimezone(TZ)
def pf(record):
    return {k:number(record[k]) for k in PAY_FIELDS if k in record._fields}
def day_audit(day,plans,records,closed,today):
    flags=[]
    plan_shifts=[p.shift for p in plans]
    valid=[r for r in records if r.state!='huy']
    confirmed=[r for r in valid if r.state=='xac_nhan']
    leave=[r for r in valid if r.trang_thai in LEAVE]
    draft=[r for r in valid if r.state!='xac_nhan']
    incomplete=[r for r in valid if r.trang_thai not in LEAVE and (not r.gio_vao or not r.gio_ra or r.gio_ra<r.gio_vao)]
    future=bool(valid and day>today)
    if future:flags.append('Có bản ghi ngày tương lai')
    if len(plan_shifts)>1:flags.append('Có nhiều ca phân cùng ngày')
    if len(valid)>1:flags.append('Có nhiều bản ghi trong ngày')
    missing=bool(plan_shifts and not valid and day<=closed)
    if missing:flags.append('Đã phân ca nhưng chưa có công')
    if valid and not plan_shifts:flags.append('Có công nhưng chưa có lịch phân ca')
    if plan_shifts and any(r.ca_lam_viec not in plan_shifts for r in valid):
        flags.append('Ca chấm công không khớp lịch')
    if incomplete and day<=closed:flags.append('Thiếu giờ vào/ra')
    for code,label in (('di_muon','Đi muộn'),('ve_som','Về sớm'),('nua_ngay','Nửa ngày công'),('nghi_khong_phep','Nghỉ không phép')):
        if any(r.trang_thai==code for r in valid):flags.append(label)
    if draft and day<=closed:flags.append('Công chưa xác nhận')
    if any(r in confirmed for r in incomplete):flags.append('Công xác nhận nhưng thiếu giờ')
    if any(r.trang_thai=='thieu_cong' and r.state=='xac_nhan' for r in valid):flags.append('Thiếu công đã xác nhận')
    if any(r.gio_ra and local_datetime(r.gio_ra)>datetime.now(TZ) for r in valid):flags.append('Giờ ra trong tương lai')
    if not valid and not plan_shifts:state='Không có lịch/công'
    elif missing:state='Thiếu bản ghi'
    elif day>=today and (draft or not valid):state='Đang diễn ra' if day==today else 'Chưa đến ngày'
    elif incomplete:state='Thiếu giờ'
    elif draft:state='Chưa xác nhận'
    elif flags:state='Cần kiểm tra'
    elif leave:state='Nghỉ đã ghi nhận'
    else:state='Đã xác nhận'
    credit=number(sum(r.so_ngay_cong for r in confirmed))
    if day>closed and (not confirmed or day>today):
        color,label='off','Chưa kết thúc ngày' if day==today else 'Chưa đến ngày'
    elif missing:
        color,label='red','Chưa có công'
    elif not valid:
        color,label='off','Không có lịch'
    elif len(confirmed)==1 and confirmed[0].trang_thai=='nghi_khong_phep' and not draft:
        color,label='red','Nghỉ không phép'
    elif leave and len(confirmed)==1 and not flags and not draft:
        color,label='off','Nghỉ đã xác nhận'
    elif flags or draft or incomplete or credit<1:
        color,label='yellow','Thiếu công / đối soát'
    else:
        color,label='green','Đủ công'
    return {'color':color,'calendar_label':label,'date':day.isoformat(),'plans':[SHIFT.get(x,x) for x in plan_shifts],
       'state':state,'flags':flags,'missing':missing,'draft':len(draft),'incomplete':len(incomplete),
       'confirmed':len(confirmed),'credit':credit,
       'hours':number(sum(r.so_gio_lam for r in confirmed)),
       'records':[{'shift':SHIFT.get(r.ca_lam_viec,r.ca_lam_viec),'in':clock(r.gio_vao),'out':clock(r.gio_ra),
                   'status':STATUS.get(r.trang_thai,r.trang_thai),'confirmed':r.state=='xac_nhan','credit':number(r.so_ngay_cong),
                   'hours':number(r.so_gio_lam),'cancelled':r.state=='huy'} for r in records],
       'unsafe':future or any(r in confirmed for r in incomplete) or any(r.state=='xac_nhan' and r.trang_thai=='thieu_cong' for r in valid) or len(confirmed)>1 or any(r.gio_ra and local_datetime(r.gio_ra)>datetime.now(TZ) for r in valid)}

def accounting_data(env,month):
    role=require(env)
    today=today_vn();start,end=period(month,today)
    trial=coursework_cutoff(env,start)
    closed=trial or min(end,today-timedelta(days=1))
    calculation_end=trial or end
    E=env['nhan_vien'];C=env['cham_cong'];B=env['bang_luong'];K=env['cau_hinh_luong']
    people=E.search([],order='ho_va_ten,id',limit=3001)
    people=people.filtered(lambda e:not (e.user_id and e.user_id.sudo().has_group('fbi_payroll_approval.group_fbi_payroll_director')))
    if len(people)>3000:raise Invalid('Quá nhiều hồ sơ; hãy dùng báo cáo Odoo theo phòng ban.')
    people=people.filtered(lambda e:not str(e.ma_dinh_danh or '').startswith(PREFIX) and (not e.ngay_vao_lam or e.ngay_vao_lam<=min(end,today)))
    if len(people)>500:raise Invalid('Trang này hỗ trợ tối đa 500 nhân viên mỗi phạm vi. Dùng báo cáo Odoo để xem nhóm lớn hơn.')
    ids=people.ids
    ats=C.search([('nhan_vien_id','in',ids),('ngay_cham_cong','>=',start),('ngay_cham_cong','<=',end)],order='ngay_cham_cong,id',limit=30001)
    if len(ats)>30000:raise Invalid('Quá nhiều bản ghi công trong kỳ.')
    # cc.studio.schedule is a controller-only model; authorize first and restrict to ORM-visible employees.
    plans=env['cc.studio.schedule'].sudo().search([('employee','in',ids),('day','>=',start),('day','<=',end)],order='day,id',limit=30001)
    if len(plans)>30000:raise Invalid('Quá nhiều lịch phân ca trong kỳ.')
    pay=B.search([('nhan_vien_id','in',ids),('thang','=',str(start.month)),('nam','=',start.year)])
    cfg=K.search([('nhan_vien_id','in',ids),('trang_thai','in',['dang_ap_dung','ap_dung']),('ngay_bat_dau','<=',min(calculation_end,today)),'|',('ngay_ket_thuc','=',False),('ngay_ket_thuc','>=',start)],order='ngay_bat_dau desc,id desc')
    A=defaultdict(list);P=defaultdict(list);Y=defaultdict(list);G=defaultdict(list)
    for r in ats:A[(r.nhan_vien_id.id,r.ngay_cham_cong)].append(r)
    for r in plans:P[(r.employee.id,r.day)].append(r)
    for r in pay:Y[r.nhan_vien_id.id].append(r)
    for r in cfg:G[r.nhan_vien_id.id].append(r)
    active_ids=set(ats.mapped('nhan_vien_id').ids)|set(pay.mapped('nhan_vien_id').ids)|set(x.employee.id for x in plans)
    people=people.filtered(lambda e:e.trang_thai_lam_viec=='dang_lam_viec' or e.id in active_ids)
    confirmed=ats.filtered(lambda a:a.state=='xac_nhan' and (not trial or a.ngay_cham_cong<=trial))
    # Use existing Odoo payroll engine; do not write salary, attendance, or approval state.
    rewards=env['khen_thuong_ky_luat'].search([('nhan_vien_id','in',ids),('ngay_ap_dung','>=',start),('ngay_ap_dung','<=',calculation_end)])
    prefetched={'configs':cfg,'cham_cong':confirmed,'rewards_disciplines':rewards}
    import inspect
    rows=[]
    for e in people:
        emp=e.id
        days=[]
        for i in range((end-start).days+1):
            day=start+timedelta(days=i)
            if e.ngay_vao_lam and day<e.ngay_vao_lam:continue
            d=day_audit(day,P[(emp,day)],A[(emp,day)],closed,today)
            if trial and day>trial:
                d.update(color='off',calendar_label='Ngoài kỳ đồ án',state='Ngoài kỳ đồ án',flags=[],missing=False,draft=0,incomplete=0,confirmed=0,credit=0,hours=0,unsafe=False)
            days.append(d)
        actual=number(sum(d['credit'] for d in days));hours=number(sum(d['hours'] for d in days))
        units=sum(d['confirmed'] for d in days)
        planned=sum(len(d['plans']) for d in days if d['date']<=closed.isoformat())
        issues=sum(bool(d['flags']) for d in days)
        missing=sum(d['missing'] for d in days)
        draft=sum(d['draft'] for d in days)
        incomplete=sum(d['incomplete'] for d in days)
        unsafe=any(d['unsafe'] for d in days)
        old=(Y[emp][0] if len(Y[emp])==1 else None)
        stored=None
        discrepancy=False
        warning=[]
        if len(Y[emp])>1:warning.append('Có nhiều phiếu lương cùng kỳ.')
        if old:
            stored=pf(old);stored['state']=old.state;stored['state_label']=PAY_ST.get(old.state,old.state)
            stored['id']=old.id
            stored['stage']=old.fbi_stage
            stored['submitted']=old.fbi_submitted_by.name or ''
            stored['approved']=old.fbi_approved_by.name or ''
            stored['paid']=old.fbi_paid_by.name or ''
            stored['payment_ref']=old.fbi_payment_ref or ''
            stored['submitted_at']=str(old.fbi_submitted_at or '')
            stored['approved_at']=str(old.fbi_approved_at or '')
            stored['paid_at']=str(old.fbi_paid_at or '')
            stored['published']=old.fbi_published_by.name or ''
            stored['published_at']=str(old.fbi_published_at or '')
            stored['employee_status']=old.fbi_employee_status or ''
            stored['employee_at']=str(old.fbi_employee_at or '')
            stored['round']=old.fbi_review_round or 0
            stored['feedback']=[{k:h.get(k) for k in ('kind','text','user','at','round')} for h in old._fbi_feedback_events()]
            discrepancy=(abs(number(stored.get('tong_ngay_cong'))-actual)>0.01 or abs(number(stored.get('tong_gio_lam'))-hours)>0.01)
            if discrepancy:warning.append('Phiếu đã lưu lệch công hoặc giờ xác nhận.')
        if unsafe:warning.append('Có công xác nhận bất hợp lệ/trùng; không tính tạm.')
        if not units:warning.append('Chưa có bản ghi công đã xác nhận.')
        # Effective configuration as of the selected month's final elapsed date.
        asof=min(calculation_end,today)
        active=[c for c in G[emp] if c.ngay_bat_dau<=asof and (not c.ngay_ket_thuc or asof<=c.ngay_ket_thuc)]
        standard=number(active[0].so_ngay_cong_chuan) if len(active)==1 else None
        configured_base=number(active[0].luong_co_ban) if len(active)==1 else None
        configured_allowance=number(active[0].tong_phu_cap) if len(active)==1 else None
        preview=None
        if not active:warning.append('Chưa có cấu hình lương hiệu lực.')
        elif len(active)>1:warning.append('Có nhiều cấu hình lương hiệu lực.')
        elif not unsafe and units:
            try:
                # A transient NEW record, no create/write/payment or notification.
                with env.cr.savepoint():
                    draft_rec=B.new({'nhan_vien_id':emp,'thang':str(start.month),'nam':start.year,'ngay_tao':asof})
                    method=draft_rec._get_payroll_values
                    kw={}
                    params=inspect.signature(method).parameters
                    if 'require_config' in params:kw['require_config']=True
                    if 'prefetched_data' in params:kw['prefetched_data']=prefetched
                    val=method(**kw)
                    if not isinstance(val,dict) or 'thuc_linh' not in val or 'tong_ngay_cong' not in val:
                        raise ValueError()
                    preview={k:number(val[k]) for k in PAY_FIELDS if k in val}
                    if val.get('canh_bao'):warning.append(str(val['canh_bao'])[:300])
                    if abs(preview['tong_ngay_cong']-actual)>0.01:
                        warning.append('Công do bộ tính lương trả về khác tổng công xác nhận.')
                        discrepancy=True
            except Exception:
                # Do not leak debug tracebacks or pretend calculation succeeded.
                preview=None;warning.append('Không tính được tạm lương bằng bộ tính hiện tại. Kiểm tra cấu hình/quyền Odoo.')
        # Compare stored money with a recalculation only as a review signal: locked periods may intentionally differ.
        money_delta=(number(preview.get('thuc_linh',0)-stored.get('thuc_linh',0)) if preview is not None and stored is not None else None)
        if money_delta is not None and abs(money_delta)>1:
            discrepancy=True;warning.append('Thực lĩnh lưu khác kết quả tính tạm hiện tại; cần rà soát.')
        review=bool(issues or discrepancy or warning)
        # today's open check-ins are shown but not an overdue discrepancy.
        rows.append({'id':emp,'name':e.ho_va_ten,'code':e.ma_dinh_danh,'department':e.phong_ban_id.ten_don_vi or 'Chưa phân phòng',
                     'position':e.chuc_vu_id.ten_chuc_vu or '—','planned':planned,'confirmed':units,'actual':actual,'hours':hours,
                     'standard':standard,'configured_base':configured_base,'configured_allowance':configured_allowance,'missing':missing,'draft':draft,'incomplete':incomplete,'issues':issues,'review':review,
                     'warnings':warning,'preview':preview,'stored':stored,'delta':money_delta,'days':days})
    return {'month':start.strftime('%Y-%m'),'today':today.isoformat(),'closed':closed.isoformat(),
            'role':role,'rows':rows,'user':env.user.name,'period_closed':bool(trial) or today>end,'coursework_cutoff':str(trial or '')}


def valid_employee(env,employee_id):
    try:i=int(employee_id)
    except (ValueError,TypeError):raise Invalid('Nhân viên không hợp lệ.')
    e=env['nhan_vien'].search([('id','=',i)],limit=1)
    if not e or str(e.ma_dinh_danh or '').startswith(PREFIX) or (e.user_id and e.user_id.sudo().has_group('fbi_payroll_approval.group_fbi_payroll_director')):
        raise Invalid('Không tìm thấy hồ sơ nghiệp vụ.')
    return e

def mutate(env,op,month,employee_id='',payroll_id='',payment_ref='',message=''):
    role=require(env)
    start,end=period(month,today_vn())
    B=env['bang_luong']
    # Bulk/individual calculation calls the previously installed guarded model.
    # Never return native action metadata to the browser or read ir.actions as the user.
    if op in ('calculate_all','calculate_one'):
        if role!='accountant':raise AccessError('Chỉ Kế toán được tính lương.')
        ids=None if op=='calculate_all' else [valid_employee(env,employee_id).id]
        result=B.action_sinh_bang_luong_thang(str(start.month),start.year,ids)
        if isinstance(result,dict):
            return str(result.get('params',{}).get('message') or 'Đã xử lý tính nháp.')[:2500]
        return 'Đã xử lý tính nháp; xem kết quả trong danh sách.'
    if op in ('submit_all','publish_all'):
        if role!='accountant':raise AccessError('Chỉ Kế toán có quyền.')
        if today_vn()<=end and not coursework_cutoff(env,start):raise Invalid('Kỳ chưa kết thúc.')
        domain=[('thang','=',str(start.month)),('nam','=',start.year),('nhan_vien_id.ma_dinh_danh','not like',PREFIX+'%')]
        domain += [('state','=','nhap')] if op=='submit_all' else [('state','=','xac_nhan'),('fbi_published_at','=',False)]
        rows=B.search(domain,limit=501)
        if len(rows)>500:raise Invalid('Tối đa 500 phiếu mỗi lần.')
        ok=0;failed=[]
        for r in rows:
            try:
                with env.cr.savepoint():
                    (r.action_fbi_submit if op=='submit_all' else r.action_fbi_publish)()
                ok+=1
            except (AccessError,ValidationError,UserError) as exc:
                failed.append(r.nhan_vien_id.ho_va_ten+': '+str(exc)[:220])
        return 'Hoàn tất '+str(ok)+' phiếu; chưa xử lý '+str(len(failed))+' phiếu. '+ '\n'+'\n'.join(failed[:8])+('\n… Xem từng phiếu.' if len(failed)>8 else '')
    actions={'publish':('accountant','action_fbi_publish','Đã gửi phiếu đã ký đến nhân viên.'),
             'reply':('accountant','action_fbi_reply','Đã gửi phản hồi cho nhân viên.'),
             'submit':('accountant','action_fbi_submit','Đã trình Giám đốc.'),
             'approve':('director','action_xac_nhan','Giám đốc đã xác nhận.'),
             'return':('director','action_fbi_return','Đã trả lại Kế toán.'),
             'reopen':('accountant','action_draft','Đã đưa về nháp.'),
             'paid':('accountant','action_da_thanh_toan','Đã ghi nhận thanh toán thực tế.')}
    if op not in actions:raise Invalid('Thao tác không hợp lệ.')
    necessary,method,result_message=actions[op]
    if role!=necessary:raise AccessError('Không có quyền thực hiện thao tác này.')
    try:pid=int(payroll_id)
    except (ValueError,TypeError):raise Invalid('Phiếu lương không hợp lệ.')
    emp=valid_employee(env,employee_id)
    r=B.search([('id','=',pid),('nhan_vien_id','=',emp.id),('thang','=',str(start.month)),('nam','=',start.year)],limit=1)
    if not r:raise Invalid('Phiếu lương không thuộc nhân viên hoặc kỳ đã chọn.')
    if op=='paid':
        ref=(payment_ref or '').strip()
        if not ref or len(ref)>200:raise Invalid('Nhập mã chứng từ thanh toán thực tế (1–200 ký tự).')
        r.write({'fbi_payment_ref':ref})
    if op=='paid' and coursework_cutoff(env,start):result_message='Đã ghi nhận chuyển khoản mô phỏng, không chuyển tiền.'
    if op=='reply':getattr(r,method)(message)
    else:getattr(r,method)()
    return result_message

class FBIEmployeePayroll(http.Controller):
    @http.route('/fbi/quy-trinh-luong/board',type='http',auth='user',methods=['GET'])
    def board(self,embedded='0',**kw):
        require(request.env)
        html=Path(__file__).with_name('board.html').read_text(encoding='utf-8')
        html=html.replace('FBI_BOARD_CSRF',escape(request.csrf_token(),quote=True))
        html=html.replace('FBI_BOARD_EMBED','1' if embedded=='1' else '0')
        return request.make_response(html,headers=[('Content-Type','text/html; charset=utf-8'),('Cache-Control','no-store'),('X-Frame-Options','SAMEORIGIN'),('X-Content-Type-Options','nosniff')])

    @http.route('/fbi/quy-trinh-luong/data',type='http',auth='user',methods=['GET'])
    def data(self,month='',**kw):
        try:
            return reply(accounting_data(request.env,month))
        except AccessError:
            return reply({'error':'Bạn không có quyền xem dữ liệu lương doanh nghiệp.'},403)
        except (Invalid,ValidationError,UserError) as exc:
            return reply({'error':str(exc)},400)
        except Exception:
            _logger.exception('FBI payroll board read failed')
            return reply({'error':'Không tải được bảng lương. Kiểm tra phiên bản module và nhật ký Odoo.'},500)

    @http.route('/fbi/quy-trinh-luong/do',type='http',auth='user',methods=['POST'],csrf=True)
    def do(self,op='',month='',employee_id='',payroll_id='',payment_ref='',message='',**kw):
        try:
            with request.env.cr.savepoint():
                msg=mutate(request.env,op,month,employee_id,payroll_id,payment_ref,message)
            return reply({'ok':True,'message':msg})
        except AccessError as exc:
            return reply({'error':str(exc)},403)
        except (Invalid,ValidationError,UserError) as exc:
            return reply({'error':str(exc)},400)
        except Exception:
            _logger.exception('FBI payroll board operation failed')
            return reply({'error':'Thao tác chưa hoàn tất. Xem lỗi Odoo; chưa đánh dấu thành công.'},500)

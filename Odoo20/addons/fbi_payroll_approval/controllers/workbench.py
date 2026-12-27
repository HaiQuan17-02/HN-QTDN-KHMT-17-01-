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
    people=people.filtered(lambda e:e.sudo().dnu_workflow_role!='director')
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
                d.update(color='off',calendar_label='Ngoài kỳ đối soát',state='Ngoài kỳ đối soát',flags=[],missing=False,draft=0,incomplete=0,confirmed=0,credit=0,hours=0,unsafe=False)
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
            stored['dnu_issue']=dnu_issue_info(stored.get('stage'),stored.get('employee_status'),stored.get('feedback'))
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
    if e.sudo().dnu_workflow_role=='director':raise Invalid('Giám đốc không thuộc quy trình lương nhân viên.')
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
        domain.append(('nhan_vien_id.dnu_workflow_role','!=','director'))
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
    if op=='paid' and coursework_cutoff(env,start):result_message='Đã ghi nhận phát lương kiểm thử; không chuyển tiền.'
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
# DNU_PAYROLL_DISPUTE_WORKBENCH_V1
def dnu_issue_info(stage, status, feedback):
    """Return only active disputes or a live revision until the employee accepts."""
    if stage in ('paid','cancelled','acknowledged','none','legacy') or status=='accepted':
        return None
    rows=[x for x in (feedback or []) if isinstance(x,dict)]
    complaint=next((x for x in reversed(rows) if x.get('kind')=='dispute'),None)
    reopened=next((x for x in reversed(rows) if x.get('kind')=='dispute_reopened'),None)
    if stage=='disputed' and status=='disputed':
        newest=next((x for x in reversed(rows) if x.get('kind') in ('dispute','reply')),None)
        answered=bool(newest and newest.get('kind')=='reply')
        phase='Đã giải trình · chờ nhân viên' if answered else 'Thắc mắc mới · cần rà soát'
        priority=1 if answered else 0
    elif reopened and stage in ('draft','waiting','approved','published'):
        # A prior accepted round does not close a newer reopened case.
        last_action=next((x for x in reversed(rows) if x.get('kind') in ('accept','dispute_reopened')),None)
        if not last_action or last_action.get('kind')!='dispute_reopened':return None
        phase={'draft':'Đang rà soát lại','waiting':'Đã trình · chờ Giám đốc ký lại',
               'approved':'Đã ký lại · cần gửi nhân viên','published':'Đã gửi lại · chờ đối chiếu'}[stage]
        priority={'draft':2,'approved':3,'waiting':4,'published':5}[stage]
    else:return None
    x=complaint or reopened or {}
    return {'phase':phase,'priority':priority,'at':str(x.get('at') or ''),
            'text':str(x.get('text') or 'Có thắc mắc chưa có nội dung lưu.')[:2000],
            'by':str(x.get('user') or '')[:160]}

def dnu_dispute_domain():
    return [('nhan_vien_id.dnu_workflow_role','!=','director'),('nhan_vien_id.ma_dinh_danh','not like',PREFIX+'%'),
            ('state','not in',['huy','da_thanh_toan']),
            '|',('fbi_employee_status','=','disputed'),('fbi_feedback_log','ilike','"dispute_reopened"')]

class DNUPayrollDisputes(http.Controller):
    @http.route('/dnu/payroll/disputes',type='http',auth='user',methods=['GET'])
    def issues(self,**kw):
        try:
            env=request.env
            if actor(env.user)!='accountant':return reply({'allowed':False,'count':0,'rows':[]})
            if env['res.company'].sudo().search_count([])!=1:
                raise AccessError('Cần cấu hình phạm vi công ty cho thông báo lương.')
            rows=[]
            items=env['bang_luong'].search(dnu_dispute_domain(),order='fbi_employee_at desc,id desc',limit=2001)
            if len(items)>2000:raise Invalid('Quá nhiều phiếu; vui lòng kiểm tra theo kỳ.')
            for r in items:
                issue=dnu_issue_info(r.fbi_stage,r.fbi_employee_status,r._fbi_feedback_events())
                if not issue:continue
                rows.append(dict(issue,id=r.id,employee_id=r.nhan_vien_id.id,
                                 name=r.nhan_vien_id.ho_va_ten,department=r.nhan_vien_id.phong_ban_id.ten_don_vi or '',
                                 month=f'{r.nam}-{int(r.thang):02d}'))
            # Stable secondary sort: newest first within the same priority.
            rows.sort(key=lambda v:v['at'],reverse=True)
            rows.sort(key=lambda v:v['priority'])
            return reply({'allowed':True,'count':len(rows),'new':sum(r['priority']==0 for r in rows),'rows':rows[:100]})
        except (AccessError,ValidationError,UserError,Invalid) as exc:
            return reply({'error':str(exc)},403)
        except Exception:
            _logger.exception('DNU dispute notifications failed')
            return reply({'error':'Không tải được thông báo lương.'},500)

    @http.route('/dnu/payroll/disputes/reopen',type='http',auth='user',methods=['POST'],csrf=True)
    def reopen(self,month='',employee_id='',payroll_id='',reason='',review_round='',employee_at='',**kw):
        try:
            env=request.env
            if actor(env.user)!='accountant':raise AccessError('Chỉ Kế toán được rà soát và mở lại phiếu.')
            if env['res.company'].sudo().search_count([])!=1:
                raise AccessError('Cần cấu hình phạm vi công ty.')
            start,end=period(month,today_vn())
            emp=valid_employee(env,employee_id)
            try:pid=int(payroll_id);round_no=int(review_round)
            except (ValueError,TypeError):raise Invalid('Phiếu hoặc phiên bản không hợp lệ.')
            with env.cr.savepoint():
                r=env['bang_luong'].search([('id','=',pid),('nhan_vien_id','=',emp.id),('thang','=',str(start.month)),('nam','=',start.year)],limit=1)
                if not r:raise AccessError('Phiếu không thuộc nhân viên/kỳ đang chọn.')
                r.action_dnu_reopen_dispute(reason,round_no,employee_at)
            return reply({'ok':True,'message':'Đã mở lại phiếu. Kiểm tra công, tính lại lương và trình Giám đốc ký lại.'})
        except AccessError as exc:
            return reply({'error':str(exc)},403)
        except (Invalid,ValidationError,UserError) as exc:
            return reply({'error':str(exc)},400)
        except Exception:
            _logger.exception('DNU dispute reopen failed')
            return reply({'error':'Chưa mở lại phiếu, xem nhật ký Odoo.'},500)


# DNU_DIRECTOR_OVERVIEW_BACKEND_V2
def dnu_director_access(env):
    from odoo.addons.dnu_org_workflow.models.policy import employee
    if not env.user.active or actor(env.user)!='director':
        raise AccessError('Chỉ tài khoản Giám đốc được xem trang điều hành.')
    if env['res.company'].sudo().search_count([])!=1:
        raise AccessError('Cần cấu hình phạm vi công ty trước khi xem tổng hợp.')
    me=employee(env)
    if not me or me.dnu_workflow_role!='director' or me.trang_thai_lam_viec!='dang_lam_viec':
        raise AccessError('Tài khoản chưa được phân công vai trò Giám đốc đang hoạt động.')
    return me

def dnu_director_data(env,month=''):
    from odoo.addons.dnu_attendance_review.models.review import period_info
    from odoo.addons.dnu_org_workflow.models.policy import can_review
    me=dnu_director_access(env)
    info=period_info(env,month)
    start,end,today=info['start'],info['end'],info['today']
    through=min(end,today)
    E=env['nhan_vien'].sudo()
    people=E.search([('ma_dinh_danh','not like',PREFIX+'%')],order='ho_va_ten,id',limit=2001)
    if len(people)>2000:raise Invalid('Phạm vi vượt 2.000 hồ sơ; cần báo cáo chuyên biệt.')
    ids=people.ids
    roster={e.id:{'id':e.id,'name':e.ho_va_ten or e.ma_dinh_danh,'code':e.ma_dinh_danh or '', 'dept':e.phong_ban_id.ten_don_vi or 'Chưa phân phòng','dept_id':e.phong_ban_id.id or 0,'position':e.chuc_vu_id.ten_chuc_vu or '—','role':e.dnu_workflow_role or '', 'status':e.trang_thai_lam_viec,'manager':e.quan_ly_truc_tiep_id.ho_va_ten or '', 'hours':0.0,'credit':0.0,'draft':0,'missing':0,'late':0,'early':0,'incomplete':0,'leave':0,'planned':0,'requests_waiting':0} for e in people}
    by_id={e.id:e for e in people}
    active={e.id for e in people if e.trang_thai_lam_viec=='dang_lam_viec'}
    depts={}
    def dept(e):
        key=e.phong_ban_id.id or 0
        if key not in depts:
            depts[key]={'id':key,'name':e.phong_ban_id.ten_don_vi or 'Chưa phân phòng','active':0,'confirmed_hours':0.0,'credit':0.0,'draft':0,'missing':0,'late':0}
        return depts[key]
    for e in people:
        if e.id in active:dept(e)['active']+=1
    C=env['cham_cong'].sudo()
    S=env['cc.studio.schedule'].sudo()
    att=C.search([('nhan_vien_id','in',ids),('state','!=','huy'),('ngay_cham_cong','>=',start),('ngay_cham_cong','<=',through)],limit=100001)
    plans=S.search([('employee','in',ids),('day','>=',start),('day','<=',through)],limit=100001)
    if len(att)>100000 or len(plans)>100000:raise Invalid('Quá nhiều bản ghi trong kỳ.')
    byday={}
    d=start
    while d<=through:
        byday[d]={'date':d.isoformat(),'hours':0.0,'credit':0.0,'confirmed':0,'draft':0}
        d+=timedelta(days=1)
    valid_slots=set();today_in=set();today_open=set();today_late=set();today_planned=set()
    month_hours=month_credit=0.0;draft=late=confirmed=missing=0
    simulated=0
    def amount(value):
        v=float(value or 0)
        if not math.isfinite(v):raise Invalid('Phát hiện số liệu không hợp lệ.')
        return v
    for r in att:
        e=by_id[r.nhan_vien_id.id];b=dept(e);d=r.ngay_cham_cong;person=roster[e.id]
        if r.trang_thai=='di_muon':person['late']+=1
        if r.trang_thai=='ve_som':person['early']+=1
        if r.trang_thai in LEAVE:person['leave']+=1
        if d<today and r.trang_thai not in LEAVE and (not r.gio_vao or not r.gio_ra):person['incomplete']+=1
        valid_slots.add((e.id,d,r.ca_lam_viec))
        if '[DO AN - DU LIEU MO PHONG 12/2026]' in (r.ghi_chu or ''):simulated+=1
        if d==today:
            if r.gio_vao:
                today_in.add(e.id)
                if not r.gio_ra:today_open.add(e.id)
            if r.trang_thai=='di_muon':today_late.add(e.id)
        if r.trang_thai=='di_muon':late+=1;b['late']+=1
        if r.state=='xac_nhan':
            h,credit=amount(r.so_gio_lam),amount(r.so_ngay_cong)
            month_hours+=h;month_credit+=credit;confirmed+=1
            person['hours']+=h;person['credit']+=credit
            b['confirmed_hours']+=h;b['credit']+=credit
            byday[d]['hours']+=h;byday[d]['credit']+=credit;byday[d]['confirmed']+=1
        else:
            draft+=1;person['draft']+=1;b['draft']+=1;byday[d]['draft']+=1
    seen=set()
    for p in plans:
        e=by_id[p.employee.id]
        key=(e.id,p.day,p.shift)
        if key in seen:continue
        seen.add(key)
        roster[e.id]['planned']+=1
        if p.day==today:today_planned.add(e.id)
        if p.day<today and key not in valid_slots:
            missing+=1;dept(e)['missing']+=1;roster[e.id]['missing']+=1
    # Always use the real current day for the day widget, even when viewing a past month.
    if not start<=today<=through:
        day_att=C.search([('nhan_vien_id','in',ids),('state','!=','huy'),('ngay_cham_cong','=',today)],limit=10001)
        day_plans=S.search([('employee','in',ids),('day','=',today)],limit=10001)
        if len(day_att)>10000 or len(day_plans)>10000:raise Invalid('Quá nhiều bản ghi hôm nay.')
        for r in day_att:
            if r.gio_vao:
                today_in.add(r.nhan_vien_id.id)
                if not r.gio_ra:today_open.add(r.nhan_vien_id.id)
            if r.trang_thai=='di_muon':today_late.add(r.nhan_vien_id.id)
        today_planned={r.employee.id for r in day_plans}
    # Payroll uses existing ORM access rules; no sudo of salary data.
    salary_ids=[e.id for e in people if e.dnu_workflow_role!='director']
    pay=env['bang_luong'].search([('nhan_vien_id','in',salary_ids),('thang','=',str(start.month)),('nam','=',start.year)],limit=10001)
    if len(pay)>10000:raise Invalid('Quá nhiều phiếu lương.')
    grouped=defaultdict(list)
    for r in pay:
        if r.nhan_vien_id.id in salary_ids:grouped[r.nhan_vien_id.id].append(r)
    duplicates=sum(len(v)>1 for v in grouped.values())
    stages={'draft':0,'waiting':0,'approved':0,'published':0,'disputed':0,'acknowledged':0,'paid':0,'legacy':0}
    signed=paid=wait_money=0.0;pending=[]
    for eid,slips in grouped.items():
        if len(slips)!=1:continue # Do not double count or deep-link an ambiguous payroll.
        r=slips[0];stage=r.fbi_stage
        if stage=='cancelled':continue
        stages[stage if stage in stages else 'legacy']+=1
        if stage in ('approved','published','disputed','acknowledged'):
            signed+=amount(r.thuc_linh)
        if stage=='paid':paid+=amount(r.thuc_linh)
        if stage=='waiting':
            wait_money+=amount(r.thuc_linh)
            pending.append({'id':r.id,'name':by_id[eid].ho_va_ten,'dept':dept(by_id[eid])['name'],
                            'net':amount(r.thuc_linh),'at':str(r.fbi_submitted_at or '')})
    pending.sort(key=lambda x:(x['at'] or '9999',x['id']))
    # Director is permitted to view submitted/returned/approved attendance snapshots only.
    reports=env['dnu.attendance.review'].sudo().search([('period','=',start),('state','in',['director','approved','chief_return'])],order='department,id',limit=2001)
    if len(reports)>2000:raise Invalid('Quá nhiều báo cáo phòng ban.')
    report_items=[{'id':r.dept_key,'name':r.department,'revision':r.revision or 0,'state':r.state} for r in reports]
    report_wait=[r for r in report_items if r['state']=='director']
    # Supervision is broader than approval: counts of every department's requests are read-only.
    employee_tickets=env['cc.studio.proposal'].sudo().search([('employee','in',ids),('day','>=',start),('day','<=',end),('state','=','Chờ duyệt')],limit=10001)
    if len(employee_tickets)>10000:raise Invalid('Quá nhiều đơn đang chờ trong kỳ.')
    for t in employee_tickets:
        if t.employee.id in roster:roster[t.employee.id]['requests_waiting']+=1
    # Never include requests of ordinary staff reporting to another manager.
    targets=[e.id for e in people if e.quan_ly_truc_tiep_id.id==me.id and e.dnu_workflow_role in ('head','chief')]
    tickets=env['cc.studio.proposal'].sudo().search([('employee','in',targets),('state','=','Chờ duyệt'),('author','!=',env.uid)],order='day,id',limit=2001)
    if len(tickets)>2000:raise Invalid('Quá nhiều đơn chờ xử lý.')
    direct=[{'name':t.employee.ho_va_ten,'kind':t.kind,'date':str(t.day)} for t in tickets if can_review(me,t)]
    for eid,row in roster.items():
        row['today']='working' if eid in today_open else 'entered' if eid in today_in else 'planned' if eid in today_planned else 'none'
        row['today_late']=eid in today_late
        row['hours']=round(row['hours'],2);row['credit']=round(row['credit'],2)
    return {'roster':list(roster.values()),'name':me.ho_va_ten,'today':today.isoformat(),'month':info['month'],'through':through.isoformat(),
            'simulation':bool(info['simulation'] or simulated),'simulated_records':simulated,
            'people':len(active),'departments':sum(b['active']>0 and b['id']!=0 for b in depts.values()),
            'day':{'in':len(today_in),'open':len(today_open),'late':len(today_late),'planned':len(today_planned),'unrecorded':len(today_planned-today_in),'unrecorded_label':'Đã phân ca, chưa ghi giờ vào'},
            'attendance':{'hours':round(month_hours,2),'credit':round(month_credit,2),'confirmed':confirmed,'draft':draft,'late':late,'missing':missing},
            'trend':list(byday.values()),'teams':sorted(depts.values(),key=lambda x:(-x['active'],x['name'])),
            'payroll':{'stages':stages,'signed_unpaid':round(signed,2),'paid':round(paid,2),'waiting_total':round(wait_money,2),'duplicates':duplicates,'pending':pending[:12]},
            'reports':{'pending':report_wait[:12],'waiting':len(report_wait),'approved':sum(r['state']=='approved' for r in report_items),'returned':sum(r['state']=='chief_return' for r in report_items)},
            'requests':{'count':len(direct),'pending':direct[:8]}}

class DNUPayrollDirectorOverview(http.Controller):
    @http.route('/dnu/director/overview/data',type='http',auth='user',methods=['GET'])
    def overview(self,month='',**kw):
        try:
            return reply(dnu_director_data(request.env,month))
        except AccessError as exc:
            return reply({'error':str(exc)},403)
        except (Invalid,ValidationError,UserError,ValueError,TypeError) as exc:
            return reply({'error':str(exc)},400)
        except Exception:
            _logger.exception('DNU executive dashboard failed')
            return reply({'error':'Chưa tải được trang điều hành. Kiểm tra nhật ký Odoo.'},500)

def dnu_director_employee_detail(env,month='',employee_id=''):
    from odoo.addons.dnu_attendance_review.models.review import period_info
    from odoo.addons.dnu_org_workflow.models.policy import can_review
    me=dnu_director_access(env)
    try:eid=int(employee_id)
    except (ValueError,TypeError):raise Invalid('Nhân viên không hợp lệ.')
    info=period_info(env,month);start,end,today=info['start'],info['end'],info['today']
    e=env['nhan_vien'].sudo().search([('id','=',eid),('ma_dinh_danh','not like',PREFIX+'%')],limit=1)
    if not e:raise AccessError('Không tìm thấy hồ sơ được phép xem.')
    recs=env['cham_cong'].sudo().search([('nhan_vien_id','=',eid),('ngay_cham_cong','>=',start),('ngay_cham_cong','<=',end)],order='ngay_cham_cong,id',limit=2001)
    plans=env['cc.studio.schedule'].sudo().search([('employee','=',eid),('day','>=',start),('day','<=',end)],order='day,id',limit=2001)
    tickets=env['cc.studio.proposal'].sudo().search([('employee','=',eid),('day','>=',start),('day','<=',end)],order='day desc,id desc',limit=1001)
    if len(recs)>2000 or len(plans)>2000 or len(tickets)>1000:raise Invalid('Quá nhiều dữ liệu của nhân viên trong kỳ.')
    A=defaultdict(list);P=defaultdict(list)
    for r in recs:A[r.ngay_cham_cong].append(r)
    for p in plans:P[p.day].append(p)
    days=[];d=start;closed=min(end,today-timedelta(days=1))
    while d<=end:
        a=day_audit(d,P[d],A[d],closed,today)
        if d<today and not P[d] and not A[d]:a['calendar_label']='Không có lịch'
        days.append(a);d+=timedelta(days=1)
    pay=None
    if e.dnu_workflow_role!='director':
        rows=env['bang_luong'].search([('nhan_vien_id','=',eid),('thang','=',str(start.month)),('nam','=',start.year)],limit=2)
        if len(rows)==1:pay={'id':rows[0].id,'stage':rows[0].fbi_stage,'net':number(rows[0].thuc_linh)}
        elif len(rows)>1:pay={'duplicate':True}
    return {'month':info['month'],'today':today.isoformat(),'employee':{'id':e.id,'name':e.ho_va_ten,'code':e.ma_dinh_danh,'dept':e.phong_ban_id.ten_don_vi or 'Chưa phân phòng','position':e.chuc_vu_id.ten_chuc_vu or '—','manager':e.quan_ly_truc_tiep_id.ho_va_ten or 'Chưa phân công','role':e.dnu_workflow_role or '', 'status':e.trang_thai_lam_viec,'email':e.email or '', 'phone':e.so_dien_thoai or '', 'start':str(e.ngay_vao_lam or ''),'account':'active' if e.user_id and e.user_id.active else 'inactive' if e.user_id else 'none'},
            'days':days,'requests':[{'id':t.id,'date':str(t.day),'kind':t.kind,'reason':str(t.reason or '')[:2000],'state':t.state,'reviewer':t.reviewer.name or '', 'approver':e.quan_ly_truc_tiep_id.ho_va_ten or '', 'shift':SHIFT.get(t.shift,t.shift),'can_review':bool(t.state=='Chờ duyệt' and can_review(me,t))} for t in tickets],
            'payroll':pay}

class DNUPayrollDirectorEmployee(http.Controller):
    @http.route('/dnu/director/employee/data',type='http',auth='user',methods=['GET'])
    def detail(self,month='',employee_id='',**kw):
        try:return reply(dnu_director_employee_detail(request.env,month,employee_id))
        except AccessError as exc:return reply({'error':str(exc)},403)
        except (Invalid,ValidationError,UserError,ValueError,TypeError) as exc:return reply({'error':str(exc)},400)
        except Exception:
            _logger.exception('DNU director staff detail failed')
            return reply({'error':'Chưa tải được hồ sơ. Kiểm tra nhật ký Odoo.'},500)
# /DNU_DIRECTOR_OVERVIEW_BACKEND_V2
# DNU_DIRECTOR_EXCLUDE_WORKBENCH_V2
# DNU_EXECUTIVE_INSIGHTS_V1
def dnu_insights_metrics():
    return dict(planned=0,covered=0,missing=0,draft=0,incomplete=0,late=0,early=0,duplicate=0,unplanned=0,leave=0,hours=0.0,credit=0.0)

def dnu_insights_pay():
    return dict(waiting=0,waiting_money=0.0,signed=0,signed_money=0.0,paid=0,paid_money=0.0,draft=0,disputed=0,legacy=0,duplicates=0)

def dnu_insights_number(v):
    n=float(v or 0)
    if not math.isfinite(n):raise Invalid('Có dữ liệu số không hợp lệ trong báo cáo.')
    return n

def dnu_insights_data(env,month=''):
    from odoo.addons.dnu_attendance_review.models.review import period_info
    me=dnu_director_access(env)
    info=period_info(env,month)
    start,end,today=info['start'],info['end'],info['today']
    # Use completed days only, not today's open shifts or future scheduled shifts.
    stop=min(end,today-timedelta(days=1))
    prev_end=start-timedelta(days=1);prev_start=prev_end.replace(day=1)
    elapsed=max(0,(stop-start).days+1)
    prev_stop=prev_end if stop==end else min(prev_end,prev_start+timedelta(days=elapsed-1))
    E=env['nhan_vien'].sudo()
    people=E.search([('ma_dinh_danh','not like',PREFIX+'%')],order='ho_va_ten,id',limit=2001)
    if len(people)>2000:raise Invalid('Báo cáo hỗ trợ tối đa 2.000 hồ sơ mỗi phạm vi.')
    ids=people.ids
    person={e.id:e for e in people}
    depts={};roster={}
    for e in people:
        key=e.phong_ban_id.id or 0
        if key not in depts:
            depts[key]={'id':key,'name':e.phong_ban_id.ten_don_vi or 'Chưa phân phòng','active':0,'inactive':0,'new':0,'without_manager':0,'requests':0,
                        'current':dnu_insights_metrics(),'previous':dnu_insights_metrics(),'pay':dnu_insights_pay()}
        d=depts[key]
        active=e.trang_thai_lam_viec=='dang_lam_viec'
        joined=bool(e.ngay_vao_lam and start<=e.ngay_vao_lam<=min(end,today))
        manager=e.quan_ly_truc_tiep_id
        manager_id=manager.id or 0
        no_manager=bool(active and e.dnu_workflow_role!='director' and (not manager_id or manager_id==e.id or manager_id not in person or manager.trang_thai_lam_viec!='dang_lam_viec'))
        d['active' if active else 'inactive']+=1
        if joined:d['new']+=1
        if no_manager:d['without_manager']+=1
        roster[e.id]={'id':e.id,'name':e.ho_va_ten or e.ma_dinh_danh or '—','code':e.ma_dinh_danh or '','dept':key,'position':e.chuc_vu_id.ten_chuc_vu or '—','role':e.dnu_workflow_role or '',
                      'status':e.trang_thai_lam_viec,'active':active,'joined':joined,'join_date':str(e.ngay_vao_lam or ''),'manager_id':manager_id,'manager':manager.ho_va_ten or 'Chưa phân công','without_manager':no_manager,
                      'current':dnu_insights_metrics(),'requests':0,'request_days':[],'pay_issue':0,'events':[]}
    C=env['cham_cong'].sudo();S=env['cc.studio.schedule'].sudo()
    att=C.search([('nhan_vien_id','in',ids),('state','!=','huy'),('ngay_cham_cong','>=',prev_start),('ngay_cham_cong','<=',stop)],limit=150001)
    plans=S.search([('employee','in',ids),('day','>=',prev_start),('day','<=',stop)],limit=150001)
    if len(att)>150000 or len(plans)>150000:raise Invalid('Quá nhiều dữ liệu công cho hai kỳ.')
    recs=defaultdict(list);slots=set()
    simulated=bool(info['simulation'])
    def bucket(day):
        if start<=day<=stop:return 'current'
        if prev_start<=day<=prev_stop:return 'previous'
        return None
    for a in att:
        if '[DO AN - DU LIEU MO PHONG 12/2026]' in (a.ghi_chu or ''):simulated=True
        if bucket(a.ngay_cham_cong):
            recs[(a.nhan_vien_id.id,a.ngay_cham_cong,a.ca_lam_viec)].append(a)
    for p in plans:
        if bucket(p.day):
            slots.add((p.employee.id,p.day,p.shift))
    def add(eid,day,k,value=1):
        b=bucket(day);r=roster[eid]
        depts[r['dept']][b][k]+=value
        if b=='current':r['current'][k]+=value
    def alert(eid,day,shift,k,text):
        if bucket(day)=='current':
            r=roster[eid]
            # Keep all issue categories in counters; only a bounded list of day examples.
            if len(r['events'])<250:
                r['events'].append({'date':day.isoformat(),'shift':SHIFT.get(shift,shift or '—'),'kind':k,'text':text})
    for eid,day,shift in sorted(slots|set(recs),key=lambda v:(v[1],v[0],str(v[2]))):
        key=(eid,day,shift);rr=recs.get(key,[]);planned=key in slots
        if planned:
            add(eid,day,'planned')
            if rr:add(eid,day,'covered')
            else:
                add(eid,day,'missing');alert(eid,day,shift,'missing','Đã phân ca nhưng chưa có bản ghi công')
        elif rr:
            add(eid,day,'unplanned');alert(eid,day,shift,'unplanned','Có bản ghi công nhưng chưa thấy ca tương ứng')
        if not rr:continue
        valid=[r for r in rr if r.state=='xac_nhan']
        if len(rr)>1:
            add(eid,day,'duplicate');alert(eid,day,shift,'duplicate','Nhiều bản ghi cùng ngày/ca, cần đối soát')
        if len(valid)==1:
            add(eid,day,'hours',dnu_insights_number(valid[0].so_gio_lam));add(eid,day,'credit',dnu_insights_number(valid[0].so_ngay_cong))
        if any(r.state!='xac_nhan' for r in rr):
            add(eid,day,'draft');alert(eid,day,shift,'draft','Công chưa xác nhận')
        if any(r.trang_thai not in LEAVE and (not r.gio_vao or not r.gio_ra) for r in rr):
            add(eid,day,'incomplete');alert(eid,day,shift,'incomplete','Thiếu giờ vào hoặc ra')
        if any(r.trang_thai=='di_muon' for r in rr):
            add(eid,day,'late');alert(eid,day,shift,'late','Có ghi nhận đi muộn')
        if any(r.trang_thai=='ve_som' for r in rr):
            add(eid,day,'early');alert(eid,day,shift,'early','Có ghi nhận về sớm')
        if any(r.trang_thai in LEAVE for r in valid):add(eid,day,'leave')
    # All pending requests in the chosen month are view-only here.
    tickets=env['cc.studio.proposal'].sudo().search([('employee','in',ids),('day','>=',start),('day','<=',end),('state','=','Chờ duyệt')],order='day,id',limit=10001)
    if len(tickets)>10000:raise Invalid('Quá nhiều đơn chờ.')
    for t in tickets:
        r=roster[t.employee.id];r['requests']+=1;depts[r['dept']]['requests']+=1
        if len(r['request_days'])<50:r['request_days'].append({'date':str(t.day),'kind':t.kind or 'Đơn từ','shift':SHIFT.get(t.shift,t.shift or '—')})
    # Payroll by department. Never sudo payroll; do not compute net pay or alter status.
    salary_ids=[e.id for e in people if e.dnu_workflow_role!='director']
    pay_available=True
    try:
        pays=env['bang_luong'].search([('nhan_vien_id','in',salary_ids),('thang','=',str(start.month)),('nam','=',start.year),('state','!=','huy')],limit=10001)
        if len(pays)>10000:raise Invalid('Quá nhiều phiếu lương.')
        grouped=defaultdict(list)
        for p in pays:
            if p.nhan_vien_id.id in salary_ids:grouped[p.nhan_vien_id.id].append(p)
        for eid,items in grouped.items():
            r=roster[eid];p=depts[r['dept']]['pay']
            if len(items)!=1:p['duplicates']+=1;r['pay_issue']+=1;continue
            v=items[0];stage=v.fbi_stage
            if stage=='cancelled':continue
            if stage=='waiting':p['waiting']+=1;p['waiting_money']+=dnu_insights_number(v.thuc_linh)
            elif stage in ('approved','published','disputed','acknowledged'):
                p['signed']+=1;p['signed_money']+=dnu_insights_number(v.thuc_linh)
                if stage=='disputed':p['disputed']+=1;r['pay_issue']+=1
            elif stage=='paid':p['paid']+=1;p['paid_money']+=dnu_insights_number(v.thuc_linh)
            elif stage=='draft':p['draft']+=1
            else:p['legacy']+=1
    except AccessError:
        pay_available=False
        for d in depts.values():d['pay']=dnu_insights_pay()
        for r in roster.values():r['pay_issue']=0
    # Seven upcoming calendar days, independent of reporting month.
    upcoming_start=today+timedelta(days=1);upcoming_end=today+timedelta(days=7)
    future=S.search([('employee','in',ids),('day','>=',upcoming_start),('day','<=',upcoming_end)],limit=50001)
    if len(future)>50000:raise Invalid('Quá nhiều ca trong 7 ngày tới.')
    calendar={upcoming_start+timedelta(days=i):{'date':(upcoming_start+timedelta(days=i)).isoformat(),'total':0,'people':set(),'dept':defaultdict(int),'shifts':defaultdict(int)} for i in range(7)}
    uniq=set()
    for v in future:
        k=(v.employee.id,v.day,v.shift)
        if k in uniq:continue
        uniq.add(k)
        r=roster[v.employee.id];day=calendar[v.day];day['total']+=1;day['people'].add(v.employee.id);day['dept'][r['dept']]+=1;day['shifts'][SHIFT.get(v.shift,v.shift or '—')]+=1
    cal=[]
    for day in calendar.values():
        cal.append(dict(day,people=len(day['people']),dept=dict(day['dept']),shifts=dict(day['shifts'])))
    for d in depts.values():
        for key in ('current','previous','pay'):
            d[key]={k:round(v,2) if isinstance(v,float) else v for k,v in d[key].items()}
    for r in roster.values():
        r['current']={k:round(v,2) if isinstance(v,float) else v for k,v in r['current'].items()}
    return {'name':me.ho_va_ten,'director_id':me.id,'today':today.isoformat(),'month':info['month'],'current_from':start.isoformat(),'current_to':stop.isoformat() if elapsed else '',
            'previous_from':prev_start.isoformat(),'previous_to':prev_stop.isoformat() if prev_stop>=prev_start else '',
            'simulation':simulated,'pay_available':pay_available,'departments':sorted(depts.values(),key=lambda d:(-d['active'],d['name'])),
            'employees':list(roster.values()),'upcoming':cal}

class DNUExecutiveInsights(http.Controller):
    @http.route('/dnu/director/insights',type='http',auth='user',methods=['GET'])
    def board(self,**kw):
        dnu_director_access(request.env)
        html=Path(__file__).with_name('dnu_director_insights.html').read_text(encoding='utf-8')
        return request.make_response(html,headers=[('Content-Type','text/html; charset=utf-8'),('Cache-Control','no-store'),('X-Frame-Options','SAMEORIGIN'),('X-Content-Type-Options','nosniff')])
    @http.route('/dnu/director/insights/data',type='http',auth='user',methods=['GET'])
    def data(self,month='',**kw):
        try:return reply(dnu_insights_data(request.env,month))
        except AccessError as exc:return reply({'error':str(exc)},403)
        except (Invalid,ValidationError,UserError,ValueError,TypeError) as exc:return reply({'error':str(exc)},400)
        except Exception:
            _logger.exception('DNU executive insights failed')
            return reply({'error':'Chưa tải được báo cáo điều hành. Kiểm tra nhật ký Odoo.'},500)
# /DNU_EXECUTIVE_INSIGHTS_V1

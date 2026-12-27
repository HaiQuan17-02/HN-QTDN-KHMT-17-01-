from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
import calendar
import hashlib
import json
import math
import re

from odoo import fields, models
from odoo.exceptions import AccessError, UserError
from odoo.addons.fbi_payroll_approval.models import approval as payroll

STAFF = 'dnu_attendance_review.group_accounting_staff'
TZ = timezone(timedelta(hours=7))
LEAVE = {'nghi', 'nghi_co_phep', 'nghi_khong_phep'}
SHIFTS = {'hanh_chinh':'Hành chính','sang':'Ca sáng','chieu':'Ca chiều','toi':'Ca tối'}
STATUS = {'di_lam':'Đi làm','di_muon':'Đi muộn','ve_som':'Về sớm','thieu_cong':'Thiếu công',
          'nua_ngay':'Nửa ngày','nghi':'Nghỉ','nghi_co_phep':'Nghỉ có phép',
          'nghi_khong_phep':'Nghỉ không phép','tang_ca':'Tăng ca'}
STATES = {'new':'Chưa lập','chief':'Chờ Kế toán trưởng','director':'Chờ Giám đốc',
          'approved':'Giám đốc đã xác nhận','staff_return':'Trả về Kế toán viên',
          'chief_return':'Trả về Kế toán trưởng'}

def role_for(user):
    if not user.active or user.id == 1 or not user.has_group('base.group_user'):
        return 'none'
    old = payroll.actor(user)
    staff = user.has_group(STAFF)
    if old == 'admin':
        return 'admin' if not staff else 'none'
    if old in ('accountant','director'):
        return ('chief' if old == 'accountant' else 'director') if not staff else 'none'
    # A conflicting legacy accountant/director is never treated as a junior.
    if user.has_group(payroll.ACCOUNTANT) or user.has_group(payroll.DIRECTOR):
        return 'none'
    if staff and not any(user.has_group(x) for x in (
        'cham_cong_tinh_luong.group_cham_cong_nhan_su',
        'cham_cong_tinh_luong.group_cham_cong_quan_tri')):
        return 'staff'
    return 'none'

def require_role(env):
    role=role_for(env.user)
    if role=='none':
        raise AccessError('Bạn không có quyền đối soát công phòng ban.')
    # The legacy custom attendance models have no company_id. Never expose their
    # global dataset from a multi-company database.
    if env['res.company'].sudo().search_count([])!=1:
        raise AccessError('Dữ liệu chấm công hiện chưa tách theo công ty. Cần cấu hình phạm vi công ty trước.')
    return role

def today_vn():
    return datetime.now(TZ).date()

def period_info(env, month):
    today=today_vn()
    month=month or today.strftime('%Y-%m')
    if not isinstance(month,str) or not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])',month):
        raise UserError('Kỳ báo cáo không hợp lệ.')
    year,mon=map(int,month.split('-'))
    if year<2000 or year>today.year or (year,mon)>(today.year,today.month):
        raise UserError('Chưa thể đối soát kỳ tương lai.')
    start=date(year,mon,1)
    end=date(year,mon,calendar.monthrange(year,mon)[1])
    cutoff_fn=getattr(payroll,'coursework_cutoff',None)
    cutoff=cutoff_fn(env,start) if cutoff_fn else None
    if cutoff and not (start<=cutoff<=end and cutoff<today):
        cutoff=None
    return {'month':month,'start':start,'end':end,'through':cutoff or min(end,today),
            'closed':bool(cutoff) or today>end,'simulation':bool(cutoff),'today':today}

def num(value):
    n=float(value or 0)
    if not math.isfinite(n):raise UserError('Phát hiện giá trị công không hợp lệ.')
    return round(n,2)

def clock(value):
    if not value:return ''
    return (value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value).astimezone(TZ).strftime('%d/%m %H:%M')

def json_text(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)

def digest(value):
    return hashlib.sha256(json_text(value).encode('utf-8')).hexdigest()

def dept_at(person, history, day):
    # Primary position only; a concurrent appointment is not a second attendance allocation.
    # For a gap in known history use an explicit unassigned bucket instead of
    # retroactively charging every historical day to the current department.
    candidates=[h for h in history if h.loai_chuc_vu!='Kiêm nhiệm'
                and h.ngay_bat_dau and h.ngay_bat_dau<=day
                and (not h.ngay_ket_thuc or h.ngay_ket_thuc>=day)]
    if candidates:
        h=max(candidates,key=lambda x:(x.ngay_bat_dau,x.id))
        return (h.don_vi_id.id or 0,False)
    if not any(h.loai_chuc_vu!='Kiêm nhiệm' and h.ngay_bat_dau for h in history) and person.phong_ban_id:
        return (person.phong_ban_id.id,True)
    return (0,True)

def make_day(day, records, plans, closed_day, fallback):
    valid=[r for r in records if r.state!='huy']
    conf=[r for r in valid if r.state=='xac_nhan']
    draft=[r for r in valid if r.state!='xac_nhan']
    plan=[p.shift for p in plans]
    flags=[]
    missing=bool(plan and not valid and closed_day)
    if missing:flags.append('Đã phân ca, chưa có công')
    if valid and not plan:flags.append('Chưa có lịch phân ca')
    if len(plan)>1:flags.append('Nhiều lịch cùng ngày')
    if len(valid)>1:flags.append('Nhiều bản ghi cùng ngày')
    if valid and plan and any(r.ca_lam_viec not in plan for r in valid):flags.append('Ca không khớp lịch')
    if draft:flags.append('Công chưa xác nhận')
    if any(r.trang_thai not in LEAVE and (not r.gio_vao or not r.gio_ra or r.gio_ra<r.gio_vao) for r in valid):flags.append('Thiếu/sai giờ vào ra')
    for s in ('di_muon','ve_som','thieu_cong','nua_ngay','nghi_khong_phep'):
        if any(r.trang_thai==s for r in valid):flags.append(STATUS[s])
    if fallback:flags.append('Chưa xác định chắc phòng ban theo lịch sử')
    rows=[]
    for r in records:
        rows.append({'id':r.id,'shift':SHIFTS.get(r.ca_lam_viec,r.ca_lam_viec or ''),
                     'in':clock(r.gio_vao),'out':clock(r.gio_ra),
                     'stamp_in':str(r.gio_vao or ''),'stamp_out':str(r.gio_ra or ''),
                     'status':STATUS.get(r.trang_thai,r.trang_thai or ''),'state':r.state,
                     'hours':num(r.so_gio_lam),'credit':num(r.so_ngay_cong),'ot':num(r.so_gio_tang_ca)})
    return {'date':day.isoformat(),'plan':[SHIFTS.get(x,x) for x in plan],
            'records':rows,'flags':flags,'missing':int(missing),
            'draft':len(draft),'confirmed':len(conf),'late':sum(r.trang_thai=='di_muon' for r in valid),
            'absent':sum(r.trang_thai=='nghi_khong_phep' for r in valid),
            'hours':num(sum(r.so_gio_lam for r in conf)),
            'credit':num(sum(r.so_ngay_cong for r in conf)),
            'ot':num(sum(r.so_gio_tang_ca for r in conf)),
            'simulated':any('[DO AN - DU LIEU MO PHONG 12/2026]' in (r.ghi_chu or '') for r in records),
            'all_simulated':all('[DO AN - DU LIEU MO PHONG 12/2026]' in (r.ghi_chu or '') for r in records)}

def build_month(env, info):
    # Only invoked after require_role. Return attendance-only fields; no salary,
    # contacts, identity documents, images, coordinates or reason text.
    E=env['nhan_vien'].sudo()
    C=env['cham_cong'].sudo()
    S=env['cc.studio.schedule'].sudo()
    H=env['lich_su_cong_tac'].sudo()
    D=env['don_vi'].sudo()
    start,end=info['start'],info['through']
    emps=E.search([('ma_dinh_danh','not like','FBI-DEMO-KT-%')],order='ho_va_ten,id',limit=2001)
    if len(emps)>2000:raise UserError('Phạm vi vượt 2.000 hồ sơ; cần báo cáo theo nhóm nhỏ hơn.')
    ids=emps.ids
    ats=C.search([('nhan_vien_id','in',ids),('ngay_cham_cong','>=',start),('ngay_cham_cong','<=',end)],
                 order='ngay_cham_cong,id',limit=100001)
    plans=S.search([('employee','in',ids),('day','>=',start),('day','<=',end)],order='day,id',limit=100001)
    hist=H.search([('nhan_vien_id','in',ids)],order='ngay_bat_dau,id',limit=100001)
    if max(len(ats),len(plans),len(hist))>100000:raise UserError('Quá nhiều dữ liệu nguồn trong phạm vi.')
    if info['simulation'] and any('[DO AN - DU LIEU MO PHONG 12/2026]' not in (r.ghi_chu or '') for r in ats):
        # Do not mark mixed actual data as a synthetic early-close. Fall back
        # to the ordinary month preview, and do not permit early submission.
        info.update(simulation=False,closed=info['today']>info['end'],through=min(info['end'],info['today']))
        return build_month(env,info)
    by_a=defaultdict(list);by_p=defaultdict(list);by_h=defaultdict(list)
    for r in ats:by_a[(r.nhan_vien_id.id,r.ngay_cham_cong)].append(r)
    for p in plans:by_p[(p.employee.id,p.day)].append(p)
    for h in hist:by_h[h.nhan_vien_id.id].append(h)
    names={d.id:d.ten_don_vi for d in D.search([],order='ten_don_vi,id')}
    names[0]='Chưa phân phòng'
    buckets={}
    def bucket(did):
        if did not in buckets:
            buckets[did]={'department_id':did,'department':names.get(did,'Phòng ban không còn tồn tại'),
                          'month':info['month'],'through':end.isoformat(),
                          'simulation':info['simulation'],'closed':info['closed'],'people':[]}
        return buckets[did]
    for e in emps:
        people={}
        history=by_h[e.id]
        for offset in range((end-start).days+1):
            day=start+timedelta(days=offset)
            records=by_a[(e.id,day)];schedule=by_p[(e.id,day)]
            if not records and not schedule and e.ngay_vao_lam and e.ngay_vao_lam>day:continue
            if not records and not schedule and e.trang_thai_lam_viec!='dang_lam_viec':
                if not any(h.loai_chuc_vu!='Kiêm nhiệm' and h.ngay_bat_dau
                           and h.ngay_bat_dau<=day and h.ngay_ket_thuc and h.ngay_ket_thuc>=day for h in history):
                    continue
            did,fallback=dept_at(e,history,day)
            if did not in people:
                p={'id':e.id,'name':e.ho_va_ten or e.ma_dinh_danh or 'Nhân viên',
                   'code':e.ma_dinh_danh or '', 'days':[], 'credit':0,'hours':0,'ot':0,
                   'draft':0,'missing':0,'late':0,'absent':0,'issues':0,'confirmed':0}
                people[did]=p
                bucket(did)['people'].append(p)
            p=people[did]
            if not records and not schedule:continue
            d=make_day(day,records,schedule,day<info['today'] or info['closed'],fallback)
            p['days'].append(d)
            for k in ('credit','hours','ot','draft','missing','late','absent','confirmed'):
                p[k]+=d[k]
            p['issues']+=bool(d['flags'])
        for p in people.values():
            for k in ('credit','hours','ot'):p[k]=num(p[k])
    # Empty departments are shown too, but do not generate empty approval records.
    for did in names:
        if did:bucket(did)
    for b in buckets.values():
        b['people'].sort(key=lambda p:(p['name'].casefold(),p['id']))
        b['totals']={'people':len(b['people']), 'no_data':sum(not p['days'] for p in b['people'])}
        for k in ('credit','hours','ot','draft','missing','late','absent','issues','confirmed'):
            b['totals'][k]=num(sum(p[k] for p in b['people']))
        b['contains_simulated']=any(d['simulated'] for p in b['people'] for d in p['days'])
    return buckets

class AttendanceReview(models.Model):
    _name='dnu.attendance.review'
    _description='DNU – Hồ sơ trình duyệt chấm công phòng ban'
    _order='period desc, department asc'
    period=fields.Date(required=True,index=True,readonly=True)
    dept_key=fields.Integer(required=True,readonly=True)
    department=fields.Char(required=True,readonly=True)
    state=fields.Selection([(k,v) for k,v in STATES.items() if k!='new'],required=True,index=True,readonly=True)
    revision=fields.Integer(default=1,readonly=True)
    prepared_by=fields.Many2one('res.users',required=True,readonly=True,ondelete='restrict')
    chief_by=fields.Many2one('res.users',readonly=True,ondelete='restrict')
    director_by=fields.Many2one('res.users',readonly=True,ondelete='restrict')
    snapshot_json=fields.Text(required=True,readonly=True)
    digest_value=fields.Char(required=True,readonly=True)
    audit_json=fields.Text(default='[]',readonly=True)
    _unique_period_dept=models.Constraint('unique(period,dept_key)','Mỗi phòng ban chỉ có một hồ sơ trình duyệt trong kỳ.')

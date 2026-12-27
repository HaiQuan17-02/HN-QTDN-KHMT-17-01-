from datetime import date, datetime, timedelta
import unicodedata
from odoo import api, fields, models
from odoo.exceptions import UserError

TZ=timedelta(hours=7)
SHIFTS={'hanh_chinh','sang','chieu','toi'}
MOD='cham_cong_tinh_luong.'
LEAD={'head','chief','director'}
_TOKEN=object()
ROLES=[('staff','Nhân viên'),('accounting_staff','Kế toán viên'),('head','Trưởng phòng'),('chief','Kế toán trưởng'),('director','Giám đốc')]

class Employee(models.Model):
    _inherit='nhan_vien'
    dnu_workflow_role=fields.Selection(ROLES,readonly=True,copy=False,index=True)
    # DNU_V14: separate request-approval duty, no extra payroll/admin rights.
    dnu_hr_deputy=fields.Boolean(string='Phó trưởng phòng Nhân sự (duyệt đơn)',readonly=True,copy=False,index=True)
    @api.model_create_multi
    def create(self, vals_list):
        require(not any(v.get('dnu_hr_deputy') for v in vals_list) and not self.env.context.get('default_dnu_hr_deputy'),
                'Chỉ bổ nhiệm Phó trưởng phòng qua quy trình quản trị.')
        return super().create(vals_list)
    def write(self, vals):
        if 'dnu_hr_deputy' in vals:
            require(self.env.is_superuser() and self.env.context.get('_dnu_review_token') is _TOKEN,
                    'Không tự thay đổi quyền Phó trưởng phòng Nhân sự.')
        return super().write(vals)

class Department(models.Model):
    _inherit='don_vi'
    dnu_workflow_head_id=fields.Many2one('nhan_vien',readonly=True,copy=False)

def require(ok,msg='Bạn không có quyền thực hiện thao tác này.'):
    if not ok:raise UserError(msg)

def employee(env):
    if not env.user.active or not env.user.has_group('base.group_user'):return env['nhan_vien'].browse()
    e=env['nhan_vien'].sudo().search([('user_id','=',env.uid)],limit=2)
    if len(e)!=1 or not e.dnu_workflow_role:return env['nhan_vien'].browse()
    require(env['res.company'].sudo().search_count([])==1,'Cần thiết lập phạm vi công ty.')
    return e

def manages(actor,target):
    if not actor or not target or actor.id==target.id or not target.dnu_workflow_role:return False
    if target.quan_ly_truc_tiep_id.id!=actor.id:return False
    if actor.dnu_workflow_role=='director':
        return target.dnu_workflow_role in ('head','chief')
    return (actor.dnu_workflow_role in ('head','chief')
        and target.dnu_workflow_role in ('staff','accounting_staff')
        and actor.phong_ban_id and actor.phong_ban_id.id==target.phong_ban_id.id
        and actor.phong_ban_id.dnu_workflow_head_id.id==actor.id)

def _norm(s):
    return ' '.join(''.join(c for c in unicodedata.normalize('NFKD',str(s or '').lower()) if not unicodedata.combining(c)).replace('đ','d').split())

def is_hr_deputy(a):
    return bool(a and a.dnu_hr_deputy and a.dnu_workflow_role=='staff'
                and a.trang_thai_lam_viec=='dang_lam_viec' and a.user_id.active
                and a.phong_ban_id and 'nhan su' in _norm(a.phong_ban_id.ten_don_vi)
                and a.phong_ban_id.dnu_workflow_head_id
                and a.phong_ban_id.dnu_workflow_head_id.id!=a.id
                and a.quan_ly_truc_tiep_id==a.phong_ban_id.dnu_workflow_head_id)

def deputy_for(env):
    people=env['nhan_vien'].sudo().search([('dnu_hr_deputy','=',True)])
    return people if len(people)==1 and is_hr_deputy(people) else env['nhan_vien'].browse()

def two_stage(t):
    return bool(t.dnu_two_stage or t.employee.dnu_workflow_role in ('head','chief'))

def can_review(actor,t):
    if not actor or not t or actor.id==t.employee.id or not actor.user_id or t.author.id==actor.user_id.id or actor.trang_thai_lam_viec!='dang_lam_viec' or t.state!='Chờ duyệt':
        return False
    if two_stage(t):
        if not t.dnu_hr_approved_by:
            deputy=deputy_for(actor.env)
            return bool(deputy and deputy.id==actor.id)
        return bool(actor.dnu_workflow_role=='director' and manages(actor,t.employee)
                    and t.dnu_hr_approved_at and t.dnu_hr_approved_by.id!=actor.user_id.id)
    return manages(actor,t.employee)

def next_approver(e,t=None):
    if (two_stage(t) if t else e.dnu_workflow_role in ('head','chief')) and not (t and t.dnu_hr_approved_by):
        d=deputy_for(e.env)
        return d.ho_va_ten+' · Phó trưởng phòng Nhân sự' if d else 'Chưa bổ nhiệm Phó trưởng phòng Nhân sự'
    return e.quan_ly_truc_tiep_id.ho_va_ten or 'Chưa phân công'

def ticket_data(t,a,uid):
    pending=t.state=='Chờ duyệt'
    label=('Chờ Giám đốc' if t.dnu_hr_approved_by else 'Chờ Phó trưởng phòng Nhân sự') if pending and two_stage(t) else t.state
    return dict(id=t.id,e=t.employee.id,employee_name=t.employee.ho_va_ten,team=t.employee.phong_ban_id.ten_don_vi or '',
                d=str(t.day),s=t.shift,k=t.kind,n=t.reason,state=t.state,stage_label=label,a=clock(t.start),b=clock(t.end),
                own=t.author.id==uid,by=t.reviewer.name or '',approver=next_approver(t.employee,t),
                hr_by=t.dnu_hr_approved_by.name or '',hr_at=str(t.dnu_hr_approved_at or ''),can_review=bool(can_review(a,t)))

class ProposalGuard(models.Model):
    _inherit='cc.studio.proposal'
    dnu_two_stage=fields.Boolean(readonly=True,copy=False,index=True)
    dnu_hr_approved_by=fields.Many2one('res.users',string='Phó trưởng phòng Nhân sự duyệt',readonly=True,copy=False)
    dnu_hr_approved_at=fields.Datetime(string='Thời gian duyệt cấp Nhân sự',readonly=True,copy=False)
    @api.model_create_multi
    def create(self, vals_list):
        a=employee(self.env)
        for v in vals_list:
            require(self.env.context.get('_dnu_review_token') is _TOKEN and a and v.get('employee')==a.id and v.get('author')==self.env.uid
                    and v.get('state','Chờ duyệt')=='Chờ duyệt' and not v.get('reviewer'),
                    'Chỉ được lập đơn của chính mình; không được tự duyệt.')
        for v in vals_list:
            require(not any(v.get(k) for k in ('dnu_hr_approved_by','dnu_hr_approved_at','dnu_two_stage')), 'Không tự nhập dấu duyệt.')
            v['dnu_two_stage']=a.dnu_workflow_role in ('head','chief')
        ctx={k:v for k,v in self.env.context.items() if k not in ('default_dnu_hr_approved_by','default_dnu_hr_approved_at','default_dnu_two_stage')}
        return super(ProposalGuard,self.with_context(ctx)).create(vals_list)
    def write(self, vals):
        # No direct modification of request identity, workflow, or approver.
        if vals:
            a=employee(self.env)
            require(self.env.context.get('_dnu_review_token') is _TOKEN and all(t.state=='Chờ duyệt' and can_review(a,t) for t in self),
                    'Chỉ người được phân công và đúng cấp duyệt mới được xử lý đơn.')
            if set(vals)=={'dnu_hr_approved_by','dnu_hr_approved_at'}:
                require(is_hr_deputy(a) and vals['dnu_hr_approved_by']==self.env.uid and vals['dnu_hr_approved_at']
                        and all(two_stage(t) and not t.dnu_hr_approved_by for t in self), 'Sai cấp duyệt Nhân sự.')
            else:
                require(set(vals)=={'state','reviewer'} and vals.get('reviewer')==self.env.uid and vals.get('state') in ('Đã duyệt','Từ chối')
                        and (vals['state']=='Từ chối' or all(not two_stage(t) or (t.dnu_hr_approved_by and a.dnu_workflow_role=='director') for t in self)),
                        'Chỉ duyệt cuối khi đủ cấp phê duyệt.')
        return super().write(vals)
    def unlink(self):
        raise UserError('Không xóa đơn chấm công để giữ lịch sử đối soát.')

def clock(dt):return (dt+TZ).strftime('%H:%M') if dt else ''

def load(env,p,a,day,today):
    E=env['nhan_vien'].sudo()
    role=a.dnu_workflow_role
    dom=[('dnu_workflow_role','!=',False)]
    if role in ('head','chief'):dom+=[('phong_ban_id','=',a.phong_ban_id.id)]
    elif role!='director':dom+=[('id','=',a.id)]
    emps=E.search(dom,order='ho_va_ten')
    start=day.replace(day=1);end=(start+timedelta(days=32)).replace(day=1)
    records=env['cham_cong'].sudo().search([('nhan_vien_id','in',emps.ids),('state','!=','huy'),('ngay_cham_cong','>=',min(start,day-timedelta(days=13))),('ngay_cham_cong','<',end)],order='ngay_cham_cong desc,id desc')
    target_ids=[e.id for e in emps if e.id==a.id or manages(a,e)]
    deputy=deputy_for(env)
    is_deputy=bool(deputy and deputy.id==a.id)
    P=env['cc.studio.proposal'].sudo()
    ticket_domain=[('employee','in',target_ids),'|',('state','=','Chờ duyệt'),'&',('day','>=',start),('day','<',end)]
    tickets=P.search(ticket_domain,order='id desc')
    if is_deputy:
        # Request details only; never extend attendance or schedule scope.
        heads=E.search([('dnu_workflow_role','in',['head','chief'])])
        extra=P.search([('employee','in',heads.ids),'|',('state','=','Chờ duyệt'),'&',('day','>=',start),('day','<',end)],order='id desc')
        tickets |= extra.filtered(lambda t: two_stage(t) and ((t.state=='Chờ duyệt' and not t.dnu_hr_approved_by) or t.dnu_hr_approved_by.id==env.uid or t.reviewer.id==env.uid))
    if role=='director':
        tickets=tickets.filtered(lambda t:t.state!='Chờ duyệt' or not two_stage(t) or bool(t.dnu_hr_approved_by))
    week=day-timedelta(days=day.weekday())
    plans=env['cc.studio.schedule'].sudo().search([('employee','in',emps.ids),('day','>=',week),('day','<',week+timedelta(days=7))])
    links={'apps':'/odoo'}
    x=env.ref(MOD+'action_bang_luong_cua_toi',raise_if_not_found=False)
    if x:links['salary']='/odoo/action-'+str(x.id)
    return dict(dnu_org=True,role=role,role_label='Phó trưởng phòng Nhân sự' if is_deputy else dict(ROLES)[role],manager=False,dept_head=role in ('head','chief'),is_department_head=role in ('head','chief'),can_plan=role in LEAD,day=str(day),today=str(today),week=str(week),uid=env.uid,name=env.user.name,links=links,
      approver=next_approver(a),
      plans=[dict(e=x.employee.id,d=str(x.day),s=x.shift) for x in plans],
      people=[dict(id=e.id,name=e.ho_va_ten or e.ma_dinh_danh,code=e.ma_dinh_danh,team=e.phong_ban_id.ten_don_vi or 'Chưa phân phòng',active=e.trang_thai_lam_viec=='dang_lam_viec',me=e.id==a.id,can_plan=bool(manages(a,e)),can_confirm=bool(manages(a,e))) for e in emps],
      rows=[dict(id=r.id,e=r.nhan_vien_id.id,d=str(r.ngay_cham_cong),s=r.ca_lam_viec,a=clock(r.gio_vao),b=clock(r.gio_ra),status=r.trang_thai,h=r.so_gio_lam,ot=r.so_gio_tang_ca,units=r.so_ngay_cong,ok=r.state=='xac_nhan',can_confirm=bool(manages(a,r.nhan_vien_id))) for r in records],
      tickets=[ticket_data(t,a,env.uid) for t in tickets])

def dispatch(env,p):
    a=employee(env)
    op=p.get('op','load')
    if not a:
        require(op not in ('ask','approve','reject'),'Tài khoản chưa được phân công vai trò duyệt đơn DNU.')
        return None # Preserve the administrator's unrelated legacy functions.
    now=fields.Datetime.now();today=(now+TZ).date()
    day=date.fromisoformat(p.get('day') or str(today))
    if op=='load':return load(env,p,a,day,today)
    if op in ('in','out'):
        require(int(p.get('emp') or 0)==a.id,'Chỉ chấm công cho chính mình.')
        return None # Existing camera/network checks remain in the legacy implementation.
    require(op in ('ask','approve','reject','plan','clear','confirm'),'Thao tác không được cấp quyền trong quy trình DNU.')
    eid=int(p['emp']);shift=p['shift'];require(shift in SHIFTS)
    e=env['nhan_vien'].sudo().browse(eid).exists()
    require(e and e.dnu_workflow_role,'Nhân viên không hợp lệ.')
    require(a.trang_thai_lam_viec=='dang_lam_viec')
    if op=='ask':require(a.id==eid and a.quan_ly_truc_tiep_id,'Chỉ lập đơn cho chính mình và phải có người duyệt.')
    elif op not in ('approve','reject'):require(manages(a,e),'Chỉ quản lý trực tiếp được xử lý nhân viên này.')
    env.cr.execute('SELECT id FROM nhan_vien WHERE id=%s FOR UPDATE',[eid])
    C=env['cham_cong'].sudo().with_context(tz='Asia/Ho_Chi_Minh')
    S=env['cc.studio.schedule'].sudo();P=env['cc.studio.proposal'].sudo()
    same=[('nhan_vien_id','=',eid),('ngay_cham_cong','=',day)]
    rec=C.search(same+[('ca_lam_viec','=',shift)],limit=1)
    plan=S.search([('employee','=',eid),('day','=',day)])
    note=str(p.get('note','')).strip()[:500]
    if op in ('plan','clear'):
        require(day>=today and e.trang_thai_lam_viec=='dang_lam_viec','Chỉ phân ca từ hôm nay cho nhân viên đang làm việc.')
        require(not C.search_count(same+[('state','!=','huy')]),'Ngày này đã có công hoặc nghỉ phép.')
        if op=='clear':plan.unlink()
        elif plan:plan.write(dict(shift=shift,planner=env.uid))
        else:S.create(dict(employee=eid,day=day,shift=shift,planner=env.uid))
    elif op=='confirm':
        require(rec and rec.id==int(p['id']) and rec.state=='nhap' and rec.gio_vao and rec.gio_ra,'Chỉ được xác nhận ca nháp có đủ giờ.')
        rec.action_xac_nhan()
    elif op=='ask':
        if a.dnu_workflow_role in ('head','chief'):
            require(deputy_for(env),'Chưa bổ nhiệm Phó trưởng phòng Nhân sự. Không thể bỏ qua cấp duyệt này.')
        kind=p['kind'];require(kind in ('Nghỉ phép','Bổ sung công') and note,'Vui lòng ghi lý do.')
        require(not plan or all(x.shift==shift for x in plan),'Ca không khớp lịch phân ca.')
        require(not P.search_count([('employee','=',eid),('day','=',day),('shift','=',shift),('state','=','Chờ duyệt')]),'Đã có đơn đang chờ cho ca này.')
        start=end=False
        if kind=='Bổ sung công':
            start=datetime.strptime(str(day)+' '+p['start'],'%Y-%m-%d %H:%M')-TZ
            end=datetime.strptime(str(day)+' '+p['end'],'%Y-%m-%d %H:%M')-TZ
            if shift=='toi' and end<start:end+=timedelta(days=1)
            require(start<end<=now and end-start<=timedelta(hours=16),'Giờ bổ sung không hợp lệ hoặc ở tương lai.')
        require(not rec or (kind=='Bổ sung công' and rec.state=='nhap' and rec.gio_vao),'Ca đã có công hoặc đã khóa.')
        P.with_context(_dnu_review_token=_TOKEN).create(dict(employee=eid,day=day,shift=shift,author=env.uid,kind=kind,reason=note,start=start,end=end))
    else:
        tid=int(p['id'])
        env.cr.execute('SELECT id FROM cc_studio_proposal WHERE id=%s FOR UPDATE',[tid])
        t=P.browse(tid).exists()
        if t:t.invalidate_recordset()
        require(t and t.employee.id==eid and t.day==day and t.shift==shift and t.state=='Chờ duyệt' and can_review(a,t),'Đơn không hợp lệ, đã xử lý hoặc không thuộc quyền duyệt.')
        if op=='approve' and two_stage(t) and not t.dnu_hr_approved_by:
            t.with_context(_dnu_review_token=_TOKEN).write(dict(dnu_hr_approved_by=env.uid,dnu_hr_approved_at=fields.Datetime.now()))
            return {'ok':True,'message':'Đã duyệt cấp Nhân sự, chuyển Giám đốc. Chưa cập nhật công.'}
        if op=='approve':
            v=dict(ghi_chu=t.reason)
            require(not plan or all(x.shift==shift for x in plan),'Đơn khác ca đã phân.')
            if t.kind=='Nghỉ phép':
                require(not rec,'Ca đã có công.')
                v.update(trang_thai='nghi_co_phep',loai_cong='cong_phep',auto_update_status=False)
            else:
                require(t.kind=='Bổ sung công' and t.start and t.end and t.start<t.end<=now,'Giờ bổ sung không hợp lệ.')
                require(not rec or (rec.state=='nhap' and rec.gio_vao),'Ca đã khóa hoặc nghỉ phép.')
                others=C.search(same+[('ca_lam_viec','!=',shift),('state','!=','huy')])
                require(not any(r.gio_vao and r.gio_vao<t.end and (not r.gio_ra or r.gio_ra>t.start) for r in others),'Trùng giờ với ca khác.')
                v.update(gio_vao=t.start,gio_ra=t.end,ly_do_di_muon=t.reason)
            if rec:rec.write(v)
            else:rec=C.create(dict(v,nhan_vien_id=eid,ngay_cham_cong=day,ca_lam_viec=shift))
            rec.action_xac_nhan()
        t.with_context(_dnu_review_token=_TOKEN).write(dict(state='Đã duyệt' if op=='approve' else 'Từ chối',reviewer=env.uid))
    return {'ok':True}

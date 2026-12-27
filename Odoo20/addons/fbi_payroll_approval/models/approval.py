from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import math

from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError, UserError

MOD = 'cham_cong_tinh_luong.'
DIRECTOR = 'fbi_payroll_approval.group_fbi_payroll_director'
ACCOUNTANT = MOD + 'group_cham_cong_ke_toan'
ADMIN = (MOD+'group_cham_cong_quan_tri', 'base.group_system')
TZ = timezone(timedelta(hours=7))
LEAVE = {'nghi', 'nghi_co_phep', 'nghi_khong_phep'}
DEMO = 'FBI-DEMO-KT-'
AMOUNTS = {'so_ngay_di_lam','tong_ngay_cong','tong_gio_lam','tong_gio_tang_ca','so_ngay_nghi',
           'luong_co_ban','luong_theo_cong','don_gia_gio','tien_tang_ca','tong_phu_cap',
           'phu_cap_an_trua','phu_cap_xang_xe','phu_cap_trach_nhiem','phu_cap_khac',
           'tong_khen_thuong','tong_ky_luat','tien_bao_hiem','thue_tncn','khau_tru_khac',
           'tong_khau_tru','tong_luong','thuc_linh'}
DERIVED = AMOUNTS | {'luong_theo_ngay_cong','so_ngay_cong_chuan','cong_thuc_tinh_luong','canh_bao','cham_cong_ids','ma_nhan_vien','thang_so','fbi_actor','fbi_stage'}
RECEIPT_FIELDS={'fbi_published_by','fbi_published_at','fbi_recipient_id','fbi_employee_status',
                'fbi_employee_by','fbi_employee_at','fbi_review_round','fbi_feedback_log','fbi_signed_document'}
AUDIT = RECEIPT_FIELDS | {'fbi_submitted_by','fbi_submitted_at','fbi_approved_by','fbi_approved_at','fbi_paid_by',
         'fbi_paid_at','fbi_digest','fbi_payment_ref'}
INPUT = {'nhan_vien_id','thang','nam','ngay_tao','ngay_tao_bang_luong','he_so_tang_ca','ghi_chu'}
NOTIFY = {'salary_notification_sent','salary_computed_notification_sent','salary_confirmed_notification_sent','salary_paid_notification_sent'}

def actor(user):
    if not user.has_group('base.group_user') or user.id == 1:
        return 'none'
    if any(user.has_group(g) for g in ADMIN):
        return 'admin'
    a=user.has_group(ACCOUNTANT); d=user.has_group(DIRECTOR)
    if a and not d:return 'accountant'
    if d and not a:return 'director'
    return 'none'

def period(thang, nam):
    try:
        y,m=int(nam),int(thang)
        if not 2000<=y<=2200:raise ValueError()
        start=date(y,m,1)
        end=date(y+int(m==12),1 if m==12 else m+1,1)
    except (ValueError, TypeError, OverflowError):
        raise ValidationError('Kỳ lương không hợp lệ.')
    return start,end

def today_vn():
    return datetime.now(TZ).date()

def coursework_cutoff(env, start):
    """The only early-close case: explicitly seeded December coursework database."""
    if env.cr.dbname!='qtdn20' or start!=date(2026,12,1):
        return None
    try:
        marker=json.loads(env['ir.config_parameter'].sudo().get_str('fbi.coursework.attendance.2026-12',''))
        if (marker.get('purpose')!='coursework synthetic attendance; no real payroll or biometric evidence'
                or marker.get('employee_count')!=102 or marker.get('closed_through')!='2026-12-23'):
            return None
        cutoff=date(2026,12,23)
        return cutoff if today_vn()>cutoff else None
    except (ValueError,TypeError,AttributeError):
        return None

def time_vn(dt):
    return dt.replace(tzinfo=timezone.utc).astimezone(TZ) if dt.tzinfo is None else dt.astimezone(TZ)

def money(v):
    n=float(v or 0)
    if not math.isfinite(n):raise ValidationError('Kết quả lương không hợp lệ.')
    return round(n,2)

class BangLuongApproval(models.Model):
    _inherit = 'bang_luong'

    fbi_actor = fields.Selection([('accountant','Kế toán'),('director','Giám đốc'),('admin','Quản trị'),('none','Không có quyền')],compute='_compute_fbi_actor')
    fbi_stage = fields.Selection([('draft','Nháp / Kế toán đối soát'),('waiting','Chờ Giám đốc xác nhận'),
        ('approved','Giám đốc đã xác nhận'),('published','Chờ nhân viên đối chiếu'),('disputed','Nhân viên thắc mắc'),('acknowledged','Nhân viên đã xác nhận'),('paid','Đã phát lương'),('cancelled','Đã hủy'),('legacy','Phiếu cũ / chưa qua luồng mới')],
        compute='_compute_fbi_stage',string='Tiến độ duyệt')
    fbi_submitted_by = fields.Many2one('res.users',string='Kế toán trình duyệt',readonly=True,copy=False)
    fbi_submitted_at = fields.Datetime(string='Ngày trình duyệt',readonly=True,copy=False)
    fbi_approved_by = fields.Many2one('res.users',string='Giám đốc xác nhận',readonly=True,copy=False)
    fbi_approved_at = fields.Datetime(string='Ngày xác nhận',readonly=True,copy=False)
    fbi_paid_by = fields.Many2one('res.users',string='Kế toán ghi nhận phát lương',readonly=True,copy=False)
    fbi_paid_at = fields.Datetime(string='Ngày ghi nhận phát lương',readonly=True,copy=False)
    fbi_payment_ref = fields.Char(string='Mã chứng từ thanh toán',copy=False)
    fbi_digest = fields.Char(readonly=True,copy=False)
    fbi_published_by=fields.Many2one('res.users',string='Kế toán gửi phiếu',readonly=True,copy=False)
    fbi_published_at=fields.Datetime(string='Ngày gửi nhân viên',readonly=True,copy=False)
    fbi_recipient_id=fields.Many2one('res.users',string='Tài khoản nhận phiếu',readonly=True,copy=False)
    fbi_employee_status=fields.Selection([('awaiting','Chờ đối chiếu'),('accepted','Đã xác nhận đúng'),('disputed','Có thắc mắc')],readonly=True,copy=False)
    fbi_employee_by=fields.Many2one('res.users',string='Người phản hồi',readonly=True,copy=False)
    fbi_employee_at=fields.Datetime(string='Thời gian phản hồi',readonly=True,copy=False)
    fbi_review_round=fields.Integer(default=0,readonly=True,copy=False)
    fbi_feedback_log=fields.Text(string='Lịch sử nghiệp vụ và đối chiếu',readonly=True,copy=False,groups='base.group_system,cham_cong_tinh_luong.group_cham_cong_quan_tri,cham_cong_tinh_luong.group_cham_cong_ke_toan,fbi_payroll_approval.group_fbi_payroll_director')
    fbi_signed_document=fields.Text(string='Bản ghi phiếu đã ký',readonly=True,copy=False,groups='base.group_system,cham_cong_tinh_luong.group_cham_cong_quan_tri,cham_cong_tinh_luong.group_cham_cong_ke_toan,fbi_payroll_approval.group_fbi_payroll_director')

    @api.depends_context('uid')
    def _compute_fbi_actor(self):
        a=actor(self.env.user)
        for r in self:r.fbi_actor=a

    @api.depends('state','fbi_submitted_by','fbi_approved_by','fbi_paid_by','fbi_published_at','fbi_employee_status')
    def _compute_fbi_stage(self):
        for r in self:
            if r.state=='nhap':r.fbi_stage='draft'
            elif r.state=='huy':r.fbi_stage='cancelled'
            elif r.state=='da_tinh' and r.fbi_submitted_by:r.fbi_stage='waiting'
            elif r.state=='xac_nhan' and r.fbi_approved_by and r.fbi_submitted_by:
                r.fbi_stage=({'accepted':'acknowledged','disputed':'disputed'}.get(r.fbi_employee_status,'published') if r.fbi_published_at else 'approved')
            elif r.state=='da_thanh_toan' and r.fbi_paid_by:r.fbi_stage='paid'
            else:r.fbi_stage='legacy'

    def _fbi_require(self, expected):
        if actor(self.env.user)!=expected:
            raise AccessError('Chức năng này chỉ dành cho '+('Kế toán.' if expected=='accountant' else 'Giám đốc.')+' Admin không được duyệt hay phát lương.')
        # DNU_DIR_EXCLUDE_GUARD
        if any(r.nhan_vien_id.sudo().dnu_workflow_role=='director' for r in self):
            raise AccessError('Phiếu của Giám đốc không thuộc quy trình lương nhân viên.')

    def _fbi_lock(self):
        if not self:return
        self.check_access('write')
        self.env.cr.execute('SELECT id FROM bang_luong WHERE id IN %s ORDER BY id FOR UPDATE',[tuple(sorted(self.ids))])
        self.invalidate_recordset()

    def _fbi_coursework_cutoff(self):
        self.ensure_one()
        return coursework_cutoff(self.env,period(self.thang,self.nam)[0])

    def _fbi_log(self, message):
        for r in self:
            # No chatter notification/email for the coursework case; its internal event log remains.
            if not r._fbi_coursework_cutoff():
                r.message_post(body=message)

    @api.model_create_multi
    def create(self, vals_list):
        self._fbi_require('accountant')
        # Independent protection for direct creation or RPC calls.
        for _dnu_v in vals_list:
            _dnu_e=self.env['nhan_vien'].browse(_dnu_v.get('nhan_vien_id') or self.env.context.get('default_nhan_vien_id')).exists()
            if _dnu_e and _dnu_e.sudo().dnu_workflow_role=='director':
                raise ValidationError('Không lập phiếu lương nhân viên cho Giám đốc.')
        for v in vals_list:
            if v.get('state','nhap')!='nhap' or (set(v)&(DERIVED|AUDIT|NOTIFY)):
                raise AccessError('Chỉ được tạo phiếu nháp; không nhập trực tiếp số tiền hoặc dấu duyệt.')
            e=self.env['nhan_vien'].browse(v.get('nhan_vien_id') or self.env.context.get('default_nhan_vien_id')).exists()
            if not e or str(e.ma_dinh_danh or '').startswith(DEMO) or (e.user_id and e.user_id.sudo().has_group(DIRECTOR)):
                raise ValidationError('Chỉ lập phiếu cho hồ sơ nhân viên nghiệp vụ.')
            m=v.get('thang') or self.env.context.get('default_thang') or str(today_vn().month)
            y=v.get('nam') or self.env.context.get('default_nam') or today_vn().year
            start,end=period(m,y)
            if start>today_vn():raise ValidationError('Không lập lương kỳ tương lai.')
        # Canonical states are not accepted from user inputs/default context.
        ctx={k:v for k,v in self.env.context.items() if not (k.startswith('default_') and k[8:] in (DERIVED|AUDIT|NOTIFY|{'state'}))}
        ctx['default_state']='nhap'
        return super(BangLuongApproval,self.with_context(ctx)).create([dict(v,state='nhap') for v in vals_list])

    def write(self,vals):
        keys=set(vals)
        if keys & ({'state'}|DERIVED|NOTIFY|(AUDIT-{'fbi_payment_ref'})):
            raise AccessError('Không sửa trực tiếp tiền lương, trạng thái hoặc lịch sử phê duyệt. Dùng nút nghiệp vụ.')
        if keys & (INPUT|AUDIT):
            self._fbi_require('accountant')
            self._fbi_lock()
            if keys & {'nhan_vien_id','thang','nam'}:
                raise ValidationError('Không đổi danh tính nhân viên/kỳ trên phiếu đã lập.')
            for r in self:
                if keys & INPUT and r.state!='nhap':
                    raise ValidationError('Chỉ chỉnh sửa phiếu nháp.')
                if 'fbi_payment_ref' in keys and (r.state!='xac_nhan' or not r.fbi_approved_by or r.fbi_employee_status!='accepted' or not r.fbi_published_at):
                    raise ValidationError('Chỉ nhập chứng từ sau khi nhân viên xác nhận phiếu đúng.')
        return super().write(vals)

    def unlink(self):
        raise AccessError('Không xóa phiếu lương. Sử dụng quy trình trả lại hoặc hủy nháp.')

    def _fbi_store(self,vals):
        # Private server method: not exposed as RPC. State changes only through guarded actions.
        # Suppress legacy salary notification; chatter records the actual decision.
        from odoo.addons.cc_studio.payroll_fbi import FbiBangLuong
        return super(FbiBangLuong,self).write(vals)

    def _send_salary_notification(self):
        # This deployment publishes the saved status only; no automatic external email/Telegram.
        return True

    def _fbi_snapshot(self, strict=False):
        self.ensure_one()
        e=self.nhan_vien_id
        if not e or str(e.ma_dinh_danh or '').startswith(DEMO) or (e.user_id and e.user_id.sudo().has_group(DIRECTOR)):
            raise ValidationError('Phiếu không thuộc nhân viên nghiệp vụ.')
        start,end=period(self.thang,self.nam);today=today_vn()
        if start>today:raise ValidationError('Kỳ tương lai.')
        trial=coursework_cutoff(self.env,start)
        month_end=end
        if strict and today<end and not trial:
            raise ValidationError('Kỳ chưa kết thúc. Kế toán chỉ được lưu tạm tính; chưa trình duyệt/phát lương.')
        if trial:
            end=trial+timedelta(days=1)
        # Read only data for the employee and period after the role has been checked.
        C=self.env['cham_cong']
        ats=C.search([('nhan_vien_id','=',e.id),('ngay_cham_cong','>=',start),('ngay_cham_cong','<',end),('state','!=','huy')],order='ngay_cham_cong,id')
        plans=self.env['cc.studio.schedule'].sudo().search([('employee','=',e.id),('day','>=',start),('day','<',end)],order='day,id')
        if trial and any('[DO AN - DU LIEU MO PHONG 12/2026]' not in (a.ghi_chu or '') for a in ats):
            raise ValidationError('Chế độ đồ án chỉ chốt bản ghi do bộ dữ liệu kiểm thử tạo.')
        payroll_date=self.ngay_tao
        if not payroll_date or not start<=payroll_date<month_end or payroll_date>today:
            raise ValidationError('Ngày lập phải thuộc kỳ lương và không ở tương lai.')
        if trial:payroll_date=trial
        cfgs=self.env['cau_hinh_luong'].search([
            ('nhan_vien_id','=',e.id),('trang_thai','=','dang_ap_dung'),('ngay_bat_dau','<=',payroll_date),
            '|',('ngay_ket_thuc','=',False),('ngay_ket_thuc','>=',payroll_date)])
        if len(cfgs)!=1:
            raise ValidationError('Cần đúng một cấu hình lương hiệu lực cho nhân viên.')
        # The existing engine is a one-config-per-period calculation. Do not approve
        # a mid-period salary change without an explicit payroll reconciliation.
        if strict:
            effective_start=max(start,e.ngay_vao_lam or start)
            if cfgs.ngay_bat_dau>effective_start or (cfgs.ngay_ket_thuc and cfgs.ngay_ket_thuc<end-timedelta(days=1)):
                raise ValidationError('Cấu hình thay đổi giữa kỳ; cần đối soát lương thủ công trước khi duyệt.')
        A=defaultdict(list);P=defaultdict(list)
        for p in plans:P[p.day].append(p)
        for a in ats:A[a.ngay_cham_cong].append(a)
        confirmed=ats.filtered(lambda a:a.state=='xac_nhan')
        if not confirmed:raise ValidationError('Chưa có bản ghi công đã xác nhận; không suy diễn công từ lịch phân ca.')
        for d,rows in A.items():
            good=[a for a in rows if a.state=='xac_nhan']
            if d>today or len(good)>1:
                raise ValidationError('Công tương lai hoặc công xác nhận trùng ngày '+str(d))
            for a in good:
                if a.trang_thai=='thieu_cong' or (a.trang_thai not in LEAVE and (not a.gio_vao or not a.gio_ra or a.gio_vao>=a.gio_ra)):
                    raise ValidationError('Công xác nhận thiếu giờ: '+str(d))
                if a.gio_ra and time_vn(a.gio_ra)>datetime.now(TZ):
                    raise ValidationError('Giờ ra trong tương lai: '+str(d))
        if strict:
            if not plans:raise ValidationError('Chưa có lịch phân ca tháng; không đủ cơ sở đối soát.')
            for d in sorted(set(P)|set(A)):
                if e.ngay_vao_lam and d<e.ngay_vao_lam:
                    raise ValidationError('Có lịch/công trước ngày vào làm: '+str(d))
                p=P[d];a=A[d]
                if len(p)!=1 or len(a)!=1 or a[0].state!='xac_nhan' or a[0].ca_lam_viec!=p[0].shift:
                    raise ValidationError('Lịch và công chưa khớp hoặc chưa xác nhận ngày '+str(d)+'. Đối soát trước khi duyệt.')
        rewards=self.env['khen_thuong_ky_luat'].search([('nhan_vien_id','=',e.id),('ngay_ap_dung','>=',start),('ngay_ap_dung','<',end)],order='id')
        # Call the existing calculation engine without trusting user-supplied amounts.
        values=self._get_payroll_values(require_config=True,prefetched_data={'configs':cfgs,'cham_cong':confirmed,'rewards_disciplines':rewards})
        if not AMOUNTS.issubset(values):
            raise ValidationError('Bộ tính lương không tương thích. Không ghi phiếu.')
        if values.get('canh_bao'):raise ValidationError(str(values['canh_bao']))
        if money(values['tong_ngay_cong'])!=money(sum(confirmed.mapped('so_ngay_cong'))):
            raise ValidationError('Số công chưa khớp bộ tính lương.')
        for k in AMOUNTS:money(values[k])
        if money(values['thuc_linh'])<0:
            raise ValidationError('Thực lĩnh âm; cần rà soát trước khi lập phiếu.')
        # No database fields on attendance/config are written by this workbench.
        source={
            'employee':e.id,'month':str(start),'asof':str(payroll_date),'he_so':self.he_so_tang_ca,
            'values':{k:money(values[k]) for k in sorted(AMOUNTS)},
            'config':[(x.id,str(x.write_date)) for x in cfgs],
            'attendance':[(x.id,str(x.write_date)) for x in ats],
            'schedule':[(x.id,str(x.write_date)) for x in plans],
            'rewards':[(x.id,str(x.write_date)) for x in rewards],
        }
        if trial:source['coursework_cutoff']=trial.isoformat()
        return {k:values[k] for k in AMOUNTS|{'canh_bao','cong_thuc_tinh_luong'} if k in values},hashlib.sha256(json.dumps(source,sort_keys=True,separators=(',',':')).encode()).hexdigest()

    def _fbi_require_matches(self,strict=True):
        self.ensure_one()
        values,digest=self._fbi_snapshot(strict)
        if self.sudo().fbi_digest!=digest or any(money(self[k])!=money(values[k]) for k in AMOUNTS):
            raise ValidationError('Nguồn công/cấu hình hoặc số tiền đã đổi. Trả lại cho kế toán đối soát và trình duyệt lại.')
        return values,digest

    def action_tinh_luong(self):
        self._fbi_require('accountant');self._fbi_lock()
        for r in self:
            if r.state!='nhap':raise ValidationError('Chỉ tính lại phiếu nháp.')
            values,_=r._fbi_snapshot()
            r._fbi_store(values)
        return True

    def action_tinh_lai_luong(self):
        return self.action_tinh_luong()

    @api.model
    def action_sinh_bang_luong_thang(self,thang,nam,nhan_vien_ids=None):
        self._fbi_require('accountant')
        # DNU_DIRECTOR_BULK_INPUT: no dependence on temporary variable names.
        _dnu_domain=['|',('dnu_workflow_role','=',False),('dnu_workflow_role','!=','director')]
        if nhan_vien_ids is not None:
            _dnu_domain.append(('id','in',nhan_vien_ids or []))
        nhan_vien_ids=self.env['nhan_vien'].search(_dnu_domain).ids
        if not nhan_vien_ids:
            raise ValidationError('Không có nhân viên thuộc quy trình lương được chọn.')
        start,end=period(thang,nam);today=today_vn()
        if start>today:raise ValidationError('Không lập kỳ tương lai.')
        worked=self.env['cham_cong'].search([('ngay_cham_cong','>=',start),('ngay_cham_cong','<',end),
                     ('state','=','xac_nhan')]).mapped('nhan_vien_id').ids
        domain=[('ma_dinh_danh','not like',DEMO+'%'),
                '|',('trang_thai_lam_viec','=','dang_lam_viec'),('id','in',worked),
                '|',('ngay_vao_lam','=',False),('ngay_vao_lam','<',end)]
        if nhan_vien_ids is not None:domain.append(('id','in',nhan_vien_ids))
        people=self.env['nhan_vien'].search(domain)
        people=people.filtered(lambda e:not (e.user_id and e.user_id.sudo().has_group(DIRECTOR)))
        ok=skipped=0;errors=[]
        for e in people:
            try:
                with self.env.cr.savepoint():
                    r=self.search([('nhan_vien_id','=',e.id),('thang','=',str(start.month)),('nam','=',start.year)],limit=1)
                    if r and r.state!='nhap':skipped+=1;continue
                    if not r:r=self.create({'nhan_vien_id':e.id,'thang':str(start.month),'nam':start.year,'ngay_tao':min(today,end-timedelta(days=1)),'state':'nhap'})
                    r.action_tinh_luong()
                    ok+=1
            except (ValidationError,UserError,AccessError) as ex:
                skipped+=1
                if len(errors)<8:errors.append(e.ho_va_ten+': '+str(ex))
        act={'type':'ir.actions.act_url','url':'/cham-cong?fbi_payroll=1','target':'self'}
        return {'type':'ir.actions.client','tag':'display_notification','params':{
            'title':'Lập lương từ công thật','message':f'Đã tính/lưu nháp {ok} phiếu; bỏ qua {skipped}. '+ ' | '.join(errors),
            'sticky':bool(skipped),'type':'warning' if skipped else 'success','next':act}}

    @api.model
    def cron_auto_calculate_payroll(self):
        # Legacy bulk path used sudo and could recalculate paid sheets. Manual accountant only.
        return True

    # DNU_V12_AUTO_RECEIPT
    def _dnu_v12_valid_receipt(self):
        self.ensure_one()
        if self.fbi_employee_by:
            return self.fbi_employee_by == self.fbi_recipient_id
        return bool(self.fbi_employee_at and any(
            h.get('kind') == 'auto_accept' and h.get('round') == self.fbi_review_round
            and h.get('recipient') == self.fbi_recipient_id.id
            for h in self._fbi_feedback_events()))

    @api.model
    def _dnu_v12_auto_accept(self):
        # Private method, scheduled action only; no public RPC entry point.
        import logging
        logger=logging.getLogger(__name__)
        B=self.sudo()
        deadline=fields.Datetime.now()-timedelta(hours=24)
        rows=B.search([('state','=','xac_nhan'),('fbi_employee_status','=','awaiting'),
                       ('fbi_published_at','!=',False),('fbi_published_at','<=',deadline),
                       ('fbi_paid_by','=',False),('fbi_employee_at','=',False)],order='id')
        for r in rows:
            try:
                with self.env.cr.savepoint():
                    r._fbi_lock()
                    if (r.state!='xac_nhan' or r.fbi_employee_status!='awaiting'
                        or not r.fbi_published_at or r.fbi_published_at>deadline
                        or r.fbi_employee_at or r.fbi_paid_by or r.fbi_paid_at
                        or not r.fbi_approved_by or not r.fbi_submitted_by
                        or not r.fbi_signed_document or not r.fbi_recipient_id
                        or r.nhan_vien_id.user_id!=r.fbi_recipient_id
                        or not r.fbi_recipient_id.active
                        or r.nhan_vien_id.dnu_workflow_role=='director'):
                        continue
                    r._fbi_require_matches()
                    r._fbi_store({'fbi_employee_status':'accepted','fbi_employee_by':False,
                                  'fbi_employee_at':fields.Datetime.now(),'fbi_payment_ref':False})
                    r._fbi_event('auto_accept','H? th?ng t? x?c nh?n sau 24 gi? kh?ng c? ph?n h?i; kh?ng ph?i ch? k? nh?n vi?n.')
            except Exception:
                logger.exception('DNU V12 auto receipt skipped payroll %s',r.id)
        return True

    def _fbi_feedback_events(self):
        self.ensure_one()
        if not self.fbi_feedback_log:return []
        try:
            rows=json.loads(self.fbi_feedback_log)
            if not isinstance(rows,list):raise ValueError()
            return rows
        except (ValueError,TypeError):
            raise ValidationError('Lịch sử đối chiếu bị lỗi. Không ghi đè lịch sử.')

    def _fbi_event(self, kind, message, document=''):
        self.ensure_one()
        rows=self._fbi_feedback_events()
        if len(rows)>=250:raise ValidationError('Lịch sử phiếu đã quá giới hạn. Cần lưu trữ và xử lý nghiệp vụ.')
        trial=self._fbi_coursework_cutoff()
        if trial:message='[ĐỒ ÁN – chốt thử đến '+str(trial)+'] '+str(message)
        item={'kind':kind,'text':str(message)[:2000],'user':self.env.user.name,
              'uid':self.env.uid,'at':str(fields.Datetime.now()),'round':self.fbi_review_round or 0,
              'recipient':self.fbi_recipient_id.id or 0}
        if document:item['document']=document
        rows.append(item)
        self._fbi_store({'fbi_feedback_log':json.dumps(rows,ensure_ascii=False)})

    def _fbi_document(self,signed_at):
        self.ensure_one()
        trial=self._fbi_coursework_cutoff()
        return json.dumps({'coursework_cutoff':str(trial or ''),'purpose':'Đồ án, không thanh toán thật' if trial else '',
            'employee':self.nhan_vien_id.ho_va_ten,'code':self.nhan_vien_id.ma_dinh_danh,
            'month':f'{self.nam}-{int(self.thang):02d}','signer':self.env.user.name,'signer_id':self.env.uid,
            'signed_at':str(signed_at),'digest':self.fbi_digest,'values':{k:money(self[k]) for k in sorted(AMOUNTS)}},ensure_ascii=False)

    def _fbi_clear_publication(self):
        return {'fbi_published_by':False,'fbi_published_at':False,'fbi_recipient_id':False,
                'fbi_employee_status':False,'fbi_employee_by':False,'fbi_employee_at':False,
                'fbi_signed_document':False}

    def action_fbi_publish(self):
        self._fbi_require('accountant');self._fbi_lock()
        for r in self:
            if r.state!='xac_nhan' or not r.fbi_approved_by or not r.fbi_submitted_by:
                raise ValidationError('Giám đốc phải ký xác nhận trước khi gửi nhân viên.')
            if r.fbi_published_at:raise ValidationError('Phiếu đã được gửi, không gửi lại để xóa phản hồi.')
            r._fbi_require_matches()
            recipient=r.nhan_vien_id.user_id
            if not recipient or not recipient.active or not recipient.has_group('base.group_user'):
                raise ValidationError('Nhân viên chưa có tài khoản nội bộ hoạt động.')
            if not r.fbi_signed_document:
                # Prior signed slips have stored signer; do not misattribute a reconstructed document to accountant.
                document=json.dumps({'employee':r.nhan_vien_id.ho_va_ten,'code':r.nhan_vien_id.ma_dinh_danh,
                    'month':f'{r.nam}-{int(r.thang):02d}','signer':r.fbi_approved_by.name,'signer_id':r.fbi_approved_by.id,
                    'signed_at':str(r.fbi_approved_at),'digest':r.fbi_digest,'values':{k:money(r[k]) for k in sorted(AMOUNTS)}},ensure_ascii=False)
            else:document=r.fbi_signed_document
            r._fbi_store({'fbi_published_by':self.env.uid,'fbi_published_at':fields.Datetime.now(),
                          'fbi_recipient_id':recipient.id,'fbi_employee_status':'awaiting',
                          'fbi_employee_by':False,'fbi_employee_at':False,'fbi_review_round':(r.fbi_review_round or 0)+1,
                          'fbi_signed_document':document})
            r._fbi_event('published','Phiếu đã ký được gửi đến tài khoản nhân viên.')
        return True

    def action_fbi_reply(self, message):
        self._fbi_require('accountant');self._fbi_lock()
        msg=(message or '').strip()
        if not msg or len(msg)>2000:raise ValidationError('Nhập nội dung trả lời từ 1 đến 2.000 ký tự.')
        for r in self:
            if r.state!='xac_nhan' or not r.fbi_published_at or r.fbi_employee_status!='disputed':
                raise ValidationError('Chỉ trả lời phiếu đang có thắc mắc.')
            r._fbi_event('reply',msg)
        return True

    def _fbi_employee_response(self, decision, message='', review_round=None):
        self.ensure_one()
        # The caller must first select this exact published record by owner; recheck after row lock.
        user=self.env.user
        if not user.has_group('base.group_user') or user.id==1:
            raise AccessError('Không có quyền đối chiếu phiếu này.')
        if self.nhan_vien_id.user_id.id!=user.id or self.fbi_recipient_id.id!=user.id:
            raise AccessError('Chỉ người nhận phiếu được xác nhận.')
        self._fbi_lock()
        if self.nhan_vien_id.user_id.id!=user.id or self.fbi_recipient_id.id!=user.id or not self.fbi_published_at or self.state!='xac_nhan':
            raise ValidationError('Phiếu không còn hiệu lực đối chiếu hoặc đã thanh toán.')
        if review_round!=self.fbi_review_round:
            raise ValidationError('Phiếu đã thay đổi phiên bản. Tải lại trước khi phản hồi.')
        if decision not in ('accept','dispute'):raise ValidationError('Phản hồi không hợp lệ.')
        msg=(message or '').strip()
        if decision=='dispute' and (not msg or len(msg)>2000):
            raise ValidationError('Vui lòng mô tả thắc mắc trong 1–2.000 ký tự.')
        if decision=='accept':
            if self.fbi_employee_status=='accepted':raise ValidationError('Bạn đã xác nhận phiếu này.')
            # Re-check signed inputs before accepting. Only the exact record obtained by owner-scoped controller is sudoed.
            self._fbi_require_matches()
            msg='Nhân viên đã đối chiếu và xác nhận phiếu lương đúng.'
        self._fbi_store({'fbi_employee_status':'accepted' if decision=='accept' else 'disputed',
                         'fbi_employee_by':user.id,'fbi_employee_at':fields.Datetime.now(),
                         'fbi_payment_ref':False})
        self._fbi_event(decision,msg)
        return True


    def action_fbi_submit(self):
        self._fbi_require('accountant');self._fbi_lock()
        for r in self:
            if r.state!='nhap':raise ValidationError('Chỉ trình phiếu nháp.')
            values,digest=r._fbi_snapshot(strict=True)
            if any(money(r[k])!=money(values[k]) for k in AMOUNTS):
                raise ValidationError('Số tiền đã thay đổi; bấm Tính lại và kiểm tra trước khi trình.')
            r._fbi_store({'state':'da_tinh','fbi_submitted_by':self.env.uid,'fbi_submitted_at':fields.Datetime.now(),
                         'fbi_digest':digest,'fbi_approved_by':False,'fbi_approved_at':False,'fbi_payment_ref':False,**r._fbi_clear_publication()})
            r._fbi_event('submitted','Kế toán đã lập và trình bảng lương cho Giám đốc.')
            r._fbi_log('Kế toán đã trình bảng lương cho Giám đốc.')
        return True

    def action_xac_nhan(self):
        self._fbi_require('director');self._fbi_lock()
        for r in self:
            if r.state!='da_tinh' or not r.fbi_submitted_by or r.fbi_submitted_by.id==self.env.uid:
                raise ValidationError('Phải có kế toán khác đã trình phiếu.')
            r._fbi_require_matches()
            signed_at=fields.Datetime.now()
            document=r._fbi_document(signed_at)
            r._fbi_store({'state':'xac_nhan','fbi_approved_by':self.env.uid,'fbi_approved_at':signed_at,'fbi_signed_document':document})
            r._fbi_event('signed','Giám đốc đã ký xác nhận nội bộ.',document=document)
            r._fbi_log('Giám đốc đã xác nhận bảng lương.')
        return True

    def action_fbi_return(self):
        self._fbi_require('director');self._fbi_lock()
        for r in self:
            if r.state not in ('da_tinh','xac_nhan') or not r.fbi_submitted_by or r.fbi_paid_by:
                raise ValidationError('Chỉ trả lại phiếu đã trình và chưa thanh toán theo quy trình mới.')
            if r.fbi_approved_by and r.fbi_approved_by.id!=self.env.uid:
                raise AccessError('Chỉ Giám đốc đã xác nhận mới được trả phiếu đã xác nhận.')
            r._fbi_event('returned','Giám đốc thu hồi/trả phiếu cho Kế toán; mọi xác nhận cũ hết hiệu lực.',document=r.fbi_signed_document or '')
            r._fbi_store({'state':'nhap','fbi_submitted_by':False,'fbi_submitted_at':False,
                         'fbi_approved_by':False,'fbi_approved_at':False,'fbi_digest':False,'fbi_payment_ref':False,**r._fbi_clear_publication()})
            r._fbi_log('Giám đốc trả phiếu cho Kế toán đối soát lại.')
        return True

    def action_da_thanh_toan(self):
        self._fbi_require('accountant');self._fbi_lock()
        for r in self:
            if r.state!='xac_nhan' or not r.fbi_approved_by or not r.fbi_submitted_by:
                raise ValidationError('Giám đốc chưa xác nhận theo quy trình mới.')
            if r.fbi_approved_by.id==self.env.uid:raise AccessError('Không tự xác nhận rồi phát lương.')
            if not r.fbi_published_at or r.fbi_employee_status!='accepted' or not r.fbi_recipient_id or not r._dnu_v12_valid_receipt() or r.nhan_vien_id.user_id!=r.fbi_recipient_id:
                raise ValidationError('Nhân viên chưa xác nhận phiếu đúng hoặc đang thắc mắc. Không ghi nhận chuyển khoản.')
            trial=r._fbi_coursework_cutoff()
            ref=(r.fbi_payment_ref or '').strip()
            if trial and not ref.startswith('DOAN-'):
                raise ValidationError('Phiếu đồ án: nhập mã mô phỏng bắt đầu bằng DOAN-, không dùng chứng từ ngân hàng.')
            if not ref:
                raise ValidationError('Nhập mã chứng từ thanh toán trước khi ghi nhận.')
            r._fbi_require_matches()
            r._fbi_store({'state':'da_thanh_toan','fbi_paid_by':self.env.uid,'fbi_paid_at':fields.Datetime.now()})
            r._fbi_event('paid','Kế toán ghi nhận chuyển khoản mô phỏng, không có giao dịch ngân hàng.' if trial else 'Kế toán đã ghi nhận khoản chuyển khoản thực tế.')
            r._fbi_log('Kế toán đã ghi nhận khoản lương thực tế đã thanh toán.')
        return True

    def action_huy(self):
        self._fbi_require('accountant');self._fbi_lock()
        if any(r.state!='nhap' for r in self):raise ValidationError('Chỉ hủy phiếu nháp.')
        self._fbi_store({'state':'huy'})
        return True

    def action_draft(self):
        self._fbi_require('accountant');self._fbi_lock()
        for r in self:
            # Existing calculated but never submitted slips can be re-reviewed.
            if r.state=='huy' or (r.state=='da_tinh' and not r.fbi_submitted_by):
                r._fbi_store({'state':'nhap'})
            elif r.state!='nhap':
                raise ValidationError('Phiếu đã trình cần Giám đốc trả lại; phiếu đã thanh toán không mở lại.')
        return True

    def action_in_phieu_luong(self):
        if any(r._fbi_coursework_cutoff() for r in self):
            raise ValidationError('Phiếu đồ án: in/lưu PDF tại giao diện FBI có nhãn đồ án.')
        return super().action_in_phieu_luong()

    def action_gui_email_phieu_luong(self):
        self._fbi_require('accountant')
        if any(r._fbi_coursework_cutoff() for r in self):
            raise ValidationError('Phiếu đồ án không được gửi email ra ngoài.')
        if any(r.state!='da_thanh_toan' for r in self):
            raise ValidationError('Chỉ gửi phiếu lương đã thanh toán.')
        return super().action_gui_email_phieu_luong()

    # DNU_PAYROLL_DISPUTE_WORKFLOW_V1
    def action_dnu_reopen_dispute(self, reason, expected_round, expected_at):
        """Invalidate a disputed signed slip, preserving its audit and publication history."""
        self.ensure_one()
        self._fbi_require('accountant')
        self._fbi_lock()
        msg=str(reason or '').strip()
        if not msg or len(msg)>2000:
            raise ValidationError('Nhập kết quả rà soát / lý do điều chỉnh từ 1 đến 2.000 ký tự.')
        if isinstance(expected_round,bool) or not isinstance(expected_round,int):
            raise ValidationError('Phiên bản phiếu không hợp lệ.')
        if self.state!='xac_nhan' or not self.fbi_published_at or self.fbi_employee_status!='disputed' or self.fbi_paid_by or self.fbi_paid_at:
            raise ValidationError('Chỉ mở lại phiếu đã gửi, đang có thắc mắc và chưa phát lương.')
        if self.fbi_review_round!=expected_round or str(self.fbi_employee_at or '')!=str(expected_at or ''):
            raise ValidationError('Nhân viên vừa thay đổi phản hồi. Tải lại phiếu trước khi rà soát.')
        if not self.fbi_approved_by or not self.fbi_submitted_by or not self.fbi_signed_document:
            raise ValidationError('Thiếu bằng chứng phiếu đã ký. Kiểm tra hồ sơ trước khi mở lại.')
        # The old signed values and feedback stay in audit. The next publication
        # must follow normal calculation, submission and Director signature.
        self._fbi_event('dispute_reopened',msg,document=self.fbi_signed_document)
        self._fbi_store({'state':'nhap','fbi_submitted_by':False,'fbi_submitted_at':False,
                         'fbi_approved_by':False,'fbi_approved_at':False,'fbi_digest':False,
                         'fbi_payment_ref':False,**self._fbi_clear_publication()})
        self._fbi_log('Kế toán đã mở lại phiếu đang thắc mắc; chữ ký và xác nhận cũ hết hiệu lực.')
        self.action_tinh_luong()
        self.action_fbi_submit()
        return True

class PreparedPayroll(models.TransientModel):
    _name='fbi.payroll.prepare'
    _description='Lập lương theo dữ liệu xác nhận'
    thang=fields.Selection([(str(i),'Tháng '+str(i)) for i in range(1,13)],required=True,default=lambda s:str(today_vn().month))
    nam=fields.Integer(required=True,default=lambda s:today_vn().year)
    def action_prepare(self):
        self.ensure_one()
        return self.env['bang_luong'].action_sinh_bang_luong_thang(self.thang,self.nam)
# DNU_DIRECTOR_EXCLUDE_SALARY_V2

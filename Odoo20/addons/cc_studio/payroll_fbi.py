import json
import hashlib
import math
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

from odoo import api, fields, models, http
from odoo.http import request
from odoo.exceptions import AccessError, UserError, ValidationError

MOD = 'cham_cong_tinh_luong.'
FINAL = ('xac_nhan', 'da_thanh_toan')
APPROVED_ATT = ('xac_nhan', 'chot_cong')
LEAVE = ('nghi', 'nghi_co_phep', 'nghi_khong_phep')


def today():
    return (fields.Datetime.now() + timedelta(hours=7)).date()


def period(month, year):
    m, y = int(month), int(year)
    if not 1900 <= y <= 2100 or not 1 <= m <= 12:
        raise UserError('Kỳ lương không hợp lệ.')
    start = date(y, m, 1)
    end = (start + timedelta(days=32)).replace(day=1)
    return start, end


def roles(env):
    user = env.user
    internal = user.has_group('base.group_user')
    admin = internal and user.has_group(MOD+'group_cham_cong_quan_tri')
    accountant = internal and user.has_group(MOD+'group_cham_cong_ke_toan')
    return admin, accountant


def require_process(env, approval=False):
    admin, accountant = roles(env)
    if not (admin if approval else (admin or accountant)):
        raise AccessError('Cần quyền Quản trị duyệt lương.' if approval else 'Chỉ Kế toán hoặc Quản trị được xử lý lương.')


def lock_employees(env, ids):
    ids = sorted(set(int(i) for i in ids if i))
    if ids:
        env.cr.execute('SELECT id FROM nhan_vien WHERE id IN %s ORDER BY id FOR UPDATE', [tuple(ids)])


def month_domain(employee_id, start, end):
    return [('nhan_vien_id', '=', employee_id), ('ngay_cham_cong', '>=', start), ('ngay_cham_cong', '<', end)]


def sha(data):
    return hashlib.sha256(json.dumps(data, default=str, ensure_ascii=True, sort_keys=True).encode('utf8')).hexdigest()


class FbiBangLuong(models.Model):
    _inherit = 'bang_luong'

    fbi_source_sig = fields.Char(copy=False, readonly=True)
    fbi_prepared_by = fields.Many2one('res.users', readonly=True, copy=False)
    fbi_prepared_at = fields.Datetime(readonly=True, copy=False)
    fbi_approved_by = fields.Many2one('res.users', readonly=True, copy=False)
    fbi_approved_at = fields.Datetime(readonly=True, copy=False)
    fbi_paid_by = fields.Many2one('res.users', readonly=True, copy=False)
    fbi_paid_at = fields.Datetime(readonly=True, copy=False)
    fbi_payment_ref = fields.Char(readonly=True, copy=False)
    fbi_review_note = fields.Text(readonly=True, copy=False)
    fbi_locked = fields.Boolean(readonly=True, copy=False, default=False)

    def _get_active_salary_config(self):
        # Historical payroll uses its period, not the date the record was created.
        self.ensure_one()
        if not (self.thang and self.nam and self.nhan_vien_id):
            return self.env['cau_hinh_luong']
        start, end = period(self.thang, self.nam)
        cutoff = min(end-timedelta(days=1), today())
        return self.env['cau_hinh_luong'].search([
            ('nhan_vien_id','=',self.nhan_vien_id.id),
            ('trang_thai','=','dang_ap_dung'),
            ('ngay_bat_dau','<=',cutoff),
            '|',('ngay_ket_thuc','=',False),('ngay_ket_thuc','>=',cutoff),
        ], order='ngay_bat_dau desc, id desc', limit=1)

    def _get_payroll_values(self, require_config=False, prefetched_data=None):
        vals = super()._get_payroll_values(require_config=require_config, prefetched_data=prefetched_data)
        vals.setdefault('thuc_linh', 0.0)
        # Legacy computed draft should also never subtract disciplinary fines.
        if vals.get('tong_luong') is not None:
            vals['thuc_linh'] = round(vals.get('tong_luong', 0) - vals.get('tong_khau_tru', 0), 2)
            vals['cong_thuc_tinh_luong'] = (vals.get('cong_thuc_tinh_luong') or '').replace(' - Kỷ luật','')
            if vals.get('tong_ky_luat'):
                vals['canh_bao'] = (vals.get('canh_bao') or '') + ' Không tự trừ kỷ luật vào lương.'
        return vals

    @api.model
    def _fbi_employees(self, start, end):
        # Include active employees and anyone with attendance or an existing payslip in the period.
        # No sudo over employee or salary data.
        C = self.env['cham_cong']
        A = C.search([('ngay_cham_cong','>=',start),('ngay_cham_cong','<',end),('state','!=','huy')]).mapped('nhan_vien_id')
        B = self.search([('thang','=',str(start.month)),('nam','=',start.year)]).mapped('nhan_vien_id')
        return self.env['nhan_vien'].search([
            '|',('trang_thai_lam_viec','in',['dang_lam_viec','tam_nghi']),('id','in',(A|B).ids),
            '|',('ngay_vao_lam','=',False),('ngay_vao_lam','<',end),
        ], order='ho_va_ten,id')

    @api.model
    def _fbi_inspect(self, emp, start, end):
        C = self.env['cham_cong']
        cut = min(end-timedelta(days=1), today())
        begin = max(start, emp.ngay_vao_lam or start)
        all_rows = C.search(month_domain(emp.id,start,end)+[('state','!=','huy')],order='ngay_cham_cong,id')
        good = all_rows.filtered(lambda a:a.state in APPROVED_ATT)
        pending = all_rows.filtered(lambda a:a.state not in APPROVED_ATT)
        problems = []
        if cut < start: problems.append('Kỳ lương trong tương lai.')
        cfgs = self.env['cau_hinh_luong'].search([
            ('nhan_vien_id','=',emp.id),('trang_thai','=','dang_ap_dung'),
            ('ngay_bat_dau','<=',cut),
            '|',('ngay_ket_thuc','=',False),('ngay_ket_thuc','>=',begin),
        ],order='ngay_bat_dau,id')
        cfg = cfgs if len(cfgs)==1 else self.env['cau_hinh_luong']
        if not cfg or cfg.ngay_bat_dau > begin or (cfg.ngay_ket_thuc and cfg.ngay_ket_thuc < cut):
            problems.append('Thiếu cấu hình lương phủ đủ kỳ hoặc có thay đổi mức lương giữa kỳ.')
            cfg = self.env['cau_hinh_luong']
        elif not (cfg.luong_co_ban > 0 and cfg.so_ngay_cong_chuan > 0 and cfg.so_gio_cong_chuan > 0):
            problems.append('Kiểm tra lương cơ bản và công chuẩn.')
        if not good: problems.append('Chưa có bản ghi công đã xác nhận.')
        if pending: problems.append('%s bản ghi công chưa xác nhận.' % len(pending))
        # cc.studio has no generic ACL; narrow elevation to a verified employee and period.
        plan = self.env['cc.studio.schedule'].sudo().search([
            ('employee','=',emp.id),('day','>=',begin),('day','<=',cut)])
        tickets = self.env['cc.studio.proposal'].sudo().search([
            ('employee','=',emp.id),('day','>=',start),('day','<',end),
            ('state','=','Chờ duyệt')])
        if tickets: problems.append('%s đơn bổ sung/nghỉ phép đang chờ.' % len(tickets))
        keys = {(a.ngay_cham_cong,a.ca_lam_viec) for a in good}
        missing = [s for s in plan if (s.day,s.shift) not in keys]
        if missing: problems.append('%s ca đã phân chưa có công xác nhận.' % len(missing))
        credits = defaultdict(float)
        paid_leave = 0.0
        leave_days=set()
        hours = overtime = 0.0
        special = False
        for a in good:
            if a.ngay_cham_cong < begin or a.ngay_cham_cong > cut:
                problems.append('Có bản ghi ngoài ngày làm việc hợp lệ.')
            if a.trang_thai in LEAVE:
                leave_days.add(a.ngay_cham_cong)
                if a.trang_thai=='nghi_co_phep':
                    if a.loai_cong=='cong_phep':
                        credits[a.ngay_cham_cong] += 1
                        paid_leave += 1
                    elif a.loai_cong!='cong_khong_luong':
                        problems.append('Cần phân loại nghỉ có phép hưởng lương/không lương.')
                elif a.trang_thai=='nghi' and a.loai_cong=='cong_phep':
                    credits[a.ngay_cham_cong] += 1
                    paid_leave += 1
                continue
            if a.trang_thai=='thieu_cong' or not (a.gio_vao and a.gio_ra and a.gio_ra>a.gio_vao):
                problems.append('Có ca thiếu giờ vào/ra.')
                continue
            if a.loai_cong=='cong_khong_luong' or a.loai_cong=='cong_phep':
                problems.append('Có ca làm việc phân loại công không phù hợp.')
                continue
            hours += a.so_gio_lam
            if a.loai_cong=='cong_tang_ca' or a.trang_thai=='tang_ca':
                overtime += a.so_gio_lam
                special=True
            else:
                credits[a.ngay_cham_cong] += a.so_ngay_cong
                overtime += a.so_gio_tang_ca
            if a.ca_lam_viec=='toi' or a.so_gio_tang_ca>0:
                special=True
        if any(v>1.001 for v in credits.values()):
            problems.append('Có ngày công bị cộng trùng (hơn 1 công/ngày).')
        days=round(sum(credits.values()),2)
        if cfg and days>cfg.so_ngay_cong_chuan+.001:
            problems.append('Công hưởng lương vượt công chuẩn; cần phân loại ngày làm thêm.')
        rewards=self.env['khen_thuong_ky_luat'].search([
            ('nhan_vien_id','=',emp.id),('ngay_ap_dung','>=',start),('ngay_ap_dung','<',end)])
        reward=sum(rewards.filtered(lambda r:r.loai_quyet_dinh=='khen_thuong').mapped('so_tien'))
        discipline=sum(rewards.filtered(lambda r:r.loai_quyet_dinh=='ky_luat').mapped('so_tien'))
        # Fingerprint precisely the inputs used for payroll. Recheck after human review.
        signature=sha({
            'employee':emp.id,'hire':emp.ngay_vao_lam,'start':start,'cut':cut,
            'config':[[cfg.id,cfg.write_date,cfg.luong_co_ban,cfg.so_ngay_cong_chuan,cfg.so_gio_cong_chuan,
                       cfg.tong_phu_cap,cfg.ty_le_bao_hiem,cfg.thue_tncn,cfg.khau_tru_khac]] if cfg else [],
            'att':[[a.id,a.ngay_cham_cong,a.ca_lam_viec,a.state,a.gio_vao,a.gio_ra,a.trang_thai,a.loai_cong,a.so_ngay_cong,a.so_gio_lam,a.so_gio_tang_ca] for a in all_rows],
            'plan':sorted((s.id,s.day,s.shift) for s in plan),
            'pending':sorted(tickets.ids),
            'rewards':sorted((r.id,r.ngay_ap_dung,r.loai_quyet_dinh,r.so_tien) for r in rewards),
        })
        return dict(cfg=cfg,days=days,paid_leave=paid_leave,leave_count=len(leave_days),hours=round(hours,2),ot=round(overtime,2),
                    count=len(good),pending=len(pending),missing=len(missing),tickets=len(tickets),
                    reward=reward,discipline=discipline,special=special,sig=signature,no_schedule=not bool(plan),
                    issues=list(dict.fromkeys(problems)))

    def _fbi_values(self, data, verified_extra=None):
        self.ensure_one()
        cfg=data['cfg']
        days=data['days']
        wage=round(cfg.luong_co_ban/cfg.so_ngay_cong_chuan*days,2)
        rate=round(cfg.luong_co_ban/cfg.so_ngay_cong_chuan/cfg.so_gio_cong_chuan,2)
        # Preview only. Review must supply the real overtime/night amount when applicable.
        extra=round(data['ot']*rate*self.he_so_tang_ca,2) if verified_extra is None else round(verified_extra,2)
        insurance=round(cfg.luong_co_ban*cfg.ty_le_bao_hiem/100,2)
        tax=round(cfg.thue_tncn,2)
        other=round(cfg.khau_tru_khac,2)
        deduct=round(insurance+tax+other,2)
        gross=round(wage+cfg.tong_phu_cap+extra+data['reward'],2)
        net=round(gross-deduct,2)
        warning='Đã tính từ công được xác nhận; bảo hiểm, thuế và phụ cấp theo cấu hình, cần kế toán đối soát.'
        if data['special'] and verified_extra is None:warning+=' Tiền làm thêm/ban đêm chỉ tạm tính.'
        if data['discipline']:warning+=' Không tự trừ tiền kỷ luật vào lương.'
        return dict(so_ngay_di_lam=round(days-data['paid_leave'],2),tong_ngay_cong=days,tong_gio_lam=data['hours'],
          tong_gio_tang_ca=data['ot'],so_ngay_nghi=data['leave_count'],luong_co_ban=cfg.luong_co_ban,
          luong_theo_cong=wage,don_gia_gio=rate,tien_tang_ca=extra,tong_phu_cap=cfg.tong_phu_cap,
          phu_cap_an_trua=cfg.phu_cap_an_trua,phu_cap_xang_xe=cfg.phu_cap_xang_xe,
          phu_cap_trach_nhiem=cfg.phu_cap_trach_nhiem,phu_cap_khac=cfg.phu_cap_khac,tong_khen_thuong=data['reward'],
          tong_ky_luat=data['discipline'],tien_bao_hiem=insurance,thue_tncn=tax,khau_tru_khac=other,
          tong_khau_tru=deduct,tong_luong=gross,thuc_linh=net,canh_bao=warning,
          cong_thuc_tinh_luong='Lương theo công = lương cơ bản / công chuẩn × công hưởng lương (gồm phép có lương).\nTổng = lương theo công + phụ cấp + làm thêm/ban đêm + thưởng.\nThực lĩnh = tổng - bảo hiểm - thuế - khoản khấu trừ hợp lệ.')

    def _fbi_prepare_one(self, emp, start, end):
        require_process(self.env)
        lock_employees(self.env,[emp.id])
        record=self.search([('nhan_vien_id','=',emp.id),('thang','=',str(start.month)),('nam','=',start.year)],limit=1)
        if record and (record.state not in ('nhap','da_tinh') or record.fbi_locked):
            raise UserError('Bảng lương đã duyệt, đã trả hoặc đã hủy; không tính lại.')
        if start > today():
            raise UserError('Chưa đến kỳ lương, không sinh bảng lương tương lai.')
        data=self._fbi_inspect(emp,start,end)
        if not record:
            record=self.create({'nhan_vien_id':emp.id,'thang':str(start.month),'nam':start.year,'state':'nhap'})
        # Flush inherited computed fields before storing our reconciled draft.
        record.flush_recordset()
        if data['issues']:
            # Create a real draft without treating scheduled/unknown attendance as earned wages.
            # No approval signature, no calculated payable amount, no notification.
            cfg=data['cfg']
            vals={key:0.0 for key in (
                'luong_theo_cong','don_gia_gio','tien_tang_ca','tong_khen_thuong','tong_ky_luat',
                'tien_bao_hiem','thue_tncn','khau_tru_khac','tong_khau_tru','tong_luong','thuc_linh')}
            for key in ('luong_co_ban','tong_phu_cap','phu_cap_an_trua','phu_cap_xang_xe','phu_cap_trach_nhiem','phu_cap_khac'):
                vals[key]=cfg[key] if cfg else 0.0
            vals.update(state='nhap',fbi_source_sig=False,fbi_prepared_by=self.env.uid,
                fbi_prepared_at=fields.Datetime.now(),fbi_review_note=False,
                so_ngay_di_lam=round(data['days']-data['paid_leave'],2),
                tong_ngay_cong=data['days'],tong_gio_lam=data['hours'],
                tong_gio_tang_ca=data['ot'],so_ngay_nghi=data['leave_count'],
                canh_bao='NHÁP - CHƯA TÍNH TIỀN PHẢI TRẢ. '+ ' '.join(data['issues']),
                cong_thuc_tinh_luong='Mức đủ công chỉ là dự kiến theo cấu hình. Chưa xác định tiền thực lĩnh. Cần đối soát công rồi tính lại.')
            super(FbiBangLuong,record).write(vals)
            return record
        vals=record._fbi_values(data)
        vals.update(state='da_tinh',fbi_source_sig=data['sig'],fbi_prepared_by=self.env.uid,
                    fbi_prepared_at=fields.Datetime.now(),fbi_review_note=False)
        super(FbiBangLuong,record).write(vals)
        return record

    def _fbi_approve(self, note, verified_extra):
        self.ensure_one()
        require_process(self.env,approval=True)
        lock_employees(self.env,[self.nhan_vien_id.id])
        if self.state!='da_tinh' or not self.fbi_source_sig:raise UserError('Hãy tính lại bằng màn hình FBI trước khi duyệt.')
        if self.fbi_prepared_by==self.env.user:raise UserError('Phải có người duyệt khác người lập bảng lương.')
        if self.nhan_vien_id.user_id==self.env.user:raise UserError('Không tự duyệt lương của mình.')
        start,end=period(self.thang,self.nam)
        if today()<end:raise UserError('Chỉ được chốt/duyệt sau khi kết thúc tháng. Tháng hiện tại chỉ tạm tính.')
        data=self._fbi_inspect(self.nhan_vien_id,start,end)
        if data['issues']:raise UserError(' '.join(data['issues']))
        if data['sig']!=self.fbi_source_sig:raise UserError('Dữ liệu công/cấu hình đã đổi. Kế toán cần tính lại trước khi duyệt.')
        note=str(note or '').strip()[:1000]
        if len(note)<8:raise UserError('Ghi rõ đã đối soát lịch làm việc, phụ cấp, thuế, bảo hiểm và làm thêm.')
        try: extra=float(verified_extra)
        except (ValueError,TypeError):raise UserError('Nhập tiền làm thêm/ban đêm đã đối soát (0 nếu không phát sinh).')
        if not math.isfinite(extra) or extra<0 or (data['special'] and extra<=0):
            raise UserError('Kiểm tra tiền làm thêm/ban đêm. Có phát sinh thì không để 0.')
        vals=self._fbi_values(data,extra)
        if vals['thuc_linh']<0:raise UserError('Thực lĩnh âm: cần kiểm tra khoản khấu trừ.')
        vals.update(state='xac_nhan',fbi_approved_by=self.env.uid,fbi_approved_at=fields.Datetime.now(),
                    fbi_review_note=note,fbi_locked=True)
        super(FbiBangLuong,self).write(vals)

    def _fbi_paid(self, ref):
        self.ensure_one()
        require_process(self.env)
        lock_employees(self.env,[self.nhan_vien_id.id])
        if self.state!='xac_nhan' or not self.fbi_locked:raise UserError('Chỉ ghi nhận thanh toán bảng lương FBI đã duyệt/chốt.')
        ref=str(ref or '').strip()[:150]
        if not ref:raise UserError('Nhập số chứng từ hoặc mã giao dịch thực tế.')
        super(FbiBangLuong,self).write({'state':'da_thanh_toan','fbi_payment_ref':ref,
            'fbi_paid_by':self.env.uid,'fbi_paid_at':fields.Datetime.now()})

    @api.model
    def action_sinh_bang_luong_thang(self, thang, nam, nhan_vien_ids=None):
        require_process(self.env)
        start,end=period(thang,nam)
        employees=self._fbi_employees(start,end)
        if nhan_vien_ids is not None:employees=employees.filtered(lambda e:e.id in nhan_vien_ids)
        count=0; drafts=0; details=[]; skipped=[]
        for emp in employees:
            try:
                with self.env.cr.savepoint():
                    sheet=self._fbi_prepare_one(emp,start,end)
                    is_draft=sheet.state=='nhap'
                    warning=sheet.canh_bao
                if is_draft:
                    drafts+=1
                    details.append('%s: %s'%(emp.ho_va_ten,warning))
                else:
                    count+=1
            except UserError as exc:skipped.append('%s: %s'%(emp.ho_va_ten,str(exc)))
        return {'type':'ir.actions.client','tag':'display_notification','params':{
            'title':'FBI - Sinh bảng lương','message':'Đã lập/cập nhật %s bảng lương: %s đã tính, %s nháp chờ đủ công; bỏ qua %s. Nháp chưa được thanh toán.'%(count+drafts,count,drafts,len(skipped)),
            'type':'success' if count+drafts else 'warning','sticky':True},'details':skipped+details,'count':count,'drafts':drafts}

    def action_tinh_luong(self):
        for record in self:
            start,end=period(record.thang,record.nam)
            self._fbi_prepare_one(record.nhan_vien_id,start,end)
        return True

    def action_tinh_lai_luong(self):
        return self.action_tinh_luong()

    def action_xac_nhan(self):
        raise UserError('Duyệt và chốt công trên màn hình Bảng lương FBI để đối soát đầy đủ.')

    def action_da_thanh_toan(self):
        raise UserError('Ghi nhận thanh toán bằng Bảng lương FBI và nhập số chứng từ.')

    def cron_auto_calculate_payroll(self):
        # No silent recomputation of financial records by the legacy scheduled task.
        return True

    def _send_salary_notification(self):
        # Drafts and payments in this workflow never automatically send sensitive salary data.
        legacy=self.filtered(lambda r:not r.fbi_prepared_by)
        if legacy:
            return super(FbiBangLuong,legacy)._send_salary_notification()
        return True

    @api.model_create_multi
    def create(self, vals_list):
        if any(v.get('state','nhap')!='nhap' or any(k.startswith('fbi_') for k in v) for v in vals_list):
            raise AccessError('Tạo bảng lương ở trạng thái Nháp qua nghiệp vụ FBI.')
        return super().create(vals_list)

    def write(self, vals):
        if any(k.startswith('fbi_') for k in vals):raise AccessError('Không được sửa nhật ký/khóa lương trực tiếp.')
        if 'state' in vals and any(r.state!=vals['state'] for r in self):
            if vals['state'] not in ('nhap','huy') or any(r.state in FINAL or r.fbi_locked for r in self):
                raise AccessError('Thực hiện chuyển trạng thái qua màn hình Bảng lương FBI.')
        protected={'nhan_vien_id','thang','nam','ngay_tao','ngay_tao_bang_luong','he_so_tang_ca','state','ghi_chu',
          'so_ngay_di_lam','tong_ngay_cong','tong_gio_lam','tong_gio_tang_ca','so_ngay_nghi','luong_co_ban',
          'luong_theo_cong','luong_theo_ngay_cong','don_gia_gio','tien_tang_ca','tong_phu_cap','phu_cap_an_trua',
          'phu_cap_xang_xe','phu_cap_trach_nhiem','phu_cap_khac','tong_khen_thuong','tong_ky_luat','tien_bao_hiem',
          'thue_tncn','khau_tru_khac','tong_khau_tru','tong_luong','thuc_linh','cong_thuc_tinh_luong','canh_bao'}
        if protected.intersection(vals) and any(r.state in FINAL or r.fbi_locked for r in self):
            raise AccessError('Bảng lương đã duyệt/trả không được chỉnh sửa.')
        return super().write(vals)

    def unlink(self):
        if any(r.state in FINAL or r.fbi_locked for r in self):raise AccessError('Không xóa bảng lương đã duyệt/trả.')
        return super().unlink()


class FbiChamCong(models.Model):
    _inherit='cham_cong'

    def _fbi_check_closed(self, pairs):
        pairs={(int(e),fields.Date.to_date(d)) for e,d in pairs if e and d}
        lock_employees(self.env,[e for e,d in pairs])
        # Elevated existence check only; no salary value or identity is returned.
        B=self.env['bang_luong'].sudo()
        for e,d in pairs:
            if B.search_count([('nhan_vien_id','=',e),('thang','=',str(d.month)),('nam','=',d.year),('fbi_locked','=',True)],limit=1):
                raise UserError('Kỳ công này đã chốt theo bảng lương. Liên hệ kế toán để xử lý điều chỉnh.')

    @api.model_create_multi
    def create(self, vals_list):
        defaults=self.default_get(['nhan_vien_id','ngay_cham_cong'])
        self._fbi_check_closed([(v.get('nhan_vien_id',defaults.get('nhan_vien_id')),v.get('ngay_cham_cong',defaults.get('ngay_cham_cong'))) for v in vals_list])
        return super().create(vals_list)

    def write(self, vals):
        relevant={'nhan_vien_id','ngay_cham_cong','ca_lam_viec','gio_vao','gio_ra','gio_vao_float','gio_ra_float',
                  'loai_cong','trang_thai','state','auto_update_status','so_ngay_cong','so_gio_lam','so_gio_tang_ca'}
        if relevant.intersection(vals):
            pairs=[(r.nhan_vien_id.id,r.ngay_cham_cong) for r in self]+[(vals.get('nhan_vien_id',r.nhan_vien_id.id),vals.get('ngay_cham_cong',r.ngay_cham_cong)) for r in self]
            self._fbi_check_closed(pairs)
        return super().write(vals)

    def unlink(self):
        self._fbi_check_closed([(r.nhan_vien_id.id,r.ngay_cham_cong) for r in self])
        return super().unlink()


def reply(value):
    return request.make_response(json.dumps(value,ensure_ascii=False,default=str),
      headers=[('Content-Type','application/json; charset=utf-8'),('Cache-Control','no-store')])


def row(emp, sheet, status=None):
    info=dict(id=emp.id,name=emp.ho_va_ten,code=emp.ma_dinh_danh,team=emp.phong_ban_id.ten_don_vi or 'Chưa phân phòng',
              state=sheet.state if sheet else 'none',sheet=sheet.id if sheet else 0,
              days=sheet.tong_ngay_cong if sheet else 0, hours=sheet.tong_gio_lam if sheet else 0,
              ot=sheet.tong_gio_tang_ca if sheet else 0,
              base=sheet.luong_co_ban if sheet else 0,wage=sheet.luong_theo_cong if sheet else 0,
              allowance=sheet.tong_phu_cap if sheet else 0,extra=sheet.tien_tang_ca if sheet else 0,
              reward=sheet.tong_khen_thuong if sheet else 0,insurance=sheet.tien_bao_hiem if sheet else 0,
              tax=sheet.thue_tncn if sheet else 0,other=sheet.khau_tru_khac if sheet else 0,
              deduct=sheet.tong_khau_tru if sheet else 0,gross=sheet.tong_luong if sheet else 0,
              net=sheet.thuc_linh if sheet else 0,prepared=sheet.fbi_prepared_by.name if sheet else '',
              approved=sheet.fbi_approved_by.name if sheet else '',ref=sheet.fbi_payment_ref if sheet else '',
              locked=bool(sheet and sheet.fbi_locked))
    if status:
        cfg=status['cfg']
        info.update(planned_gross=round(cfg.luong_co_ban+cfg.tong_phu_cap,2) if cfg else None,
                    planned_base=cfg.luong_co_ban if cfg else None,
                    planned_allowance=cfg.tong_phu_cap if cfg else None,
                    issues=status['issues'],current_days=status['days'],count=status['count'],pending=status['pending'],
                    missing=status['missing'],tickets=status['tickets'],special=status['special'],
                    config=bool(status['cfg']),no_schedule=status['no_schedule'],fresh=bool(sheet and status['sig']==sheet.fbi_source_sig))
    return info


class FbiPayrollController(http.Controller):
    @http.route('/cham-cong/payroll',type='http',auth='user',methods=['GET'])
    def page(self, **kw):
        if not request.env.user.has_group('base.group_user'):raise AccessError('Chỉ dành cho tài khoản nội bộ.')
        html=Path(__file__).with_name('payroll_fbi.html').read_text(encoding='utf-8')
        return request.make_response(html.replace('FBI_CSRF_TOKEN',request.csrf_token()),
            headers=[('Content-Type','text/html; charset=utf-8'),('Cache-Control','no-store'),('X-Frame-Options','SAMEORIGIN')])

    @http.route('/cham-cong/payroll/api',type='http',auth='user',methods=['POST'],csrf=True)
    def action(self, **p):
        try:
            with request.env.cr.savepoint():
                return reply(self._handle(p))
        except (UserError,ValueError,TypeError,OverflowError) as exc:
            return reply({'error':str(exc)})

    def _handle(self,p):
        env=request.env
        if not env.user.has_group('base.group_user'):raise AccessError('Không có quyền.')
        admin,accountant=roles(env)
        manager=admin or accountant
        start,end=period(p.get('month',today().month),p.get('year',today().year))
        B=env['bang_luong']
        dom=[('thang','=',str(start.month)),('nam','=',start.year)]
        op=p.get('op','load')
        if op=='load':
            if not manager:dom += [('nhan_vien_id.user_id','=',env.uid),('state','in',list(FINAL))]
            sheets=B.search(dom)
            by={r.nhan_vien_id.id:r for r in sheets}
            employees=B._fbi_employees(start,end) if manager else sheets.mapped('nhan_vien_id')
            result=[]
            for emp in employees:
                sheet=by.get(emp.id)
                status=B._fbi_inspect(emp,start,end) if manager and not (sheet and sheet.state in FINAL) else None
                result.append(row(emp,sheet,status))
            links={}
            if manager:
                for key,xid in [('config','action_cau_hinh_luong'),('attendance','action_cham_cong')]:
                    a=env.ref(MOD+xid,raise_if_not_found=False)
                    if a:links[key]='/odoo/action-'+str(a.id)
            can_clock=admin or env.user.has_group(MOD+'group_cham_cong_nhan_su') or env.user.has_group(MOD+'group_cham_cong_self_service')
            return dict(rows=result,manager=manager,admin=admin,name=env.user.name,closed=today()>=end,
                        year=start.year,month=start.month,links=links,can_clock=can_clock)
        require_process(env)
        if op=='calculate_all':
            result=B.action_sinh_bang_luong_thang(str(start.month),start.year)
            return dict(message=result['params']['message'],details=result['details'])
        if op=='calculate':
            emp_id=int(p['employee'])
            emp=B._fbi_employees(start,end).filtered(lambda e:e.id==emp_id)
            if len(emp)!=1:raise UserError('Nhân viên không thuộc kỳ lương.')
            prepared=B._fbi_prepare_one(emp,start,end)
            return dict(message='Đã lập nháp. Chờ đối soát công trước khi tính tiền phải trả.' if prepared.state=='nhap' else 'Đã tính lương dự thảo.')
        sheet=B.search(dom+[('id','=',int(p.get('sheet',0)))],limit=1)
        if not sheet:raise UserError('Không tìm thấy bảng lương trong kỳ.')
        if op=='approve':
            sheet._fbi_approve(p.get('note'),p.get('extra'))
            return dict(message='Đã duyệt lương và khóa công.')
        if op=='paid':
            sheet._fbi_paid(p.get('ref'))
            return dict(message='Đã ghi nhận thanh toán.')
        raise UserError('Thao tác không hợp lệ.')

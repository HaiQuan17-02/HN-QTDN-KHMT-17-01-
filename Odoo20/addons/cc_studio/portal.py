import json
from datetime import datetime, timedelta, date
from pathlib import Path
from odoo import fields, models, http, release
from odoo.http import request
from odoo.exceptions import UserError, AccessError

TZ = timedelta(hours=7)
SHIFTS = ['hanh_chinh','sang','chieu','toi']
MOD = 'cham_cong_tinh_luong.'

class Schedule(models.Model):
    _name = 'cc.studio.schedule'
    _description = 'Lịch phân ca'
    employee = fields.Many2one('nhan_vien', required=True, ondelete='cascade')
    day = fields.Date(required=True)
    shift = fields.Char(required=True)
    planner = fields.Many2one('res.users', required=True)

class Proposal(models.Model):
    # No generic CRUD access. The controller restricts each operation by owner and role.
    _name = 'cc.studio.proposal'
    _description = 'Đơn chấm công'
    employee = fields.Many2one('nhan_vien', required=True, ondelete='restrict')
    day = fields.Date(required=True)
    shift = fields.Char(required=True)
    kind = fields.Char(required=True)
    reason = fields.Text(required=True)
    author = fields.Many2one('res.users', required=True)
    reviewer = fields.Many2one('res.users')
    state = fields.Char(default='Chờ duyệt')
    start = fields.Datetime()
    end = fields.Datetime()

def reply(data):
    return request.make_response(json.dumps(data,ensure_ascii=False),
        headers=[('Content-Type','application/json; charset=utf-8'),('Cache-Control','no-store')])

def require(ok, msg='Bạn không có quyền thực hiện thao tác này.'):
    if not ok:
        raise UserError(msg)

def clock(dt):
    return (dt+TZ).strftime('%H:%M') if dt else ''

class Studio(http.Controller):
    @http.route('/cham-cong',type='http',auth='user',methods=['GET'])
    def home(self, **kw):
        if not request.env.user.has_group('base.group_user'):
            raise AccessError('Chỉ dành cho người dùng nội bộ.')
        html=Path(__file__).with_name('app.html').read_text(encoding='utf8')
        return request.make_response(html.replace('TOKEN_HERE',request.csrf_token()),
            headers=[('Content-Type','text/html; charset=utf-8'),('Cache-Control','no-store'),('X-Frame-Options','SAMEORIGIN')])

    @http.route('/cham-cong/api',type='http',auth='user',methods=['POST'],csrf=True)
    def api(self, **p):
        # NHIP_AI_ONLY_V3
        if p.get('op') in ('in', 'out'):
            return reply({'error': 'Vui lòng chấm công bằng AI hoặc gửi đơn bổ sung công.'})
        try:
            with request.env.cr.savepoint():
                return reply(self._handle(p))
        except UserError as exc:
            return reply({'error':str(exc)})
        except (ValueError,KeyError,TypeError,OverflowError):
            return reply({'error':'Kiểm tra lại ngày, ca làm và giờ vào ra.'})

    def _handle(self,p):
        # DNU_ORG_WORKFLOW_V1
        from odoo.addons.dnu_org_workflow.models.policy import dispatch as _dnu_dispatch
        _dnu_reply = _dnu_dispatch(request.env, p)
        if _dnu_reply is not None:
            return _dnu_reply
        env=request.env
        u=env.user
        # FBI_DIRECTOR_SCOPE_V1
        director=u.has_group('fbi_payroll_approval.group_fbi_payroll_director')
        is_department_head = u.has_group(
            MOD + 'group_cham_cong_truong_phong'
        )

        my_employee = env['nhan_vien'].sudo().search(
            [('user_id', '=', u.id)], limit=1
        )

        managed_departments = env['don_vi'].sudo().search([
            ('truong_phong_id.user_id', '=', u.id)
        ])
        manager=u.has_group('base.group_system') or u.has_group(MOD+'group_cham_cong_nhan_su') or u.has_group(MOD+'group_cham_cong_quan_tri')
        require(u.has_group('base.group_user') and (manager or director or u.has_group(MOD+'group_cham_cong_self_service')),
                'Cần cấp nhóm Chấm công/Lương – Self-service hoặc Nhân sự cho tài khoản.')
        now=fields.Datetime.now()
        today=(now+TZ).date()
        day=date.fromisoformat(p.get('day') or str(today))
        
        if manager or director:
            empdom = []
        elif is_department_head:
            empdom = [
                '|',
                ('user_id', '=', u.id),
                ('phong_ban_id', 'in', managed_departments.ids)
            ]
        else:
            empdom = [('user_id', '=', u.id)]

        # NHIP_DEPARTMENT_SCOPE_V1
        op = p.get('op', 'load')
        Employee = env['nhan_vien']

        if director and op != 'load':
            require(op in ('approve','reject'),
                    'Giam doc chi giam sat va duyet don.')

        if director:
            scoped_domain = []
            if 'company_id' in Employee._fields:
                scoped_domain.append(('company_id','in',env.companies.ids + [False]))
            employees = Employee.sudo().search(scoped_domain,order='ho_va_ten')
        elif is_department_head and not manager:
            if op in ('load', 'plan', 'clear', 'approve', 'reject'):
                scoped_domain = list(empdom)

                if 'company_id' in Employee._fields:
                    scoped_domain.append((
                        'company_id', 'in',
                        env.companies.ids + [False]
                    ))

                employees = Employee.sudo().search(
                    scoped_domain,
                    order='ho_va_ten'
                )
            else:
                employees = Employee.search(
                    [('user_id', '=', u.id)],
                    order='ho_va_ten'
                )
        else:
            employees = Employee.search(
                empdom,
                order='ho_va_ten'
            )

        if is_department_head and not manager and op == 'load':
            print(
                'NHIP_SCOPE: PHONG_QUAN_LY=%s NHAN_VIEN=%s' %
                (len(managed_departments), len(employees)),
                flush=True
            )
        C=env['cham_cong'].with_context(tz='Asia/Ho_Chi_Minh')
        if is_department_head and not manager and op == 'load':
            C = C.sudo()

        if director and op=='load':
            C=C.sudo()
        P=env['cc.studio.proposal'].sudo()
        S=env['cc.studio.schedule'].sudo()
        op=p.get('op','load')

        # FBI_APPROVAL_LEVEL_V4
        hr = u.has_group(MOD+'group_cham_cong_nhan_su')

        head_ids = set(
            env['don_vi'].sudo().search([
                ('truong_phong_id','!=',False)
            ]).mapped('truong_phong_id').ids
        )

        waiting = [
            'Chờ duyệt',
            'Chờ nhân sự duyệt',
            'Chờ Giám đốc duyệt'
        ]

        def is_head(t):
            return t.employee.id in head_ids

        def can_review(t):
            if not t or t.author.id == u.id:
                return False
            if t.employee.user_id.id == u.id:
                return False
            if director:
                return (
                    is_head(t)
                    and t.state == 'Chờ Giám đốc duyệt'
                    and t.reviewer.id != u.id
                )
            if is_head(t):
                return hr and t.state in (
                    'Chờ duyệt',
                    'Chờ nhân sự duyệt'
                )
            return (
                is_department_head
                and t.employee.phong_ban_id.id
                    in managed_departments.ids
                and t.state == 'Chờ duyệt'
            )

        def visible_ticket(t):
            if director:
                return is_head(t) and (
                    t.state == 'Chờ Giám đốc duyệt'
                    or (
                        t.state in ('Đã duyệt','Từ chối')
                        and t.reviewer.has_group(
                            'fbi_payroll_approval.group_fbi_payroll_director'
                        )
                    )
                )
            if t.author.id == u.id or t.employee.user_id.id == u.id:
                return True
            if is_head(t):
                return hr
            return (
                is_department_head
                and t.employee.phong_ban_id.id
                    in managed_departments.ids
            )

        def ticket_state(t):
            if is_head(t) and t.state == 'Chờ duyệt':
                return 'Chờ nhân sự duyệt'
            return t.state

        if op=='load':
            start=day.replace(day=1)
            end=(start+timedelta(days=32)).replace(day=1)
            records=C.search([('nhan_vien_id','in',employees.ids),('state','!=','huy'),
               ('ngay_cham_cong','>=',min(start,day-timedelta(days=6))),('ngay_cham_cong','<',end)],order='ngay_cham_cong desc, id desc')
            proposals=P.search([('employee','in',employees.ids), '|',('state','in',waiting),'&',('day','>=',start),('day','<',end)],order='id desc')
            proposals=proposals.filtered(visible_ticket)
            proof={att.res_id:(att.id,att.name) for att in env['ir.attachment'].search([
                ('res_model','=','cham_cong'),('res_id','in',records.ids),('name','=like','Ngoài %.jpg'),('public','=',False)])} if records else {}
            links={'apps': ('/odoo/action-' if release.version_info[0]>=19 else '/web#action=')+str(env.ref('base.open_module_tree').id)}
            for k,x in [('people','nhan_su.action_nhan_vien'),('salary',MOD+('action_bang_luong' if manager else 'action_bang_luong_cua_toi')),('all',MOD+'action_cham_cong'),('close',MOD+'action_dashboard_cham_cong_luong'),('import',MOD+'action_import_cham_cong_wizard'),('warning',MOD+'action_canh_bao_cham_cong')]:
                if is_department_head and not manager:
                    continue
                if not manager and k!='salary':
                    continue
                a=env.ref(x,raise_if_not_found=False)
                if a: links[k]=('/odoo/action-' if release.version_info[0]>=19 else '/web#action=')+str(a.id)
            # NHIP_PAYROLL_LINKS_V1
            if manager and env['bang_luong']._is_payroll_manager():
                for key, xmlid in [
                    ('salary_config', 'action_cau_hinh_luong'),
                    ('salary_generate', 'action_sinh_bang_luong_wizard'),
                    ('salary_export', 'action_xuat_bang_luong_wizard'),
                ]:
                    action = env.ref(MOD + xmlid, raise_if_not_found=False)
                    if action:
                        links[key] = ('/odoo/action-' if release.version_info[0] >= 19 else '/web#action=') + str(action.id)
            monday=day-timedelta(days=day.weekday())
            plans=S.search([('employee','in',employees.ids),('day','>=',monday),('day','<',monday+timedelta(days=7))])
            links['salary']='/cham-cong/payroll'
            if 'close' in links: links['close']='/cham-cong/payroll'
            return dict(week=str(monday),plans=[dict(e=x.employee.id,d=str(x.day),s=x.shift) for x in plans],name=u.name,manager=manager,director=director,department_head=is_department_head,today=str(today),day=str(day),links=links,uid=u.id,
              people=[dict(id=e.id,name=e.ho_va_ten or e.ma_dinh_danh,code=e.ma_dinh_danh,team=e.phong_ban_id.ten_don_vi or 'Chưa phân phòng',active=e.trang_thai_lam_viec=='dang_lam_viec',me=e.user_id.id==u.id) for e in employees],
              rows=[dict(id=r.id,proof=proof.get(r.id),e=r.nhan_vien_id.id,d=str(r.ngay_cham_cong),s=r.ca_lam_viec,a=clock(r.gio_vao),b=clock(r.gio_ra),status=r.trang_thai,h=r.so_gio_lam,ot=r.so_gio_tang_ca,units=r.so_ngay_cong,ok=r.state=='xac_nhan') for r in records],
              tickets=[dict(id=t.id,e=t.employee.id,d=str(t.day),s=t.shift,k=t.kind,n=t.reason,state=ticket_state(t),can_review=can_review(t),a=clock(t.start),b=clock(t.end),own=t.author.id==u.id,by=t.reviewer.name or '') for t in proposals])
        eid=int(p['emp'])
        require(eid in employees.ids)
        emp=employees.browse(eid)
        shift=p['shift']
        require(shift in SHIFTS)
        env.cr.execute('SELECT id FROM nhan_vien WHERE id=%s FOR UPDATE',[eid])
        same=[('nhan_vien_id','=',eid),('ngay_cham_cong','=',day)]
        slot=same+[('ca_lam_viec','=',shift)]
        rec=C.search(slot,limit=1)
        note=p.get('note','').strip()[:500]
        if op in ('plan','clear'):
            can_plan = manager or (
                is_department_head
                and emp.phong_ban_id.id in managed_departments.ids
                and emp.user_id.id != u.id
            )
            require(can_plan, 'Ban khong co quyen phan ca cho nhan vien nay.')
            require(day >= today, 'Khong duoc phan ca cho ngay da qua.')
            require(emp.trang_thai_lam_viec == 'dang_lam_viec', 'Nhan vien khong o trang thai dang lam viec.')
            require(not (C.sudo() if is_department_head and not manager else C).search_count(same+[('state','!=','huy')]),'Đã có bản ghi công hoặc nghỉ phép ngày này.')
            plan=S.search([('employee','=',eid),('day','=',day)])
            if op=='clear':
                plan.unlink()
            elif plan:
                plan.write(dict(shift=shift,planner=u.id))
            else:
                S.create(dict(employee=eid,day=day,shift=shift,planner=u.id))
        elif op in ('in','out'):
            require(day==today and emp.trang_thai_lam_viec=='dang_lam_viec','Chọn nhân viên đang làm việc và ngày hôm nay.')
            if op=='in':
                schedule=S.search([('employee','=',eid),('day','=',day)],limit=1)
                require(not schedule or schedule.shift==shift,'Ca không khớp lịch phân ca. Hãy kiểm tra lịch tuần.')
                require(not rec,'Ca này đã có bản ghi. Hãy kiểm tra bảng công.')
                require(not C.search_count(same+[('gio_vao','!=',False),('gio_ra','=',False),('state','!=','huy')]),'Bạn cần kết thúc ca trước.')
                entry=C.create(dict(nhan_vien_id=eid,ngay_cham_cong=day,ca_lam_viec=shift,gio_vao=now,ly_do_di_muon=note,ghi_chu=note))
            else:
                require(rec and rec.state=='nhap' and rec.gio_vao and not rec.gio_ra,'Không có ca đang mở.')
                rec.write(dict(gio_ra=now,ly_do_di_muon=note or rec.ly_do_di_muon))
                entry=rec
            if p.get('away'):
                import io,base64
                from PIL import Image
                require(emp.user_id==u,'Chỉ chấm công cho chính mình.')
                lat,lon,acc=map(float,(p['lat'],p['lon'],p['acc']))
                require(-90<=lat<=90 and -180<=lon<=180 and 0<=acc<100000,'GPS không hợp lệ.')
                buf=io.BytesIO()
                try:
                    photo=p['photo']
                    if len(photo)>1200000: raise ValueError()
                    with Image.open(io.BytesIO(base64.b64decode(photo,validate=True))) as im:
                        if im.format!='JPEG' or max(im.size)>720: raise ValueError()
                        im.convert('RGB').save(buf,'JPEG',quality=85)
                except Exception:
                    raise UserError('Ảnh không hợp lệ.')
                env['ir.attachment'].create(dict(name=f'Ngoài {lat:.6f},{lon:.6f} sai số {acc:.0f}m.jpg',raw=buf.getvalue(),res_model='cham_cong',res_id=entry.id,public=False))

        elif op=='confirm':
            require(manager and rec and rec.id==int(p['id']) and rec.state=='nhap' and rec.gio_vao and rec.gio_ra,'Chỉ được xác nhận ca nháp đủ giờ vào và ra.')
            rec.action_xac_nhan()
        elif op=='ask':
            require(emp.user_id.id == u.id,
                    'Chỉ được tạo đơn cho chính mình.')
            kind=p['kind']
            require(kind in ['Nghỉ phép','Bổ sung công'] and note,'Vui lòng ghi lý do.')
            require(not P.search_count([('employee','=',eid),('day','=',day),('shift','=',shift),('state','in',waiting)]),'Đã có đơn đang chờ cho ca này.')
            a=b=False
            if kind=='Bổ sung công':
                a=datetime.strptime(str(day)+' '+p['start'],'%Y-%m-%d %H:%M')-TZ
                b=datetime.strptime(str(day)+' '+p['end'],'%Y-%m-%d %H:%M')-TZ
                require(a<b<=now,'Giờ ra phải sau giờ vào và không ở tương lai.')
            require(not rec or (kind=='Bổ sung công' and rec.state=='nhap' and rec.gio_vao),'Ca đã có công hoặc đã khóa.')
            P.create(dict(
                employee=eid,day=day,shift=shift,
                author=u.id,kind=kind,reason=note,
                start=a,end=b,
                state='Chờ nhân sự duyệt' if eid in head_ids
                      else 'Chờ duyệt'
            ))
        else:
            require((manager or director or is_department_head) and op in ('approve','reject'))
            t=P.browse(int(p['id'])).exists()


            require(
                t and t.employee.id == eid
                and t.day == day and t.shift == shift,
                'Đơn không hợp lệ.'
            )

            t.invalidate_recordset()

            require(
                can_review(t),
                'Đơn chưa đến cấp duyệt của bạn hoặc bạn không có quyền.'
            )

            if is_head(t) and hr and not director:
                if op == 'approve':
                    t.write(dict(
                        state='Chờ Giám đốc duyệt',
                        reviewer=u.id
                    ))
                else:
                    t.write(dict(
                        state='Từ chối',
                        reviewer=u.id
                    ))
                return {'ok': True}

            if op=='approve':
                # Chỉ nâng quyền sau khi đã xác thực đơn và phạm vi phòng ban.
                approval_C = C.sudo()
                rec = approval_C.search(slot, limit=1)
                values=dict(ghi_chu=t.reason)
                if t.kind=='Nghỉ phép':
                    plan=S.search([('employee','=',eid),('day','=',day)],limit=1)
                    require(not plan or plan.shift==shift,'Đơn nghỉ khác ca đã phân.')
                    require(not rec,'Ca đã có công.')
                    values.update(trang_thai='nghi_co_phep',loai_cong='cong_phep',auto_update_status=False)
                else:
                    require(not rec or (rec.state=='nhap' and rec.gio_vao),'Ca đã khóa hoặc nghỉ phép.')
                    others=approval_C.search(same+[('ca_lam_viec','!=',shift),('state','!=','huy')])
                    require(not any(r.gio_vao and r.gio_vao<t.end and (not r.gio_ra or r.gio_ra>t.start) for r in others),'Trùng giờ với ca khác.')
                    values.update(gio_vao=t.start,gio_ra=t.end,ly_do_di_muon=t.reason)
                if rec:
                    require(rec.nhan_vien_id.id == t.employee.id
                            and rec.ngay_cham_cong == t.day
                            and rec.ca_lam_viec == t.shift,
                            'Bản ghi chấm công không hợp lệ.')
                    rec.write(values)
                else:
                    rec = approval_C.create(dict(
                        values, nhan_vien_id=t.employee.id,
                        ngay_cham_cong=t.day, ca_lam_viec=t.shift))
                rec.action_xac_nhan()
            t.write(dict(state='Đã duyệt' if op=='approve' else 'Từ chối',reviewer=u.id))
        return {'ok':True}

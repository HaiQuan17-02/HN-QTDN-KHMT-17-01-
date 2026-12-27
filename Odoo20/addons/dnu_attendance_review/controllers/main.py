import json
import logging
from html import escape
from pathlib import Path
from odoo import http, fields
from odoo.http import request
from odoo.exceptions import AccessError, UserError
from ..models.review import (
    role_for,require_role,period_info,build_month,digest,json_text,STATES,
)

_logger=logging.getLogger(__name__)
ROLE_LABEL={'staff':'Kế toán viên','chief':'Kế toán trưởng','director':'Giám đốc','admin':'Quản trị'}
DIRECTOR_STATES=('director','approved','chief_return')

def response(payload,status=200):
    return request.make_response(json.dumps(payload,ensure_ascii=False,allow_nan=False),
        headers=[('Content-Type','application/json; charset=utf-8'),('Cache-Control','no-store'),
                 ('X-Content-Type-Options','nosniff')],status=status)

def read_json(raw,default):
    return json.loads(raw) if raw else default

def serialize_report(r):
    if not r:return None
    return {'id':r.id,'state':r.state,'revision':r.revision,
            'prepared_by':r.prepared_by.name or '', 'chief_by':r.chief_by.name or '',
            'director_by':r.director_by.name or '', 'events':read_json(r.audit_json,[])}

def base_payload(env, role, info):
    return {'role':role,'role_label':ROLE_LABEL[role],'user':env.user.name,
            'month':info['month'],'today':info['today'].isoformat(),
            'through':info['through'].isoformat(),'closed':info['closed'],
            'simulation':info['simulation']}

def summaries(env,role,info,dept=None,source='saved'):
    reports=env['dnu.attendance.review'].sudo()
    domain=[('period','=',info['start'])]
    if role=='director':domain.append(('state','in',DIRECTOR_STATES))
    rs=reports.search(domain)
    by_report={r.dept_key:r for r in rs}
    live=build_month(env,info) if role!='director' else {}
    results=[]
    keys=set(live)|set(by_report)
    for did in keys:
        r=by_report.get(did)
        current=live.get(did)
        saved=read_json(r.snapshot_json,{}) if r else None
        # All levels default to the explicitly submitted, immutable snapshot.
        # Staff/chief may view a labeled live copy for comparison.
        b=saved or current
        if not b:continue
        results.append({'id':did,'name':b['department'],'state':r.state if r else 'new',
                        'totals':b['totals'],'revision':r.revision if r else 0,
                        'changed':bool(r and role!='director' and (not current or digest(current)!=r.digest_value)),
                        'simulation':bool(b.get('simulation') or b.get('contains_simulated')),
                        'through':b.get('through','')})
    results.sort(key=lambda x:(x['name'].casefold(),x['id']))
    if role=='director':
        # No unsubmitted departmental data reaches the director's browser.
        # Scope labels are read from the actual snapshots.
        base=base_payload(env,role,info)
        base['through']=''
        base['simulation']=any(x['simulation'] for x in results)
    else:base=base_payload(env,role,info)
    base['departments']=results
    base['selected']=None
    if dept is None and results:dept=results[0]['id']
    if dept is not None:
        if dept not in keys:raise UserError('Phòng ban không tồn tại hoặc chưa được chuyển theo quy trình.')
        r=by_report.get(dept);current=live.get(dept)
        saved=read_json(r.snapshot_json,{}) if r else None
        use_live=role!='director' and (source=='live' or not saved)
        b=(current if use_live and current is not None else saved) or current
        if b:
            base['selected']={'data':b,'source':'live' if use_live and current is not None else 'saved',
                'report':serialize_report(r),'changed':bool(r and role!='director' and (not current or digest(current)!=r.digest_value))}
    return base

def parse_dept(x):
    if x in ('',None):return None
    if isinstance(x,bool):raise UserError('Phòng ban không hợp lệ.')
    n=int(x)
    if n<0:raise UserError('Phòng ban không hợp lệ.')
    return n

def append_event(r,env,op,note,revision,stamp,dig,totals):
    events=read_json(r.audit_json,[]) if r else []
    if len(events)>=300:raise UserError('Lịch sử hồ sơ đã đạt giới hạn; liên hệ quản trị.')
    events.append({'action':op,'user':env.user.name,'uid':env.uid,'time':stamp,
                   'note':note,'revision':revision,'digest':dig,'totals':totals})
    return json_text(events)

def transition(env,info,role,op,dept,note):
    # Serialize new/updated report transitions per calendar month. A snapshot is
    # an attendance review, not an attendance write or a salary approval.
    if role not in ('staff','chief','director'):raise AccessError('Bạn không có quyền trình hoặc xác nhận.')
    # DNU_REVIEW_V11: director makes approval decisions, accountants write review opinions.
    if role=='director':
        if op not in ('approve','return'):
            raise AccessError('Giám đốc chỉ được duyệt hoặc trả hồ sơ công cho Kế toán trưởng.')
        note='Giám đốc không duyệt; chuyển Kế toán trưởng rà soát và xử lý.' if op=='return' else ''
    if not info['closed'] and op in ('submit','submit_all','forward','forward_all','approve'):
        raise UserError('Kỳ chưa kết thúc. Chỉ được xem và đối soát số liệu hiện có.')
    env.cr.execute('SELECT pg_advisory_xact_lock(%s,%s)',[538211,info['start'].year*100+info['start'].month])
    R=env['dnu.attendance.review'].sudo()
    rs=R.search([('period','=',info['start'])])
    by_report={r.dept_key:r for r in rs}
    if op in ('submit','submit_all'):
        if role!='staff':raise AccessError('Chỉ Kế toán viên được lập và trình hồ sơ công.')
        live=build_month(env,info)
        if not info['closed']:raise UserError('Kỳ này chưa đủ điều kiện trình.')
        ids=[dept] if op=='submit' else [did for did,b in live.items() if b['totals']['people']
            and (did not in by_report or (by_report[did].state=='staff_return' and by_report[did].prepared_by.id==env.uid))]
        if not ids:raise UserError('Không có phòng ban cần trình.')
        done=0
        for did in ids:
            b=live.get(did);r=by_report.get(did)
            if not b or not b['totals']['people']:raise UserError('Phòng ban không có hồ sơ nhân viên trong kỳ.')
            if r and r.state!='staff_return':
                raise UserError('Hồ sơ đã được trình; không lập trùng.')
            if r and r.prepared_by.id!=env.uid:
                raise AccessError('Chỉ người lập hồ sơ được trình lại phiên bản đã trả về.')
            if (b['totals']['issues'] or b['totals'].get('no_data')) and not note:
                raise UserError('Nhập ghi chú đối soát vì phòng ban còn ngày cần kiểm tra hoặc nhân viên chưa có dữ liệu.')
            dg=digest(b);revision=r.revision+1 if r else 1
            stamp=str(fields.Datetime.now())
            values={'period':info['start'],'dept_key':did,'department':b['department'],'state':'chief',
                    'revision':revision,'prepared_by':env.uid,'chief_by':False,'director_by':False,
                    'snapshot_json':json_text(b),'digest_value':dg,
                    'audit_json':append_event(r,env,'Kế toán viên trình báo cáo',note,revision,stamp,dg,b['totals'])}
            if r:r.write(values)
            else:R.create(values)
            done+=1
        return 'Đã trình %d phòng ban cho Kế toán trưởng.'%done
    if op in ('forward','forward_all','approve'):
        role_needed='director' if op=='approve' else 'chief'
        if role!=role_needed:raise AccessError('Không đúng cấp xác nhận.')
        eligible=['director'] if op=='approve' else ['chief','chief_return']
        ids=[dept] if op!='forward_all' else [r.dept_key for r in rs if r.state in eligible]
        if not ids:raise UserError('Không có hồ sơ đang chờ xác nhận.')
        live=build_month(env,info)
        if not info['closed']:raise UserError('Kỳ này chưa đủ điều kiện xác nhận.')
        for did in ids:
            r=by_report.get(did);b=live.get(did)
            if not r or r.state not in eligible:raise UserError('Trạng thái hồ sơ đã thay đổi.')
            if env.uid==r.prepared_by.id or (op=='approve' and env.uid==r.chief_by.id):
                raise AccessError('Không được tự xác nhận hồ sơ của chính mình.')
            if op=='approve' and not r.chief_by:raise UserError('Hồ sơ chưa được Kế toán trưởng xác nhận.')
            if not b or digest(b)!=r.digest_value:
                raise UserError('Số liệu nguồn đã thay đổi tại '+r.department+'. Hãy trả hồ sơ về để lập phiên bản mới.')
            if op=='approve':
                update={'state':'approved','director_by':env.uid}
                title='Giám đốc xác nhận'
            else:
                update={'state':'director','chief_by':env.uid,'director_by':False}
                title='Kế toán trưởng xác nhận và chuyển Giám đốc'
            update['audit_json']=append_event(r,env,title,note,r.revision,str(fields.Datetime.now()),r.digest_value,b['totals'])
            r.write(update)
        return ('Đã xác nhận %d phòng ban.' if op=='approve' else 'Đã xác nhận và chuyển %d phòng ban cho Giám đốc.')%len(ids)
    if op=='return':
        if not note:raise UserError('Cần nhập lý do trả hồ sơ.')
        r=by_report.get(dept)
        if not r:raise UserError('Không tìm thấy hồ sơ.')
        if role=='chief' and r.state in ('chief','chief_return'):
            if env.uid==r.prepared_by.id:raise AccessError('Không được tự duyệt/trả hồ sơ.')
            update={'state':'staff_return','chief_by':False,'director_by':False}
            title='Kế toán trưởng trả Kế toán viên'
        elif role=='director' and r.state=='director':
            if env.uid in (r.prepared_by.id,r.chief_by.id):raise AccessError('Không được tự duyệt/trả hồ sơ.')
            update={'state':'chief_return','director_by':False}
            title='Giám đốc trả Kế toán trưởng'
        else:raise AccessError('Không được trả hồ sơ ở trạng thái này.')
        update['audit_json']=append_event(r,env,title,note,r.revision,str(fields.Datetime.now()),
                                         r.digest_value,read_json(r.snapshot_json,{})['totals'])
        r.write(update)
        return title+'.'
    raise UserError('Thao tác không hợp lệ.')

class DNUReview(http.Controller):
    @http.route('/dnu/attendance-review/access',type='http',auth='user',methods=['GET'])
    def access(self,**kw):
        try:role=require_role(request.env)
        except AccessError:return response({'allowed':False})
        return response({'allowed':True,'role':role,'label':ROLE_LABEL[role]})

    @http.route('/dnu/attendance-review',type='http',auth='user',methods=['GET'])
    def board(self,**kw):
        try:role=require_role(request.env)
        except AccessError:
            return request.make_response('Bạn không có quyền xem báo cáo này.',status=403)
        body=Path(__file__).with_name('board.html').read_text(encoding='utf-8')
        body=body.replace('DNU_REVIEW_CSRF',escape(request.csrf_token(),quote=True))
        return request.make_response(body,headers=[('Content-Type','text/html; charset=utf-8'),
                 ('Cache-Control','no-store'),('X-Frame-Options','SAMEORIGIN'),
                 ('X-Content-Type-Options','nosniff')])

    @http.route('/dnu/attendance-review/data',type='http',auth='user',methods=['GET'])
    def data(self,month='',dept='',source='saved',**kw):
        try:
            env=request.env;role=require_role(env)
            return response(summaries(env,role,period_info(env,month),parse_dept(dept),source))
        except AccessError as e:return response({'error':str(e)},403)
        except (UserError,ValueError,TypeError) as e:return response({'error':str(e)},400)
        except Exception:
            _logger.exception('DNU attendance review read failed')
            return response({'error':'Không thể tải báo cáo. Kiểm tra nhật ký Odoo.'},500)

    @http.route('/dnu/attendance-review/do',type='http',auth='user',methods=['POST'],csrf=True)
    def do(self,month='',dept='',op='',note='',**kw):
        try:
            env=request.env;role=require_role(env)
            if not isinstance(note,str) or len(note)>1000:raise UserError('Ghi chú tối đa 1.000 ký tự.')
            with env.cr.savepoint():
                message=transition(env,period_info(env,month),role,op,parse_dept(dept),note.strip())
            return response({'ok':True,'message':message})
        except AccessError as e:return response({'error':str(e)},403)
        except (UserError,ValueError,TypeError) as e:return response({'error':str(e)},400)
        except Exception:
            _logger.exception('DNU attendance review transition failed')
            return response({'error':'Chưa thực hiện thành công. Không lưu xác nhận.'},500)

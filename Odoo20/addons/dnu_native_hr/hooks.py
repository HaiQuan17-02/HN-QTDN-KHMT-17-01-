"""Move only the legacy DNU startup actions. Do not assign groups or alter attendance/payroll."""
import json
from urllib.parse import urlsplit, parse_qs
KEY = 'dnu_native_hr.home_migration_v1'

def _mapping(env):
    result={}
    pages={
        '/nhan-su':'hr',
        '/cham-cong/accounts':'accounts',
        '/cham-cong/face':'camera',
        '/cham-cong/face-history':'history',
        '/cham-cong/payroll':'payroll',
        '/fbi/ke-toan':'payroll',
        '/fbi/quy-trinh-luong':'payroll',
        '/fbi/quy-trinh-luong/lap':'payroll',
        '/fbi/quy-trinh-luong/board':'payroll',
        '/fbi/luong-cua-toi/board':'personal',
        '/dnu/attendance-review':'review',
        '/dnu/director/insights':'insights',
    }
    for x in env['ir.actions.act_url'].sudo().search([]):
        try:url=urlsplit((x.url or '').strip())
        except ValueError:continue
        if url.scheme or url.netloc:
            continue
        page=pages.get(url.path)
        if url.path=='/cham-cong':
            q=parse_qs(url.query)
            page='personal' if q.get('fbi_my_payroll')==['1'] else (
                'payroll' if q.get('fbi_payroll')==['1'] else (
                'director' if q.get('dnu_dir_staff')==['1'] or q.get('dnu_dir_queue')==['1'] else 'overview'))
        if page:
            dest=env.ref('nhan_su.action_nhan_vien' if page=='hr' else 'dnu_native_hr.action_'+page)
            result[x.id]=dest.id
    return result

def post_init_hook(env):
    mapping=_mapping(env)
    users=env['res.users'].sudo().with_context(active_test=False)
    if 'action_id' not in users._fields:return
    P=env['ir.config_parameter'].sudo()
    try:changes=json.loads(P.get_str(KEY,'{}') or '{}')
    except (TypeError,ValueError):changes={}
    if not isinstance(changes,dict):changes={}
    for u in users.search([('action_id','in',list(mapping))]):
        old=u.action_id.id
        new=mapping.get(old)
        if new:
            changes[str(u.id)]=[old,new]
            u.write({'action_id':new})
    P.set_str(KEY,json.dumps(changes))

def uninstall_hook(env):
    # Return users to their exact old entry point only if they still use the migrated action.
    P=env['ir.config_parameter'].sudo()
    try:changes=json.loads(P.get_str(KEY,'{}') or '{}')
    except (TypeError,ValueError):changes={}
    U=env['res.users'].sudo().with_context(active_test=False)
    if 'action_id' in U._fields:
        for uid,(old,new) in changes.items():
            u=U.browse(int(uid)).exists()
            before=env['ir.actions.actions'].sudo().browse(old).exists()
            if u and before and u.action_id.id==new:u.write({'action_id':old})
    # Restore legacy menu actions if this add-on is intentionally uninstalled.
    for menu,action in [('cc_studio.home','cc_studio.open_clock'),
        ('cc_studio.fbi_payroll_home','cc_studio.fbi_payroll_open'),
        ('cc_studio.fbi_accounting_menu','cc_studio.fbi_accounting_action'),
        ('nhan_su.menu_nhan_vien','nhip_people.directory'),
        ('cham_cong_tinh_luong.menu_bang_luong_cua_toi','cham_cong_tinh_luong.action_bang_luong_cua_toi'),
        ('cham_cong_tinh_luong.menu_cham_cong_cua_toi','cham_cong_tinh_luong.action_cham_cong_cua_toi')]:
        m=env.ref(menu,raise_if_not_found=False);a=env.ref(action,raise_if_not_found=False)
        if m and a:m.sudo().write({'action':f'{a._name},{a.id}'})
    P.set_str(KEY,'{}')

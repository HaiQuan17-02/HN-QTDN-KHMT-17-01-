import json
from pathlib import Path
from odoo.exceptions import UserError
from . import portal

def seed(env):
    """Only on first installation. Skip existing employee codes. Do not create accounts."""
    def lookup(model, prefix, label):
        found = env[model].search([('ten_'+model,'=',label)],limit=1)
        if found:
            return found
        return env[model].create({'ma_'+model: prefix+'-'+str(env[model].search_count([])+1),'ten_'+model:label})
    rows=json.loads(Path(__file__).with_name('employees.json').read_text(encoding='utf-8'))
    units={}
    jobs={}
    people=env['nhan_vien']
    known=set(people.search([]).mapped('ma_dinh_danh'))
    todo=[r for r in rows if r['ma_dinh_danh'] not in known]
    dates=[]
    for row in todo:
        team=row.pop('team')
        job=row.pop('job')
        if team not in units: units[team]=lookup('don_vi','M-PB',team)
        if job not in jobs: jobs[job]=lookup('chuc_vu','M-CV',job)
        dates.append((units[team].id,jobs[job].id))
        row['ghi_chu']='NHIP-MAU-100 • Hồ sơ giả lập phục vụ học tập'
    if todo:
        emps=people.create(todo)
        if emps.mapped('user_id'):
            raise UserError('Một hồ sơ mẫu trùng đăng nhập có sẵn. Đã hủy nhập để tránh liên kết nhầm tài khoản.')
        env['lich_su_cong_tac'].create([dict(nhan_vien_id=e.id,don_vi_id=unit,chuc_vu_id=job,ngay_bat_dau=e.ngay_vao_lam) for e,(unit,job) in zip(emps,dates)])

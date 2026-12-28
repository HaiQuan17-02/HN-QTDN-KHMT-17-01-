from odoo import api, models
from odoo.exceptions import AccessError


CONTRACT_LABELS = {
    'chinh_thuc': 'Chính thức',
    'thu_viec': 'Thử việc',
    'thai_san': 'Thai sản',
}

WORKLOAD_LABELS = {
    'binh_thuong': 'Bình thường',
    'qua_tai': 'Quá tải',
    'thap': 'Thấp',
}


def _clean_num(val, digits=1):
    try:
        n = float(val or 0.0)
        if n != n:  # NaN guard
            return 0.0
        return round(n, digits)
    except Exception:
        return 0.0


def _short_dept_name(name):
    if not name:
        return 'Khác'
    cleaned = name.strip()
    if cleaned.lower().startswith('phòng '):
        cleaned = cleaned[6:].strip()
    return cleaned


class BaoCaoNhanSuService(models.AbstractModel):
    _name = 'bao_cao_nhan_su.service'
    _description = 'Dịch vụ tổng hợp Phân tích & Báo cáo Nhân sự (Read-only, phân quyền Admin & Nhân viên)'

    @api.model
    def _is_hr_admin(self):
        user = self.env.user
        return bool(user.has_group('hr.group_hr_user') or user.has_group('base.group_system'))

    @api.model
    def _get_own_employee(self):
        return self.env['hr.employee'].sudo().search([('user_id', '=', self.env.uid)], limit=1)

    def _build_employee_row(self, emp, bc, bl, cong_chuan_default=26.0):
        cong_chuan = _clean_num(bc.cong_chuan if bc else cong_chuan_default, 1) or 26.0
        cong_thuc_te = _clean_num(bc.cong_thuc_te if bc else (bl.cong_thuc_te if bl else 0.0), 1)
        cong_phep_le = _clean_num(bc.cong_phep_le if bc else (bl.cong_phep_le if bl else 0.0), 1)
        nghi_khong_luong = _clean_num(bc.nghi_khong_luong if bc else 0.0, 1)
        paid_days = _clean_num(cong_thuc_te + cong_phep_le, 1)

        ot_150 = _clean_num(bc.gio_ot_150 if bc else (bl.gio_ot_150 if bl else 0.0), 1)
        ot_200 = _clean_num(bc.gio_ot_200 if bc else (bl.gio_ot_200 if bl else 0.0), 1)
        ot_300 = _clean_num(bc.gio_ot_300 if bc else (bl.gio_ot_300 if bl else 0.0), 1)
        total_ot = _clean_num(ot_150 + ot_200 + ot_300, 1)

        so_lan_di_tre = int((bc.so_lan_di_tre if bc else (bl.so_lan_di_tre if bl else 0)) or 0)
        so_lan_quen_face = int((bc.so_lan_quen_cham_cong if bc else 0) or 0)
        trang_thai_hd = emp.trang_thai_hd or 'chinh_thuc'

        if trang_thai_hd == 'thai_san':
            diem_chuyen_can = 100
        else:
            diem_chuyen_can = max(0, min(100, int(round(
                100 - so_lan_di_tre * 6 - nghi_khong_luong * 8 - so_lan_quen_face * 4
            ))))

        if total_ot > 35.0:
            tai_cong_viec = 'qua_tai'
        elif trang_thai_hd != 'thai_san' and paid_days < (cong_chuan - 2.0):
            tai_cong_viec = 'thap'
        else:
            tai_cong_viec = 'binh_thuong'

        flags = []
        if total_ot > 35.0:
            ot_lbl = int(total_ot) if float(total_ot).is_integer() else total_ot
            flags.append({'code': 'ot_overload', 'label': f'Quá tải OT ({ot_lbl}h)', 'tone': 'rose'})
        if so_lan_di_tre >= 3:
            flags.append({'code': 'late', 'label': f'Đi muộn {so_lan_di_tre} lần', 'tone': 'amber'})
        missing_days = max(int(round(nghi_khong_luong)), int(round(max(0.0, cong_chuan - paid_days))))
        if trang_thai_hd != 'thai_san' and missing_days >= 3:
            flags.append({'code': 'low_days', 'label': f'Thiếu {missing_days} công', 'tone': 'rose'})
        if so_lan_quen_face >= 2:
            flags.append({'code': 'missing_face', 'label': f'Quên Face ID ({so_lan_quen_face} lần)', 'tone': 'amber'})
        if trang_thai_hd == 'thu_viec':
            flags.append({'code': 'probation', 'label': 'Sắp hết thử việc', 'tone': 'purple'})

        luong_co_ban = _clean_num(bl.luong_co_ban if bl else (emp.luong_co_ban or 0.0), 0)
        tien_cong = _clean_num(bl.tien_cong if bl else 0.0, 0)
        tien_ot = _clean_num(bl.tien_ot if bl else 0.0, 0)
        phu_cap_tong = _clean_num((bl.phu_cap_an_trua if bl else 0.0) + (bl.phu_cap if bl else 0.0), 0)
        tong_khau_tru = _clean_num(bl.tong_khau_tru if bl else 0.0, 0)
        thuc_linh = _clean_num(bl.thuc_linh if bl else 0.0, 0)

        return {
            'employee_id': emp.id,
            'ma_nv': emp.barcode or (bc.ma_nv if bc else f'NV{emp.id:03d}'),
            'ten_nv': emp.name,
            'chuc_danh': emp.job_title or (emp.job_id.name if emp.job_id else 'Nhân viên'),
            'department_id': emp.department_id.id if emp.department_id else False,
            'department_name': _short_dept_name(emp.department_id.name if emp.department_id else ''),
            'department_full_name': emp.department_id.name if emp.department_id else 'Chưa phân phòng',
            'trang_thai_hd': trang_thai_hd,
            'trang_thai_hd_label': CONTRACT_LABELS.get(trang_thai_hd, 'Chính thức'),
            'da_dang_ky_khuon_mat': bool(emp.da_dang_ky_khuon_mat),
            'so_mau_khuon_mat': int(emp.so_mau_khuon_mat or 0),
            'diem_chuyen_can': diem_chuyen_can,
            'so_lan_di_tre': so_lan_di_tre,
            'so_lan_quen_face': so_lan_quen_face,
            'cong_chuan': cong_chuan,
            'cong_thuc_te': cong_thuc_te,
            'cong_phep_le': cong_phep_le,
            'nghi_khong_luong': nghi_khong_luong,
            'cong_huong_luong': paid_days,
            'gio_ot_150': ot_150,
            'gio_ot_200': ot_200,
            'gio_ot_300': ot_300,
            'gio_ot': total_ot,
            'tai_cong_viec': tai_cong_viec,
            'tai_cong_viec_label': WORKLOAD_LABELS.get(tai_cong_viec, 'Bình thường'),
            'flags': flags,
            'has_alert': bool(flags),
            'is_overloaded': total_ot > 35.0,
            'has_discipline': any(f['code'] in ('late', 'low_days', 'missing_face') for f in flags),
            'luong_co_ban': luong_co_ban,
            'tien_cong': tien_cong,
            'tien_ot': tien_ot,
            'phu_cap_tong': phu_cap_tong,
            'tong_khau_tru': tong_khau_tru,
            'thuc_linh': thuc_linh,
        }

    @api.model
    def get_analytics_data(self, ky_luong_id=None, department_id=None, alert_filter='all', search=None):
        is_admin = self._is_hr_admin()
        env = self.env

        # Non-admin employees can ONLY ever inspect their own linked employee record
        own_emp = None
        if not is_admin:
            own_emp = self._get_own_employee()
            department_id = None
            alert_filter = 'all'
            search = None

        all_periods = env['tinh_luong.ky_luong'].sudo().search([], order='nam desc, thang desc, id desc')
        periods_payload = []
        for idx, p in enumerate(all_periods):
            short = f'{p.thang:02d}/{p.nam}'
            periods_payload.append({
                'id': p.id,
                'name': f'Tháng {short}' + (' (Hiện tại)' if idx == 0 else ''),
                'short': short,
                'thang': p.thang,
                'nam': p.nam,
                'trang_thai': p.trang_thai,
            })

        active_period = all_periods.filtered(lambda p: p.id == ky_luong_id)[:1] if ky_luong_id else all_periods[:1]
        if not active_period:
            return {
                'is_admin': is_admin,
                'own_employee': None,
                'periods': [],
                'current_period': None,
                'departments': [],
                'kpis': {},
                'trend_6m': [],
                'payroll_structure': [],
                'dept_comparison': [],
                'watchlist': [],
            }

        active_idx = list(all_periods.ids).index(active_period.id)
        prev_period = all_periods[active_idx + 1] if (active_idx + 1) < len(all_periods) else env['tinh_luong.ky_luong']

        departments = env['hr.department'].sudo().search([], order='name asc') if is_admin else env['hr.department']
        dept_payload = [{'id': d.id, 'name': _short_dept_name(d.name), 'full_name': d.name} for d in departments]

        bl_dom = [('ky_luong_id', '=', active_period.id)]
        bc_dom = [('ky_cong_id', '=', active_period.ky_cong_id.id)]
        if not is_admin:
            if own_emp:
                bl_dom.append(('employee_id', '=', own_emp.id))
                bc_dom.append(('employee_id', '=', own_emp.id))
            else:
                bl_dom.append(('id', '=', 0))
                bc_dom.append(('id', '=', 0))

        bl_records = env['tinh_luong.bang_luong'].sudo().search(bl_dom)
        bc_records = env['cham_cong.bang_cong'].sudo().search(bc_dom)
        bc_by_emp = {bc.employee_id.id: bc for bc in bc_records}
        bl_by_emp = {bl.employee_id.id: bl for bl in bl_records}

        if is_admin:
            emp_ids = list(dict.fromkeys(list(bc_by_emp.keys()) + list(bl_by_emp.keys())))
            employees = env['hr.employee'].sudo().browse(emp_ids)
        else:
            employees = own_emp if own_emp else env['hr.employee']

        base_rows = []
        for emp in employees:
            if is_admin and department_id and emp.department_id.id != department_id:
                continue
            row = self._build_employee_row(
                emp,
                bc_by_emp.get(emp.id),
                bl_by_emp.get(emp.id),
                cong_chuan_default=active_period.cong_chuan or 26.0,
            )
            base_rows.append(row)

        base_rows.sort(key=lambda r: (r['ma_nv'] or '', r['ten_nv'] or ''))

        filtered_rows = base_rows
        if is_admin and search:
            kw = search.strip().lower()
            filtered_rows = [
                r for r in filtered_rows
                if kw in (r['ten_nv'] or '').lower()
                or kw in (r['ma_nv'] or '').lower()
                or kw in (r['department_name'] or '').lower()
                or kw in (r['chuc_danh'] or '').lower()
            ]
        if is_admin:
            if alert_filter == 'has_alert':
                filtered_rows = [r for r in filtered_rows if r['has_alert']]
            elif alert_filter == 'ot_overload':
                filtered_rows = [r for r in filtered_rows if r['is_overloaded']]
            elif alert_filter == 'discipline':
                filtered_rows = [r for r in filtered_rows if r['has_discipline']]
            elif alert_filter == 'stable':
                filtered_rows = [r for r in filtered_rows if not r['has_alert']]

        total_nv = len(filtered_rows)
        cnt_chinh_thuc = sum(1 for r in filtered_rows if r['trang_thai_hd'] == 'chinh_thuc')
        cnt_thu_viec = sum(1 for r in filtered_rows if r['trang_thai_hd'] == 'thu_viec')
        cnt_thai_san = sum(1 for r in filtered_rows if r['trang_thai_hd'] == 'thai_san')

        avg_attendance = round(sum(r['diem_chuyen_can'] for r in filtered_rows) / total_nv, 1) if total_nv else 0.0
        total_late = sum(r['so_lan_di_tre'] for r in filtered_rows)
        total_missing_face = sum(r['so_lan_quen_face'] for r in filtered_rows)

        ot_150_sum = _clean_num(sum(r['gio_ot_150'] for r in filtered_rows), 1)
        ot_200_sum = _clean_num(sum(r['gio_ot_200'] for r in filtered_rows), 1)
        ot_300_sum = _clean_num(sum(r['gio_ot_300'] for r in filtered_rows), 1)
        total_ot_sum = _clean_num(ot_150_sum + ot_200_sum + ot_300_sum, 1)
        overload_count = sum(1 for r in filtered_rows if r['is_overloaded'])
        total_net = _clean_num(sum(r['thuc_linh'] for r in filtered_rows), 0)

        prev_net = 0.0
        if prev_period:
            prev_dom = [('ky_luong_id', '=', prev_period.id)]
            if is_admin and department_id:
                prev_dom.append(('department_id', '=', department_id))
            elif not is_admin:
                prev_dom.append(('employee_id', '=', own_emp.id if own_emp else 0))
            prev_bls = env['tinh_luong.bang_luong'].sudo().search(prev_dom)
            prev_net = _clean_num(sum(prev_bls.mapped('thuc_linh')), 0)

        delta_pct = round(((total_net - prev_net) / prev_net) * 100.0, 1) if prev_net > 0 else 0.0

        own_summary = filtered_rows[0] if (not is_admin and filtered_rows) else None

        kpis = {
            'total_nv': total_nv,
            'chinh_thuc': cnt_chinh_thuc,
            'thu_viec': cnt_thu_viec,
            'thai_san': cnt_thai_san,
            'attendance_rate': avg_attendance,
            'total_late': total_late,
            'total_missing_face': total_missing_face,
            'total_ot': total_ot_sum,
            'ot_150': ot_150_sum,
            'ot_200': ot_200_sum,
            'ot_300': ot_300_sum,
            'overload_count': overload_count,
            'total_net': total_net,
            'prev_net': prev_net,
            'delta_pct': delta_pct,
        }

        # --- Chart 1: 6-month Payroll & OT trend (Company for Admin, Personal for Employee) ---
        trend_periods = list(reversed(all_periods[:6]))
        trend_6m = []
        personal_monthly_bars = []
        for tp in trend_periods:
            t_bl_dom = [('ky_luong_id', '=', tp.id)]
            t_bc_dom = [('ky_cong_id', '=', tp.ky_cong_id.id)]
            if is_admin and department_id:
                t_bl_dom.append(('department_id', '=', department_id))
                t_bc_dom.append(('department_id', '=', department_id))
            elif not is_admin:
                t_bl_dom.append(('employee_id', '=', own_emp.id if own_emp else 0))
                t_bc_dom.append(('employee_id', '=', own_emp.id if own_emp else 0))

            t_bls = env['tinh_luong.bang_luong'].sudo().search(t_bl_dom)
            t_bcs = env['cham_cong.bang_cong'].sudo().search(t_bc_dom)
            net_val = _clean_num(sum(t_bls.mapped('thuc_linh')), 0)
            ot_val = _clean_num(sum((b.gio_ot_150 or 0.0) + (b.gio_ot_200 or 0.0) + (b.gio_ot_300 or 0.0) for b in t_bcs), 1)
            lbl = f'{tp.thang:02d}/{tp.nam}'
            trend_6m.append({
                'period_id': tp.id,
                'label': lbl,
                'net': net_val,
                'net_trieu': round(net_val / 1_000_000.0, 2),
                'total_ot': ot_val,
            })
            if not is_admin and own_emp:
                t_row = self._build_employee_row(own_emp, t_bcs[:1], t_bls[:1], cong_chuan_default=tp.cong_chuan or 26.0)
                personal_monthly_bars.append({
                    'name': lbl,
                    'headcount': 1,
                    'avg_score': t_row['diem_chuyen_can'],
                    'avg_ot': t_row['gio_ot'],
                })

        # --- Chart 2: Payroll structure donut ---
        sum_luong_cong = _clean_num(sum(r['tien_cong'] for r in filtered_rows), 0)
        sum_luong_ot = _clean_num(sum(r['tien_ot'] for r in filtered_rows), 0)
        sum_phu_cap = _clean_num(sum(r['phu_cap_tong'] for r in filtered_rows), 0)
        sum_khau_tru = _clean_num(sum(r['tong_khau_tru'] for r in filtered_rows), 0)
        denom = (sum_luong_cong + sum_luong_ot + sum_phu_cap + sum_khau_tru) or 1.0
        payroll_structure = [
            {'key': 'luong_cong', 'label': 'Lương công (A)', 'value': sum_luong_cong, 'pct': round(sum_luong_cong * 100.0 / denom, 1), 'color': '#714b67'},
            {'key': 'luong_ot', 'label': 'Lương tăng ca (OT)', 'value': sum_luong_ot, 'pct': round(sum_luong_ot * 100.0 / denom, 1), 'color': '#f59e0b'},
            {'key': 'phu_cap', 'label': 'Phụ cấp & Ăn trưa', 'value': sum_phu_cap, 'pct': round(sum_phu_cap * 100.0 / denom, 1), 'color': '#10b981'},
            {'key': 'khau_tru', 'label': 'Khấu trừ (BH + Phạt)', 'value': sum_khau_tru, 'pct': round(sum_khau_tru * 100.0 / denom, 1), 'color': '#ef4444'},
        ]

        # --- Chart 3: Department comparison (Admin) OR Personal monthly score/OT (Employee) ---
        if is_admin:
            dept_buckets = {}
            for r in filtered_rows:
                dkey = r['department_name'] or 'Khác'
                bucket = dept_buckets.setdefault(dkey, {'name': dkey, 'score_sum': 0.0, 'ot_sum': 0.0, 'count': 0})
                bucket['score_sum'] += r['diem_chuyen_can']
                bucket['ot_sum'] += r['gio_ot']
                bucket['count'] += 1

            dept_comparison = []
            for b in sorted(dept_buckets.values(), key=lambda x: (-x['count'], x['name'])):
                cnt = b['count'] or 1
                dept_comparison.append({
                    'name': b['name'],
                    'headcount': b['count'],
                    'avg_score': round(b['score_sum'] / cnt, 1),
                    'avg_ot': round(b['ot_sum'] / cnt, 1),
                })
        else:
            dept_comparison = personal_monthly_bars

        return {
            'is_admin': is_admin,
            'own_employee': own_summary,
            'periods': periods_payload,
            'current_period': {
                'id': active_period.id,
                'name': f'Tháng {active_period.thang:02d}/{active_period.nam}',
                'short': f'{active_period.thang:02d}/{active_period.nam}',
                'thang': active_period.thang,
                'nam': active_period.nam,
                'trang_thai': active_period.trang_thai,
            },
            'departments': dept_payload,
            'kpis': kpis,
            'trend_6m': trend_6m,
            'payroll_structure': payroll_structure,
            'dept_comparison': dept_comparison,
            'watchlist': filtered_rows,
        }

    @api.model
    def get_employee_health_card(self, employee_id, ky_luong_id=None):
        is_admin = self._is_hr_admin()
        env = self.env
        emp = env['hr.employee'].sudo().browse(int(employee_id))
        if not emp.exists():
            return None
        if not is_admin and emp.user_id.id != self.env.uid:
            raise AccessError('Bạn chỉ được phép xem hồ sơ báo cáo của chính mình.')

        all_periods = env['tinh_luong.ky_luong'].sudo().search([], order='nam desc, thang desc, id desc')
        active_period = all_periods.filtered(lambda p: p.id == ky_luong_id)[:1] if ky_luong_id else all_periods[:1]

        bc = env['cham_cong.bang_cong'].sudo().search([
            ('employee_id', '=', emp.id),
            ('ky_cong_id', '=', active_period.ky_cong_id.id),
        ], limit=1) if active_period else env['cham_cong.bang_cong']
        bl = env['tinh_luong.bang_luong'].sudo().search([
            ('employee_id', '=', emp.id),
            ('ky_luong_id', '=', active_period.id),
        ], limit=1) if active_period else env['tinh_luong.bang_luong']

        row = self._build_employee_row(emp, bc, bl, cong_chuan_default=(active_period.cong_chuan if active_period else 26.0))

        evals = env['tinh_luong.ho_so_danh_gia'].sudo().search(
            [('employee_id', '=', emp.id)], order='id desc', limit=3
        )
        eval_list = [{
            'ky': f'{e.thang:02d}/{e.nam}' if e.thang and e.nam else '',
            'xep_loai': e.xep_loai,
            'thuc_linh': _clean_num(e.thuc_linh, 0),
            'nhan_xet': e.nhan_xet or '',
        } for e in evals]

        reqs = env['cham_cong.don_giai_trinh'].sudo().search(
            [('employee_id', '=', emp.id)], order='create_date desc', limit=5
        )
        req_list = [{
            'id': q.id,
            'loai_don': q.loai_don,
            'ngay': q.ngay_phat_sinh.strftime('%d/%m/%Y') if q.ngay_phat_sinh else '',
            'ly_do': q.ly_do or '',
            'trang_thai': q.trang_thai,
        } for q in reqs]

        return {
            **row,
            'period_short': f'{active_period.thang:02d}/{active_period.nam}' if active_period else '',
            'email': emp.work_email or '',
            'phone': emp.mobile_phone or emp.work_phone or '',
            'ca_lam_viec': emp.ca_lam_viec_id.display_label if emp.ca_lam_viec_id else 'Hành chính (08:00 - 17:00)',
            'don_gia_ngay': _clean_num(bl.don_gia_ngay if bl else 0.0, 0),
            'don_gia_gio': _clean_num(bl.don_gia_gio if bl else 0.0, 0),
            'phu_cap_an_trua': _clean_num(bl.phu_cap_an_trua if bl else 0.0, 0),
            'phu_cap': _clean_num(bl.phu_cap if bl else 0.0, 0),
            'tong_ot_phu_cap': _clean_num(bl.tong_ot_phu_cap if bl else 0.0, 0),
            'tong_thu_nhap': _clean_num(bl.tong_thu_nhap if bl else 0.0, 0),
            'khau_tru_bh': _clean_num(bl.khau_tru_bh if bl else 0.0, 0),
            'khau_tru_tre': _clean_num(bl.khau_tru_tre if bl else 0.0, 0),
            'evaluations': eval_list,
            'requests': req_list,
        }

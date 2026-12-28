# -*- coding: utf-8 -*-
import json
from datetime import timedelta
import pytz
from odoo import fields, http
from odoo.http import request


def _strip_data_url(data_str):
    if not data_str:
        return False
    return data_str.split(',', 1)[1] if ',' in data_str else data_str


class ChamCongKioskController(http.Controller):

    @http.route('/cham-cong/kiosk', type='http', auth='public', website=False)
    def kiosk_page(self, **kwargs):
        return request.render('cham_cong.kiosk_page_template', {})

    def _is_hr_admin(self):
        u = request.env.user
        return u.has_group('hr.group_hr_user') or u.has_group('base.group_system')

    @http.route('/cham-cong/dang-ky', type='http', auth='user', website=False)
    def enroll_page(self, employee_id=None, **kwargs):
        if not self._is_hr_admin():
            return request.make_response(
                '<meta charset="utf-8"><div style="font-family:sans-serif;padding:32px;text-align:center;">'
                '<h2>Không có quyền truy cập</h2>'
                '<p>Chỉ Quản trị viên (Admin / Nhân sự) mới được đăng ký khuôn mặt.</p>'
                '<a href="/cham-cong/kiosk">Quay lại Kiosk chấm công</a></div>',
                status=403,
            )
        return request.render('cham_cong.enroll_page_template', {
            'default_employee_id': employee_id or '',
        })

    def _record_attendance(self, employee, phuong_thuc, liveness_type, snapshot_b64, do_khop=0.0, dist=None):
        now_utc = fields.Datetime.now()
        ip_addr = request.httprequest.remote_addr or ''
        ua = (request.httprequest.user_agent.string or '')[:180]
        tz = pytz.timezone(employee.tz or 'Asia/Ho_Chi_Minh')
        now_local = pytz.utc.localize(now_utc).astimezone(tz)
        shift = request.env['cham_cong.phan_ca'].sudo().get_effective_shift(employee, now_local.date())

        att_model = request.env['hr.attendance'].sudo()
        log_model = request.env['cham_cong.phien_kiosk'].sudo()

        last_log = log_model.search([
            ('employee_id', '=', employee.id),
            ('trang_thai', '=', 'success'),
        ], order='thoi_gian desc', limit=1)
        if last_log and (now_utc - last_log.thoi_gian) < timedelta(seconds=60):
            remain = 60 - int((now_utc - last_log.thoi_gian).total_seconds())
            return {
                'ok': False,
                'code': 'cooldown',
                'message': f'{employee.name} vừa chấm công xong. Vui lòng chờ {remain} giây.',
            }

        open_att = att_model.search([
            ('employee_id', '=', employee.id),
            ('check_out', '=', False),
        ], order='check_in desc', limit=1)

        ky_model = request.env['cham_cong.ky_cong'].sudo()
        if not ky_model.search([('thang', '=', now_local.month), ('nam', '=', now_local.year)], limit=1):
            ky_model.create({'thang': now_local.month, 'nam': now_local.year})

        if open_att:
            action = 'check_out'
            open_att.write({
                'check_out': now_utc,
                'out_mode': 'kiosk',
                'out_ip_address': ip_addr,
                'out_browser': ua,
                'phuong_thuc_out': phuong_thuc,
                'liveness_out': liveness_type,
                'do_khop_out': do_khop,
                'anh_check_out': snapshot_b64 or False,
            })
            att = open_att
            hrs_show = att.so_gio_lam_thuc if att.so_gio_lam_thuc else (att.worked_hours or 0.0)
            msg = f'Check-out thành công ({hrs_show:.2f}h làm việc thực tế)'
        else:
            # Quy tắc 3: Kiểm tra biên độ Check-in sớm tối đa trước giờ bắt đầu ca (mặc định 60p)
            if shift:
                ok_win, win_msg = shift.validate_kiosk_checkin_window(now_local)
                if not ok_win:
                    return {'ok': False, 'code': 'too_early', 'message': win_msg}
            action = 'check_in'
            work_type = request.env['hr.work.entry.type'].sudo().search([], limit=1)
            att = att_model.create({
                'employee_id': employee.id,
                'check_in': now_utc,
                'date': now_local.date(),
                'work_entry_type_id': work_type.id if work_type else 1,
                'state': 'draft',
                'in_mode': 'kiosk',
                'in_ip_address': ip_addr,
                'in_browser': ua,
                'ca_lam_viec_id': shift.id if shift else False,
                'phuong_thuc_in': phuong_thuc,
                'liveness_in': liveness_type,
                'do_khop_in': do_khop,
                'anh_check_in': snapshot_b64 or False,
                'ghi_chu_kiosk': f'Kiosk điện thoại ({liveness_type})',
            })
            msg = 'Check-in thành công!'
            if att.phut_di_tre > 0:
                msg += f' (Đi trễ {att.phut_di_tre} phút)'

        log_model.create({
            'thoi_gian': now_utc,
            'employee_id': employee.id,
            'attendance_id': att.id,
            'hanh_dong': action,
            'phuong_thuc': phuong_thuc,
            'liveness_type': liveness_type,
            'trang_thai': 'success',
            'do_khop': do_khop,
            'khoang_cach': dist or 0.0,
            'anh_chup': snapshot_b64 or False,
            'ip_address': ip_addr,
            'thiet_bi': ua,
            'ghi_chu': msg,
        })

        liveness_label = {'blink': 'Chớp mắt', 'head_turn': 'Cử động đầu', 'pin': 'Mã PIN'}.get(liveness_type, liveness_type)
        return {
            'ok': True,
            'action': action,
            'action_label': 'CHECK-IN' if action == 'check_in' else 'CHECK-OUT',
            'message': msg,
            'employee': {
                'id': employee.id,
                'name': employee.name,
                'ma_nv': employee.barcode or f'EMP{employee.id:03d}',
                'department': employee.department_id.name or '',
                'job_title': employee.job_title or '',
                'shift': shift.display_label if shift else '',
            },
            'time': now_local.strftime('%H:%M:%S'),
            'date': now_local.strftime('%d/%m/%Y'),
            'liveness_label': liveness_label,
            'confidence': do_khop,
            'worked_hours': round(att.worked_hours or 0.0, 2),
            'phut_di_tre': att.phut_di_tre,
            'gio_ot': round(att.gio_ot or 0.0, 2),
        }

    @http.route('/cham-cong/api/verify', type='http', auth='public', methods=['POST'], csrf=False)
    def api_verify_face(self, **kwargs):
        try:
            payload = json.loads(request.httprequest.get_data(as_text=True) or '{}')
        except ValueError:
            return request.make_json_response({'ok': False, 'message': 'Dữ liệu JSON không hợp lệ.'}, status=400)

        descriptor = payload.get('descriptor') or []
        liveness_type = payload.get('liveness_type') or 'none'
        snapshot_b64 = _strip_data_url(payload.get('snapshot'))
        ip_addr = request.httprequest.remote_addr or ''
        ua = (request.httprequest.user_agent.string or '')[:180]

        if liveness_type not in ('blink', 'head_turn'):
            request.env['cham_cong.phien_kiosk'].sudo().create({
                'hanh_dong': 'failed', 'phuong_thuc': 'face', 'liveness_type': 'none',
                'trang_thai': 'rejected', 'anh_chup': snapshot_b64 or False,
                'ip_address': ip_addr, 'thiet_bi': ua,
                'ghi_chu': 'Chưa hoàn thành xác thực người thật (chớp mắt hoặc cử động đầu).',
            })
            return request.make_json_response({
                'ok': False, 'message': 'Chưa vượt qua kiểm tra người thật (chớp mắt hoặc quay nhẹ đầu).',
            })

        match = request.env['cham_cong.khuon_mat'].sudo().match_descriptor_ex(descriptor)
        emp, dist, confidence = match['employee'], match['dist'], match['confidence']
        if not emp:
            reason = match['reason']
            reason_text = {
                'no_samples': 'Hệ thống chưa có khuôn mặt nào được đăng ký.',
                'too_far': f'Khuôn mặt chưa khớp với nhân viên nào (độ lệch {dist}). Hãy nhìn thẳng, đủ sáng rồi thử lại, hoặc dùng Mã NV + PIN.',
                'ambiguous': 'Khuôn mặt trùng gần giống nhiều nhân viên, từ chối để tránh chấm công nhầm. Hãy dùng Mã NV + PIN và báo Admin kiểm tra.',
                'invalid': 'Dữ liệu khuôn mặt không hợp lệ.',
            }.get(reason, 'Không nhận diện được khuôn mặt.')
            request.env['cham_cong.phien_kiosk'].sudo().create({
                'hanh_dong': 'failed', 'phuong_thuc': 'face', 'liveness_type': liveness_type,
                'trang_thai': 'rejected', 'khoang_cach': dist or 0.0, 'anh_chup': snapshot_b64 or False,
                'ip_address': ip_addr, 'thiet_bi': ua,
                'ghi_chu': f'Không nhận diện được khuôn mặt ({reason}, khoảng cách: {dist}).',
            })
            return request.make_json_response({
                'ok': False, 'code': 'not_matched', 'reason': reason, 'distance': dist,
                'message': reason_text,
            })

        result = self._record_attendance(emp, 'face', liveness_type, snapshot_b64, do_khop=confidence, dist=dist)
        return request.make_json_response(result)

    @http.route('/cham-cong/api/verify-pin', type='http', auth='public', methods=['POST'], csrf=False)
    def api_verify_pin(self, **kwargs):
        try:
            payload = json.loads(request.httprequest.get_data(as_text=True) or '{}')
        except ValueError:
            return request.make_json_response({'ok': False, 'message': 'Dữ liệu JSON không hợp lệ.'}, status=400)

        code = (payload.get('ma_nv') or '').strip().upper()
        pin = (payload.get('pin') or '').strip()
        snapshot_b64 = _strip_data_url(payload.get('snapshot'))
        ip_addr = request.httprequest.remote_addr or ''
        ua = (request.httprequest.user_agent.string or '')[:180]

        if not code or not pin:
            return request.make_json_response({'ok': False, 'message': 'Vui lòng nhập đủ Mã NV và mã PIN.'})

        emp = request.env['hr.employee'].sudo().search([('barcode', '=ilike', code), ('active', '=', True)], limit=1)

        # Chống dò PIN: khóa 10 phút nếu sai quá 5 lần liên tiếp.
        if emp:
            since = fields.Datetime.now() - timedelta(minutes=10)
            wrong = request.env['cham_cong.phien_kiosk'].sudo().search_count([
                ('employee_id', '=', emp.id), ('phuong_thuc', '=', 'pin'),
                ('trang_thai', '=', 'rejected'), ('thoi_gian', '>=', since),
            ])
            if wrong >= 5:
                return request.make_json_response({
                    'ok': False,
                    'message': 'Nhập sai PIN quá 5 lần. Vui lòng thử lại sau 10 phút hoặc dùng quét khuôn mặt.',
                })

        if not emp or not emp.pin or emp.pin != pin:
            request.env['cham_cong.phien_kiosk'].sudo().create({
                'employee_id': emp.id if emp else False,
                'hanh_dong': 'failed', 'phuong_thuc': 'pin', 'liveness_type': 'pin',
                'trang_thai': 'rejected', 'anh_chup': snapshot_b64 or False,
                'ip_address': ip_addr, 'thiet_bi': ua, 'ghi_chu': f'Sai Mã NV hoặc mã PIN ({code}).',
            })
            return request.make_json_response({'ok': False, 'message': 'Mã NV hoặc mã PIN không đúng.'})

        result = self._record_attendance(emp, 'pin', 'pin', snapshot_b64, do_khop=100.0)
        return request.make_json_response(result)

    @http.route('/cham-cong/api/recent', type='http', auth='public', methods=['GET'])
    def api_recent(self, **kwargs):
        tz = pytz.timezone('Asia/Ho_Chi_Minh')
        logs = request.env['cham_cong.phien_kiosk'].sudo().search([('trang_thai', '=', 'success')], order='thoi_gian desc', limit=6)
        items = []
        for lg in logs:
            local_dt = pytz.utc.localize(lg.thoi_gian).astimezone(tz)
            items.append({
                'id': lg.id,
                'ma_nv': lg.ma_nv or '',
                'name': lg.employee_id.name or '',
                'action': lg.hanh_dong,
                'action_label': 'Check-in' if lg.hanh_dong == 'check_in' else 'Check-out',
                'time': local_dt.strftime('%H:%M:%S'),
                'date': local_dt.strftime('%d/%m'),
                'liveness': {'blink': 'Chớp mắt', 'head_turn': 'Cử động đầu', 'pin': 'PIN'}.get(lg.liveness_type, ''),
            })
        return request.make_json_response({'ok': True, 'items': items})

    @http.route('/cham-cong/api/employees', type='http', auth='user', methods=['GET'])
    def api_employees(self, **kwargs):
        if not self._is_hr_admin():
            return request.make_json_response({'ok': False, 'message': 'Chỉ Admin mới có quyền xem danh sách nhân viên.'}, status=403)
        emps = request.env['hr.employee'].sudo().search([('active', '=', True)], order='barcode asc, name asc')
        return request.make_json_response({
            'ok': True,
            'items': [{
                'id': e.id,
                'ma_nv': e.barcode or f'EMP{e.id:03d}',
                'name': e.name,
                'department': e.department_id.name or '',
                'so_mau': e.so_mau_khuon_mat,
            } for e in emps],
        })

    @http.route('/cham-cong/api/enroll', type='http', auth='user', methods=['POST'], csrf=False)
    def api_enroll(self, **kwargs):
        if not self._is_hr_admin():
            return request.make_json_response({'ok': False, 'message': 'Chỉ Admin mới có quyền đăng ký khuôn mặt.'}, status=403)
        try:
            payload = json.loads(request.httprequest.get_data(as_text=True) or '{}')
        except ValueError:
            return request.make_json_response({'ok': False, 'message': 'Dữ liệu JSON không hợp lệ.'}, status=400)

        employee_id = int(payload.get('employee_id') or 0)
        samples = payload.get('samples') or []
        replace_existing = bool(payload.get('replace', True))

        emp = request.env['hr.employee'].sudo().browse(employee_id)
        if not emp.exists():
            return request.make_json_response({'ok': False, 'message': 'Không tìm thấy nhân viên.'})
        if not samples:
            return request.make_json_response({'ok': False, 'message': 'Chưa có mẫu khuôn mặt nào.'})

        km_model = request.env['cham_cong.khuon_mat'].sudo()
        valid_vecs = [s.get('descriptor') for s in samples if isinstance(s.get('descriptor'), list) and len(s.get('descriptor')) == 128]
        if not valid_vecs:
            return request.make_json_response({'ok': False, 'message': 'Vector khuôn mặt không hợp lệ (cần 128 chiều).'})

        dup_emp, dup_dist = km_model.find_duplicate_employee(valid_vecs, exclude_employee_id=emp.id)
        if dup_emp:
            dup_code = dup_emp.barcode or f'EMP{dup_emp.id:03d}'
            return request.make_json_response({
                'ok': False,
                'code': 'duplicate_face',
                'message': (
                    f'Khuôn mặt này đã được đăng ký cho nhân viên {dup_emp.name} ({dup_code}) '
                    f'(độ sai lệch: {dup_dist}). Mỗi khuôn mặt chỉ được đăng ký cho 1 nhân viên duy nhất!'
                ),
            }, status=409)

        if replace_existing:
            km_model.search([('employee_id', '=', emp.id)]).unlink()

        created = 0
        for s in samples:
            vec = s.get('descriptor') or []
            if len(vec) != 128:
                continue
            km_model.create({
                'employee_id': emp.id,
                'goc_chup': s.get('goc_chup') if s.get('goc_chup') in ('chinh_dien', 'trai', 'phai') else 'chinh_dien',
                'descriptor_json': json.dumps([round(float(x), 6) for x in vec]),
                'anh_mau': _strip_data_url(s.get('snapshot')) or False,
            })
            created += 1

        if created == 0:
            return request.make_json_response({'ok': False, 'message': 'Vector khuôn mặt không hợp lệ (cần 128 chiều).'})

        return request.make_json_response({
            'ok': True,
            'message': f'Đã lưu {created} mẫu khuôn mặt cho {emp.name}.',
            'so_mau': created,
        })

# -*- coding: utf-8 -*-
import json
import logging
import re
from datetime import timedelta

from odoo import fields, http
from odoo.http import request

_logger = logging.getLogger(__name__)

PASSWORD_RE_LETTER = re.compile(r'[A-Za-z]')
PASSWORD_RE_DIGIT = re.compile(r'\d')


def _json_body():
    try:
        return json.loads(request.httprequest.get_data(as_text=True) or '{}')
    except ValueError:
        return None


def _reply(payload, status=200):
    return request.make_json_response(payload, status=status)


class ChamCongActivationController(http.Controller):
    """Kích hoạt tài khoản nhân viên: xác nhận thông tin -> mật khẩu & PIN -> đăng ký khuôn mặt."""

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _emp_info(emp):
        shift = emp.ca_lam_viec_id
        return {
            'name': emp.name or '',
            'ma_nv': emp.barcode or f'EMP{emp.id:03d}',
            'email': emp.work_email or emp.private_email or (emp.user_id.email or ''),
            'private_email': emp.private_email or '',
            'phone': emp.mobile_phone or emp.work_phone or emp.private_phone or '',
            'birthday': emp.birthday.strftime('%d/%m/%Y') if emp.birthday else '',
            'birthday_iso': emp.birthday.strftime('%Y-%m-%d') if emp.birthday else '',
            'place_of_birth': emp.place_of_birth or '',
            'department_id': emp.department_id.id if emp.department_id else 0,
            'department': emp.department_id.name or '',
            'job': emp.job_title or emp.job_id.name or '',
            'shift': shift.display_label if shift else '',
        }

    def _get_record(self, token, allowed_states):
        rec, status = request.env['cham_cong.kich_hoat'].sudo().lookup(token)
        if status != 'ok':
            return None, status
        if rec.state not in allowed_states:
            return None, 'wrong_step'
        return rec, 'ok'

    @staticmethod
    def _error_reply(status):
        messages = {
            'invalid': 'Link kích hoạt không hợp lệ.',
            'expired': 'Link kích hoạt đã hết hạn.',
            'used': 'Tài khoản đã được kích hoạt.',
            'revoked': 'Link này đã được thay bằng link mới hơn. Hãy mở email mới nhất.',
            'rejected': 'Bạn đã báo thông tin chưa đúng. Vui lòng chờ Admin chỉnh sửa và gửi lại link.',
            'wrong_step': 'Bước này không còn hợp lệ. Hãy tải lại trang.',
        }
        return _reply({'ok': False, 'code': status, 'message': messages.get(status, 'Yêu cầu không hợp lệ.')}, status=400)

    # ------------------------------------------------------------------ page
    @http.route('/cham-cong/kich-hoat', type='http', auth='public', website=False)
    def activation_page(self, token=None, **kwargs):
        rec, status = request.env['cham_cong.kich_hoat'].sudo().lookup(token)
        depts = request.env['hr.department'].sudo().search([], order='name asc')
        values = {
            'token': token or '',
            'status': status,
            'step': 1,
            'emp': {},
            'login': '',
            'departments': [{'id': d.id, 'name': d.name} for d in depts],
        }
        if rec:
            values['emp'] = self._emp_info(rec.employee_id)
            values['login'] = rec.user_id.login or rec.email or ''
            values['step'] = rec.step_number
        return request.render('cham_cong.activation_page_template', values)

    # ------------------------------------------------------------------ steps
    @http.route('/cham-cong/api/kich-hoat/xac-nhan', type='http', auth='public', methods=['POST'], csrf=False)
    def api_confirm(self, **kwargs):
        data = _json_body()
        if data is None:
            return _reply({'ok': False, 'message': 'Dữ liệu JSON không hợp lệ.'}, 400)
        rec, status = self._get_record(data.get('token'), ('cho_xac_nhan',))
        if not rec:
            return self._error_reply(status)

        emp = rec.employee_id.sudo()
        updates = {}
        changes = []

        # Allow employee to directly fix/update their personal profile info right inside the activation link
        if 'name' in data:
            new_name = (data.get('name') or '').strip()[:120]
            if not new_name:
                return _reply({'ok': False, 'message': 'Vui lòng nhập Họ và tên.'}, 400)
            if new_name != (emp.name or ''):
                updates['name'] = new_name
                changes.append(f"Họ tên: {emp.name or '—'} → {new_name}")

        if 'phone' in data:
            new_phone = (data.get('phone') or '').strip()[:40]
            old_phone = emp.mobile_phone or emp.work_phone or ''
            if new_phone != old_phone:
                updates['mobile_phone'] = new_phone or False
                updates['work_phone'] = new_phone or False
                changes.append(f"SĐT: {old_phone or '—'} → {new_phone or '—'}")

        if 'birthday' in data:
            bday_raw = (data.get('birthday') or '').strip()
            old_bday = emp.birthday.strftime('%Y-%m-%d') if emp.birthday else ''
            if bday_raw != old_bday:
                if bday_raw:
                    try:
                        parsed_bday = fields.Date.from_string(bday_raw)
                        updates['birthday'] = parsed_bday
                        changes.append(f"Ngày sinh: {old_bday or '—'} → {bday_raw}")
                    except Exception:
                        return _reply({'ok': False, 'message': 'Ngày sinh không hợp lệ (định dạng YYYY-MM-DD).'}, 400)
                else:
                    updates['birthday'] = False

        if 'private_email' in data:
            new_pemail = (data.get('private_email') or '').strip()[:120]
            if new_pemail and '@' not in new_pemail:
                return _reply({'ok': False, 'message': 'Email cá nhân không đúng định dạng.'}, 400)
            if new_pemail != (emp.private_email or ''):
                updates['private_email'] = new_pemail or False
                changes.append(f"Email cá nhân: {emp.private_email or '—'} → {new_pemail or '—'}")

        if 'place_of_birth' in data:
            new_pob = (data.get('place_of_birth') or '').strip()[:120]
            if new_pob != (emp.place_of_birth or ''):
                updates['place_of_birth'] = new_pob or False
                changes.append(f"Nơi sinh / Địa chỉ: {emp.place_of_birth or '—'} → {new_pob or '—'}")

        if 'department_id' in data:
            raw_dept = data.get('department_id')
            dept_id = int(raw_dept) if str(raw_dept or '').isdigit() and int(raw_dept) > 0 else False
            if dept_id and not request.env['hr.department'].sudo().browse(dept_id).exists():
                dept_id = False
            if dept_id != (emp.department_id.id or False):
                updates['department_id'] = dept_id
                dept_name = request.env['hr.department'].sudo().browse(dept_id).name if dept_id else '—'
                changes.append(f"Phòng ban: {emp.department_id.name or '—'} → {dept_name}")

        if 'job_title' in data:
            new_job = (data.get('job_title') or '').strip()[:120]
            if new_job != (emp.job_title or ''):
                updates['job_title'] = new_job or False
                changes.append(f"Chức danh: {emp.job_title or '—'} → {new_job or '—'}")

        if updates:
            emp.write(updates)
            if 'name' in updates and rec.user_id:
                rec.user_id.sudo().write({'name': updates['name']})
            if changes:
                emp.message_post(
                    subject='Nhân viên tự cập nhật thông tin khi kích hoạt tài khoản',
                    body='<p>Nhân viên đã tự điều chỉnh thông tin cá nhân ở Bước 1 kích hoạt:</p><ul>'
                         + ''.join(f'<li>{c}</li>' for c in changes) + '</ul>',
                )

        rec.state = 'cho_mat_khau'
        return _reply({'ok': True, 'next': 2, 'updated': bool(changes)})

    @http.route('/cham-cong/api/kich-hoat/mat-khau', type='http', auth='public', methods=['POST'], csrf=False)
    def api_set_password(self, **kwargs):
        data = _json_body()
        if data is None:
            return _reply({'ok': False, 'message': 'Dữ liệu JSON không hợp lệ.'}, 400)
        rec, status = self._get_record(data.get('token'), ('cho_mat_khau',))
        if not rec:
            return self._error_reply(status)

        password = data.get('password') or ''
        confirm = data.get('confirm') or ''
        pin = (data.get('pin') or '').strip()
        if len(password) < 8 or not PASSWORD_RE_LETTER.search(password) or not PASSWORD_RE_DIGIT.search(password):
            return _reply({'ok': False, 'message': 'Mật khẩu cần tối thiểu 8 ký tự, gồm cả chữ và số.'}, 400)
        if password != confirm:
            return _reply({'ok': False, 'message': 'Mật khẩu nhập lại không khớp.'}, 400)
        if not (pin.isdigit() and 4 <= len(pin) <= 6):
            return _reply({'ok': False, 'message': 'Mã PIN chấm công gồm 4–6 chữ số.'}, 400)
        if pin in ('1234', '0000', '1111', '123456', '000000'):
            return _reply({'ok': False, 'message': 'PIN quá dễ đoán, hãy chọn dãy số khác.'}, 400)

        user = rec.user_id.sudo()
        user.write({'password': password})
        rec.employee_id.sudo().write({'pin': pin})
        rec.state = 'cho_khuon_mat'
        return _reply({'ok': True, 'next': 3})

    @http.route('/cham-cong/api/kich-hoat/khuon-mat', type='http', auth='public', methods=['POST'], csrf=False)
    def api_enroll_face(self, **kwargs):
        data = _json_body()
        if data is None:
            return _reply({'ok': False, 'message': 'Dữ liệu JSON không hợp lệ.'}, 400)
        rec, status = self._get_record(data.get('token'), ('cho_khuon_mat',))
        if not rec:
            return self._error_reply(status)

        samples = data.get('samples') or []
        valid = [s for s in samples
                 if isinstance(s.get('descriptor'), list) and len(s['descriptor']) == 128]
        if len(valid) < 1:
            return _reply({'ok': False, 'message': 'Chưa có mẫu khuôn mặt hợp lệ.'}, 400)

        face_model = request.env['cham_cong.khuon_mat'].sudo()
        emp = rec.employee_id.sudo()
        dup_emp, dup_dist = face_model.find_duplicate_employee([s['descriptor'] for s in valid], exclude_employee_id=emp.id)
        if dup_emp:
            return _reply({
                'ok': False, 'code': 'duplicate_face',
                'message': 'Khuôn mặt này đã được đăng ký cho một nhân viên khác. '
                           'Mỗi khuôn mặt chỉ thuộc về 1 nhân viên — vui lòng liên hệ Admin.',
            }, 409)

        face_model.search([('employee_id', '=', emp.id)]).unlink()
        created = 0
        for s in valid:
            angle = s.get('goc_chup') if s.get('goc_chup') in ('chinh_dien', 'trai', 'phai') else 'chinh_dien'
            snap = s.get('snapshot') or ''
            if ',' in snap:
                snap = snap.split(',', 1)[1]
            face_model.create({
                'employee_id': emp.id,
                'goc_chup': angle,
                'descriptor_json': json.dumps([round(float(x), 6) for x in s['descriptor']]),
                'anh_mau': snap or False,
            })
            created += 1
        rec.write({'state': 'hoan_tat', 'done_at': fields.Datetime.now()})
        return _reply({'ok': True, 'saved': created})

    @http.route('/cham-cong/api/kich-hoat/bo-qua', type='http', auth='public', methods=['POST'], csrf=False)
    def api_skip_face(self, **kwargs):
        data = _json_body()
        if data is None:
            return _reply({'ok': False, 'message': 'Dữ liệu JSON không hợp lệ.'}, 400)
        rec, status = self._get_record(data.get('token'), ('cho_khuon_mat',))
        if not rec:
            return self._error_reply(status)
        rec.write({'state': 'hoan_tat', 'done_at': fields.Datetime.now()})
        rec.employee_id.sudo().message_post(
            body='Nhân viên bỏ qua bước đăng ký khuôn mặt khi kích hoạt. Admin cần đăng ký khuôn mặt cho nhân viên.')
        return _reply({'ok': True})

    @http.route('/cham-cong/api/kich-hoat/gui-lai', type='http', auth='public', methods=['POST'], csrf=False)
    def api_resend(self, **kwargs):
        """Gửi lại email kích hoạt mới khi link cũ hết hạn (chống spam: 2 phút / lần)."""
        data = _json_body()
        if data is None:
            return _reply({'ok': False, 'message': 'Dữ liệu JSON không hợp lệ.'}, 400)
        rec, status = request.env['cham_cong.kich_hoat'].sudo().lookup(data.get('token'))
        if not rec or status not in ('expired', 'revoked'):
            return self._error_reply(status if rec else 'invalid')
        latest = request.env['cham_cong.kich_hoat'].sudo().search(
            [('employee_id', '=', rec.employee_id.id)], order='id desc', limit=1)
        if latest.last_sent and (fields.Datetime.now() - latest.last_sent) < timedelta(minutes=2):
            return _reply({'ok': False, 'message': 'Vừa gửi email xong, vui lòng chờ 2 phút rồi thử lại.'}, 429)
        user = rec.user_id.sudo()
        if not user:
            return _reply({'ok': False, 'message': 'Không tìm thấy tài khoản, hãy liên hệ Admin.'}, 400)
        res = request.env['cham_cong.email_service'].sudo().send_activation_email(rec.employee_id.sudo(), user)
        return _reply({'ok': res['ok'], 'message': res['message'] if not res['ok']
                       else 'Đã gửi email kích hoạt mới. Hãy mở email mới nhất.'})

    # ------------------------------------------------------------------ telemetry
    @http.route('/cham-cong/api/client-log', type='http', auth='public', methods=['POST'], csrf=False)
    def api_client_log(self, **kwargs):
        """Nhật ký chẩn đoán từ trình duyệt điện thoại (camera / AI) để dễ tìm lỗi."""
        data = _json_body() or {}
        page = str(data.get('page') or '')[:20]
        event = str(data.get('ev') or '')[:40]
        detail = json.dumps(data.get('data') or {}, ensure_ascii=False)[:400]
        ua = (request.httprequest.user_agent.string or '')[:120]
        _logger.info('[CLIENT-LOG] page=%s ev=%s data=%s ua=%s', page, event, detail, ua)
        return _reply({'ok': True})

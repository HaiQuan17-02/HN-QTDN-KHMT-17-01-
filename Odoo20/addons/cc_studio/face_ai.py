import base64
import hashlib
import hmac
import re
import secrets
from datetime import timedelta
import io
import json
import logging
import threading
import time
from pathlib import Path

from odoo import fields, http, models
from odoo.exceptions import AccessError, UserError
from odoo.http import request

from .portal import MOD, SHIFTS, TZ, Studio, reply

_logger = logging.getLogger(__name__)
MODEL_DIR = Path(r'D:\QTDN20_runtime\face_models')
KEY_FILE = MODEL_DIR / 'nhip_face.key'
THRESHOLD = 0.50
AI_LOCK = threading.Lock()
DETECTOR = RECOGNIZER = None


class NhipFaceTemplate(models.Model):
    _name = 'cc.studio.face_template'
    _description = 'Mẫu khuôn mặt mã hóa'
    employee = fields.Many2one('nhan_vien', required=True, index=True, ondelete='cascade')
    account = fields.Many2one('res.users', required=True, index=True, ondelete='cascade')
    encrypted_template = fields.Text(required=True)
    registered_by = fields.Many2one('res.users', required=True)
    registered_at = fields.Datetime(required=True)
    consent_recorded = fields.Boolean(required=True)


# NHIP_SELF_ENROLL_V1
class NhipFaceActivation(models.Model):
    _name = 'cc.studio.face_activation'
    _description = 'Mã kích hoạt đăng ký khuôn mặt'
    employee = fields.Many2one('nhan_vien', required=True, index=True, ondelete='cascade')
    account = fields.Many2one('res.users', required=True, ondelete='cascade')
    code_hash = fields.Char(required=True)
    issued_by = fields.Many2one('res.users', required=True, ondelete='cascade')
    expires_at = fields.Datetime(required=True)


class NhipFaceEvent(models.Model):
    _name = 'cc.studio.face_event'
    _description = 'Nhật ký xác minh khuôn mặt thành công'
    employee = fields.Many2one('nhan_vien', required=True, index=True, ondelete='cascade')
    account = fields.Many2one('res.users', required=True, ondelete='cascade')
    day = fields.Date(required=True)
    operation = fields.Selection([('in', 'Vào ca'), ('out', 'Ra ca')], required=True)
    shift = fields.Char(required=True)


def _admin(user):
    return (
        user.has_group('base.group_system')
        or user.has_group(MOD + 'group_cham_cong_quan_tri')
        or user.has_group(MOD + 'group_cham_cong_nhan_su')
    )


def _check_access():
    user = request.env.user
    if not user.has_group('base.group_user') or not (
        _admin(user) or user.has_group(MOD + 'group_cham_cong_self_service')
    ):
        raise AccessError('Bạn không có quyền sử dụng chấm công AI.')
    return user


def _own_employee(user):
    employees = request.env['nhan_vien'].sudo().search(
        [('user_id', '=', user.id)], limit=2
    )
    return employees if len(employees) == 1 else employees.browse([])


def _admin_employee(user, eid):
    if not _admin(user):
        raise AccessError('Chỉ Quản trị hoặc Nhân sự được đăng ký mẫu.')
    try:
        eid = int(eid)
    except (ValueError, TypeError):
        raise UserError('Hãy chọn nhân viên.')
    # Không sudo danh sách nhân viên của người đăng ký.
    employee = request.env['nhan_vien'].search([('id', '=', eid)], limit=1)
    if not employee:
        raise UserError('Không tìm thấy nhân viên trong phạm vi được phép.')
    return employee


def _active_employee(employee):
    if not employee or employee.trang_thai_lam_viec != 'dang_lam_viec' or not employee.user_id:
        raise UserError('Nhân viên cần có tài khoản liên kết và đang làm việc.')
    if not employee.user_id.active:
        raise UserError('Tài khoản nhân viên đã bị vô hiệu hóa.')


def _own_template(employee):
    return request.env['cc.studio.face_template'].sudo().search([
        ('employee', '=', employee.id),
        ('account', '=', employee.user_id.id),
    ], limit=2)


def _lock_employee(eid):
    request.env.cr.execute('SELECT id FROM nhan_vien WHERE id=%s FOR UPDATE', [eid])


def _cipher():
    from cryptography.fernet import Fernet
    if not KEY_FILE.is_file():
        raise UserError('Thiếu khóa mã hóa mẫu khuôn mặt. Liên hệ quản trị.')
    return Fernet(KEY_FILE.read_bytes().strip())


def _face_vector(photo):
    global DETECTOR, RECOGNIZER
    import cv2
    import numpy as np
    from PIL import Image

    if not isinstance(photo, str) or len(photo) > 1100000:
        raise UserError('Ảnh quá lớn hoặc chưa được chụp.')
    try:
        raw = base64.b64decode(photo, validate=True)
        with Image.open(io.BytesIO(raw)) as im:
            if im.format != 'JPEG' or max(im.size) > 720 or min(im.size) < 150:
                raise ValueError('invalid-image')
            rgb = np.array(im.convert('RGB'))
        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    except Exception:
        raise UserError('Ảnh không hợp lệ. Vui lòng chụp lại.')

    with AI_LOCK:
        if DETECTOR is None or RECOGNIZER is None:
            if not (MODEL_DIR / 'yunet.onnx').is_file() or not (MODEL_DIR / 'sface.onnx').is_file():
                raise UserError('Chưa cài đủ mô hình AI.')
            DETECTOR = cv2.FaceDetectorYN.create(
                str(MODEL_DIR / 'yunet.onnx'), '', (320, 320), 0.90, 0.30, 5000
            )
            RECOGNIZER = cv2.FaceRecognizerSF.create(str(MODEL_DIR / 'sface.onnx'), '')
        height, width = bgr.shape[:2]
        DETECTOR.setInputSize((width, height))
        _, faces = DETECTOR.detect(bgr)
        if faces is None or len(faces) != 1:
            raise UserError('Cần đúng một khuôn mặt trong khung hình.')
        if min(faces[0][2:4]) < 80:
            raise UserError('Khuôn mặt quá xa. Hãy tiến gần camera.')
        aligned = RECOGNIZER.alignCrop(bgr, faces[0][:-1])
        vector = RECOGNIZER.feature(aligned).reshape(-1).astype('float32').copy()

    norm = float(np.linalg.norm(vector))
    if vector.size != 128 or not np.isfinite(vector).all() or norm <= 0:
        raise UserError('AI không tạo được mẫu khuôn mặt hợp lệ.')
    return (vector / norm).astype('<f4')


def _preferred_shift(employee, day):
    if not employee:
        return 'hanh_chinh'
    env = request.env
    rows = env['cham_cong'].search([
        ('nhan_vien_id', '=', employee.id),
        ('ngay_cham_cong', '=', day),
        ('state', '=', 'nhap'),
        ('gio_vao', '!=', False),
        ('gio_ra', '=', False),
    ], limit=1)
    if rows and rows.ca_lam_viec in SHIFTS:
        return rows.ca_lam_viec
    plan = env['cc.studio.schedule'].sudo().search([
        ('employee', '=', employee.id), ('day', '=', day)
    ], limit=1)
    return plan.shift if plan and plan.shift in SHIFTS else 'hanh_chinh'


class NhipFaceController(http.Controller):
    @http.route('/cham-cong/face', type='http', auth='user', methods=['GET'])
    def face_page(self, **kw):
        user = _check_access()
        employee = _own_employee(user)
        today = (fields.Datetime.now() + TZ).date()
        admin = _admin(user)
        options = []
        if admin:
            people = request.env['nhan_vien'].search([
                ('trang_thai_lam_viec', '=', 'dang_lam_viec'),
            ], order='ho_va_ten')
            options = [
                {'id': e.id, 'name': e.ho_va_ten or 'Nhân viên',
                 'department': e.phong_ban_id.ten_don_vi or '',
                 'code': e.ma_dinh_danh or '',
                 'has_account': bool(e.user_id),
                 'account_active': bool(e.user_id and e.user_id.active)}
                for e in people
            ]
        data = {
            'csrf': request.csrf_token(),
            'admin': admin,
            'self': bool(employee),
            'self_id': employee.id if employee else 0,
            'registered': bool(employee and len(_own_template(employee)) == 1),
            'shift': _preferred_shift(employee, today),
            'today': str(today),
            'employees': options,
            'name': employee.ho_va_ten if employee else user.name,
        }
        encoded = json.dumps(data, ensure_ascii=True).replace('<', r'\u003c')
        source = Path(__file__).with_name('face_ai.html').read_text(encoding='utf-8')
        return request.make_response(source.replace('NHIP_FACE_CONTEXT_HERE', encoded), headers=[
            ('Content-Type', 'text/html; charset=utf-8'),
            ('Cache-Control', 'no-store'),
            ('X-Frame-Options', 'SAMEORIGIN'),
            ('Referrer-Policy', 'no-referrer'),
        ])

    @http.route('/cham-cong/face/api', type='http', auth='user', methods=['POST'], csrf=True)
    def face_api(self, **p):
        try:
            user = _check_access()
            op = p.get('op')
            if op not in ('enroll', 'verify', 'remove_admin', 'remove_self', 'issue_code', 'enroll_self'):
                raise UserError('Thao tác không hợp lệ.')
            with request.env.cr.savepoint():
                data = self._process(user, op, p)
            return reply(data)
        except (AccessError, UserError) as exc:
            return reply({'error': str(exc)})
        except Exception:
            _logger.exception('NHIP AI: thao tác khuôn mặt không hoàn tất')
            return reply({'error': 'Không hoàn tất xác minh. Hãy kiểm tra mô hình AI và thử lại.'})

    def _process(self, user, op, p):
        env = request.env
        templates = env['cc.studio.face_template'].sudo()
        activations = env['cc.studio.face_activation'].sudo()

        if op in ('enroll', 'remove_admin', 'issue_code'):
            employee = _admin_employee(user, p.get('employee'))
        else:
            employee = _own_employee(user)
            if not employee:
                raise UserError('Tài khoản chưa liên kết duy nhất một hồ sơ nhân viên.')

        if op == 'remove_admin' or op == 'remove_self':
            _lock_employee(employee.id)
            domain = [('employee', '=', employee.id)]
            if op == 'remove_self':
                domain.append(('account', '=', user.id))
            templates.search(domain).unlink()
            activations.search(domain).unlink()
            return {'ok': True, 'message': 'Đã xóa mẫu khuôn mặt.'}

        _active_employee(employee)
        last = float(request.session.get('nhip_face_last') or 0)
        if time.time() - last < 2:
            raise UserError('Vui lòng đợi một chút trước khi thử lại.')
        request.session['nhip_face_last'] = time.time()

        if op == 'issue_code':
            _lock_employee(employee.id)
            if templates.search_count([('employee', '=', employee.id)]):
                raise UserError('Nhân viên đã có mẫu khuôn mặt. Quản trị có thể thay thế mẫu trực tiếp.')
            matches = env['nhan_vien'].sudo().search(
                [('user_id', '=', employee.user_id.id)], limit=2
            )
            if len(matches) != 1 or matches.id != employee.id:
                raise UserError('Tài khoản nhân viên liên kết nhiều hồ sơ.')
            code = secrets.token_hex(6).upper()
            activations.search([('employee', '=', employee.id)]).unlink()
            activations.create({
                'employee': employee.id,
                'account': employee.user_id.id,
                'code_hash': hashlib.sha256(code.encode('ascii')).hexdigest(),
                'issued_by': user.id,
                'expires_at': fields.Datetime.now() + timedelta(minutes=10),
            })
            return {
                'ok': True,
                'message': 'Mã đăng ký cho ' + (employee.ho_va_ten or 'nhân viên') + ': ' + code + ' (dùng một lần, hiệu lực 10 phút).',
            }

        if op == 'enroll_self':
            # Only the signed-in employee may enroll, with a fresh HR-issued code.
            if p.get('consent') != '1':
                raise UserError('Bạn cần đồng ý đăng ký mẫu khuôn mặt.')
            code = str(p.get('code') or '').strip().upper()
            if not re.fullmatch(r'[0-9A-F]{12}', code):
                raise UserError('Mã đăng ký không hợp lệ.')
            _lock_employee(employee.id)
            if templates.search_count([('employee', '=', employee.id)]):
                raise UserError('Bạn đã có mẫu khuôn mặt. Hãy liên hệ Nhân sự để thay đổi.')
            entry = activations.search([
                ('employee', '=', employee.id),
                ('account', '=', user.id),
            ], limit=2)
            expected = hashlib.sha256(code.encode('ascii')).hexdigest()
            if (len(entry) != 1 or not entry.expires_at
                or entry.expires_at <= fields.Datetime.now()
                or not hmac.compare_digest(entry.code_hash or '', expected)
                or not entry.issued_by.active or not _admin(entry.issued_by)):
                raise UserError('Mã đăng ký sai, đã hết hạn hoặc đã được sử dụng.')
            vector = _face_vector(p.get('photo', ''))
            token = _cipher().encrypt(vector.tobytes()).decode('ascii')
            templates.create({
                'employee': employee.id,
                'account': user.id,
                'encrypted_template': token,
                'registered_by': entry.issued_by.id,
                'registered_at': fields.Datetime.now(),
                'consent_recorded': True,
            })
            entry.unlink()
            return {'ok': True, 'message': 'Đã đăng ký khuôn mặt. Hãy chụp lại để chấm công.'}

        if op == 'enroll':
            if p.get('consent') != '1':
                raise UserError('Cần xác minh danh tính và ghi nhận sự đồng ý.')
            # Chỉ đăng ký cho tài khoản tương ứng đúng một hồ sơ.
            matches = env['nhan_vien'].sudo().search(
                [('user_id', '=', employee.user_id.id)], limit=2
            )
            if len(matches) != 1 or matches.id != employee.id:
                raise UserError('Tài khoản nhân viên liên kết nhiều hồ sơ.')
            vector = _face_vector(p.get('photo', ''))
            token = _cipher().encrypt(vector.tobytes()).decode('ascii')
            _lock_employee(employee.id)
            old = templates.search([('employee', '=', employee.id)])
            if old and p.get('replace') != '1':
                raise UserError('Đã có mẫu. Cần xác nhận thay thế mẫu cũ.')
            vals = {
                'employee': employee.id,
                'account': employee.user_id.id,
                'encrypted_template': token,
                'registered_by': user.id,
                'registered_at': fields.Datetime.now(),
                'consent_recorded': True,
            }
            if old:
                old.unlink()
            templates.create(vals)
            activations.search([('employee', '=', employee.id)]).unlink()
            return {'ok': True, 'message': 'Đã đăng ký mẫu khuôn mặt.'}

        action = p.get('action')
        shift = p.get('shift')
        if action not in ('in', 'out') or shift not in SHIFTS:
            raise UserError('Chọn thao tác và ca làm việc hợp lệ.')

        vector = _face_vector(p.get('photo', ''))
        _lock_employee(employee.id)
        template = _own_template(employee)
        if len(template) != 1 or not template.consent_recorded:
            raise UserError('Bạn chưa đăng ký mẫu khuôn mặt.')

        import numpy as np
        from cryptography.fernet import InvalidToken
        try:
            reference = np.frombuffer(
                _cipher().decrypt(template.encrypted_template.encode('ascii')),
                dtype='<f4'
            )
        except (InvalidToken, ValueError):
            raise UserError('Mẫu khuôn mặt không đọc được. Liên hệ quản trị.')
        if reference.size != vector.size or not np.isfinite(reference).all():
            raise UserError('Mẫu khuôn mặt cần đăng ký lại.')
        score = float(np.dot(vector, reference))
        if not np.isfinite(score) or score < THRESHOLD:
            raise UserError('Khuôn mặt không khớp. Hãy chụp lại hoặc gửi đơn bổ sung công.')

        # Tái sử dụng kiểm tra ngày, lịch phân ca, trạng thái và quyền của Nhịp.
        # Không lấy ID nhân viên hoặc ngày từ trình duyệt khi ghi công.
        today = (fields.Datetime.now() + TZ).date()
        result = Studio()._handle({
            'op': action, 'emp': str(employee.id),
            'day': str(today), 'shift': shift, 'note': '',
        })
        if isinstance(result, dict) and result.get('error'):
            raise UserError(str(result['error']))
        env['cc.studio.face_event'].sudo().create({
            'employee': employee.id,
            'account': user.id,
            'day': today,
            'operation': action,
            'shift': shift,
            'fbi_photo': _cipher().encrypt(
                base64.b64decode(p['photo'], validate=True)
            ).decode('ascii'),
        })
        return {'ok': True, 'message': 'Xác minh thành công, đã ' + (
            'vào ca.' if action == 'in' else 'ra ca.'
        )}


# FBI_FACE_HISTORY_V1

class FbiFaceHistory(models.Model):
    _inherit = 'cc.studio.face_event'

    fbi_photo = fields.Text(
        string='Anh cham cong ma hoa',
        groups='base.group_system',
        copy=False
    )


class FbiFaceHistoryController(http.Controller):

    def _require_admin(self):
        u = request.env.user
        if not (
            u.active
            and u.has_group('base.group_user')
            and u.has_group('base.group_system')
        ):
            raise AccessError('Chi Admin duoc xem anh cham cong.')

    @http.route(
        '/cham-cong/face-history',
        type='http', auth='user', methods=['GET']
    )
    def history(self, **kw):
        self._require_admin()
        source = Path(__file__).with_name(
            'face_history.html'
        ).read_text(encoding='utf-8')

        return request.make_response(source, headers=[
            ('Content-Type', 'text/html; charset=utf-8'),
            ('Cache-Control', 'no-store'),
            ('X-Frame-Options', 'SAMEORIGIN'),
            ('X-Content-Type-Options', 'nosniff'),
            ('Referrer-Policy', 'no-referrer'),
        ])

    @http.route(
        '/cham-cong/face-history/data',
        type='http', auth='user', methods=['GET']
    )
    def history_data(self, day='', **kw):
        self._require_admin()

        try:
            selected = fields.Date.to_date(day)
            if not selected:
                raise ValueError()
        except (ValueError, TypeError):
            selected = (fields.Datetime.now() + TZ).date()

        events = request.env[
            'cc.studio.face_event'
        ].sudo().search(
            [('day', '=', selected)],
            order='create_date desc'
        )

        rows = []
        for r in events:
            e = r.employee
            rows.append({
                'id': r.id,
                'name': e.ho_va_ten or '',
                'code': e.ma_dinh_danh or '',
                'team': e.phong_ban_id.ten_don_vi or '',
                'operation': r.operation,
                'shift': r.shift,
                'time': (
                    r.create_date + TZ
                ).strftime('%H:%M:%S'),
                'photo': bool(r.fbi_photo),
            })

        _logger.info(
            'FBI face history: admin=%s day=%s',
            request.env.uid, selected
        )

        return request.make_response(
            json.dumps({'rows': rows}, ensure_ascii=False),
            headers=[
                ('Content-Type', 'application/json; charset=utf-8'),
                ('Cache-Control', 'no-store'),
            ]
        )

    @http.route(
        '/cham-cong/face-history/image/<int:eid>',
        type='http', auth='user', methods=['GET']
    )
    def history_image(self, eid, **kw):
        self._require_admin()

        r = request.env[
            'cc.studio.face_event'
        ].sudo().browse(eid).exists()

        if not r or not r.fbi_photo:
            return request.not_found()

        try:
            raw = _cipher().decrypt(
                r.fbi_photo.encode('ascii')
            )
        except Exception:
            return request.not_found()

        _logger.info(
            'FBI face image viewed: admin=%s event=%s',
            request.env.uid, eid
        )

        return request.make_response(raw, headers=[
            ('Content-Type', 'image/jpeg'),
            ('Cache-Control', 'private, no-store'),
            ('X-Content-Type-Options', 'nosniff'),
        ])

# -*- coding: utf-8 -*-
import logging

from odoo import api, fields, models

_logger = logging.getLogger(__name__)


class NotificationService(models.AbstractModel):
    """
    Dịch vụ thông báo dùng chung cho Telegram và Email.
    Truy cập qua: self.env['notification.service']

    Cấu hình lưu trong ir.config_parameter (không hardcode):
        telegram_bot_token          – Token của Telegram Bot
        telegram_chat_id            – Chat ID mặc định của HR/Admin
        telegram_enabled            – Bật/tắt gửi Telegram
        notification_hr_email       – Email HR/Admin nhận cảnh báo
        email_notification_enabled  – Bật/tắt gửi Email
    """
    _name = 'notification.service'
    _description = 'Notification Service for Telegram and Email'

    # ------------------------------------------------------------------
    # Cấu hình
    # ------------------------------------------------------------------
    @api.model
    def _get_param(self, key, legacy_key=None, default=''):
        """Đọc tham số hệ thống, có fallback sang tên tham số cũ (payroll.*)."""
        ICP = self.env['ir.config_parameter'].sudo()
        value = (ICP.get_param(key) or '').strip()
        if not value and legacy_key:
            value = (ICP.get_param(legacy_key) or '').strip()
        return value or default

    @api.model
    def _is_enabled(self, key, legacy_key=None):
        value = self._get_param(key, legacy_key=legacy_key, default='False')
        return value.lower() in ('true', '1', 'yes')

    @api.model
    def _get_telegram_config(self):
        return {
            'enabled': self._is_enabled('telegram_enabled', 'payroll.telegram_tu_dong_gui'),
            'token': self._get_param('telegram_bot_token', 'payroll.telegram_bot_token'),
            'chat_id': self._get_param('telegram_chat_id', 'payroll.telegram_default_chat_id'),
        }

    @api.model
    def _get_email_config(self):
        return {
            'enabled': self._is_enabled('email_notification_enabled'),
            'hr_email': self._get_param('notification_hr_email'),
        }

    # ------------------------------------------------------------------
    # Telegram
    # ------------------------------------------------------------------
    @api.model
    def send_telegram_message(self, message, chat_id=None):
        """
        Gửi tin nhắn Telegram. Không raise exception — trả về dict kết quả.

        Input:
            message (str) – Nội dung tin nhắn
            chat_id (str) – Chat ID người nhận; bỏ trống sẽ dùng telegram_chat_id (HR/Admin)
        Output:
            {'ok': bool, 'error': str hoặc None}
        """
        try:
            config = self._get_telegram_config()
            if not config['enabled']:
                _logger.info('[Notification] Telegram đang tắt (telegram_enabled=False), bỏ qua.')
                return {'ok': False, 'error': 'Telegram notification đang tắt.', 'skipped': True}

            target_chat_id = (chat_id or config['chat_id'] or '').strip()
            result = self.env['telegram.service']._send_message(
                config['token'], target_chat_id, message,
            )
            if not result.get('ok'):
                _logger.warning('[Notification] Gửi Telegram thất bại: %s', result.get('error'))
            return result
        except Exception as exc:  # noqa: BLE001 — không được làm crash Odoo
            _logger.error('[Notification] Lỗi không xác định khi gửi Telegram: %s', exc)
            return {'ok': False, 'error': str(exc)}

    # ------------------------------------------------------------------
    # Email
    # ------------------------------------------------------------------
    @api.model
    def send_email_notification(self, subject, body, email_to):
        """
        Gửi email qua hệ thống mail của Odoo (mail.mail).
        Không raise exception — trả về dict kết quả.

        Input:
            subject  (str) – Tiêu đề email
            body     (str) – Nội dung dạng text (sẽ được bọc <pre> để giữ format)
            email_to (str) – Địa chỉ email người nhận
        Output:
            {'ok': bool, 'error': str hoặc None}
        """
        try:
            config = self._get_email_config()
            if not config['enabled']:
                _logger.info('[Notification] Email đang tắt (email_notification_enabled=False), bỏ qua.')
                return {'ok': False, 'error': 'Email notification đang tắt.', 'skipped': True}

            email_to = (email_to or '').strip()
            if not email_to:
                return {'ok': False, 'error': 'Chưa có địa chỉ email người nhận.'}
            if not subject or not body:
                return {'ok': False, 'error': 'Thiếu tiêu đề hoặc nội dung email.'}

            body_html = (
                '<pre style="font-family: Arial, sans-serif; font-size: 13px; '
                'white-space: pre-wrap;">%s</pre>' % body
            )
            mail = self.env['mail.mail'].sudo().create({
                'subject': subject,
                'body_html': body_html,
                'email_to': email_to,
                'auto_delete': False,
            })
            mail.send(raise_exception=False)
            if mail.exists() and mail.state == 'exception':
                msg = mail.failure_reason or 'Gửi email thất bại (không rõ nguyên nhân).'
                _logger.warning('[Notification] Gửi email tới %s thất bại: %s', email_to, msg)
                return {'ok': False, 'error': msg}
            _logger.info('[Notification] Đã gửi email "%s" tới %s.', subject, email_to)
            return {'ok': True, 'error': None}
        except Exception as exc:  # noqa: BLE001 — không được làm crash Odoo
            _logger.error('[Notification] Lỗi không xác định khi gửi email: %s', exc)
            return {'ok': False, 'error': str(exc)}

    # ------------------------------------------------------------------
    # Email bằng Mail Template (HTML) — dùng cho cảnh báo đi muộn
    # ------------------------------------------------------------------
    LATE_ATTENDANCE_TEMPLATE_NAME = 'Cảnh báo chấm công muộn'

    @api.model
    def send_late_attendance_email(self, attendance_record, email_to=None):
        """
        Gửi email cảnh báo đi muộn bằng Email Template HTML
        "Cảnh báo chấm công muộn" (tạo trên giao diện Odoo, model cham_cong).

        Input:
            attendance_record – bản ghi cham_cong (đúng model của template)
            email_to          – email người nhận; bỏ trống dùng notification_hr_email
        Output:
            {'ok': bool, 'error': str hoặc None, 'skipped': bool (khi kênh email tắt)}
        Không raise exception — lỗi chỉ ghi log.
        """
        try:
            config = self._get_email_config()
            if not config['enabled']:
                _logger.info('[Notification] Email đang tắt, bỏ qua cảnh báo đi muộn qua template.')
                return {'ok': False, 'error': 'Email notification đang tắt.', 'skipped': True}

            # Tìm template theo đúng tên đã tạo trên giao diện
            template = self.env['mail.template'].sudo().search([
                ('name', '=', self.LATE_ATTENDANCE_TEMPLATE_NAME),
            ], limit=1)
            if not template:
                msg = ('Không tìm thấy Email Template "%s". '
                       'Vào Settings → Technical → Email → Templates để kiểm tra.'
                       % self.LATE_ATTENDANCE_TEMPLATE_NAME)
                _logger.error('[Notification] %s', msg)
                return {'ok': False, 'error': msg}

            # Template chưa cấu hình email_to → truyền qua email_values
            email_values = {}
            target_email = (email_to or config['hr_email'] or '').strip()
            if target_email:
                email_values['email_to'] = target_email
            elif not template.email_to and not template.partner_to:
                msg = ('Template "%s" chưa có Người nhận và hệ thống chưa cấu hình '
                       'notification_hr_email.' % self.LATE_ATTENDANCE_TEMPLATE_NAME)
                _logger.warning('[Notification] %s', msg)
                return {'ok': False, 'error': msg}

            # QUAN TRỌNG: truyền ID của bản ghi cham_cong (đúng model của template)
            mail_id = template.sudo().send_mail(
                attendance_record.id,
                force_send=True,
                email_values=email_values or None,
            )
            mail = self.env['mail.mail'].sudo().browse(mail_id)
            if mail.exists() and mail.state == 'exception':
                msg = mail.failure_reason or 'Gửi email template thất bại (không rõ nguyên nhân).'
                _logger.warning('[Notification] Email template đi muộn gửi lỗi: %s', msg)
                return {'ok': False, 'error': msg}

            _logger.info('[Notification] Đã gửi email HTML "Cảnh báo chấm công muộn" (mail_id=%s).', mail_id)
            return {'ok': True, 'error': None}
        except Exception as exc:  # noqa: BLE001 — không được làm crash Odoo
            _logger.error('[Notification] Lỗi khi gửi email template đi muộn: %s', exc)
            return {'ok': False, 'error': str(exc)}

    # ------------------------------------------------------------------
    # Gửi cả hai kênh
    # ------------------------------------------------------------------
    @api.model
    def send_both_notifications(self, subject, message, email_to=None, chat_id=None):
        """
        Gửi đồng thời Telegram và Email.
        email_to bỏ trống sẽ dùng notification_hr_email (HR/Admin).

        Output:
            {'telegram': {...}, 'email': {...}}
        """
        telegram_result = self.send_telegram_message(message, chat_id=chat_id)
        target_email = email_to or self._get_email_config()['hr_email']
        email_result = self.send_email_notification(subject, message, target_email)
        return {'telegram': telegram_result, 'email': email_result}

    # ------------------------------------------------------------------
    # Nhật ký
    # ------------------------------------------------------------------
    @api.model
    def log_notification(self, loai, nguoi_nhan, noi_dung, result, bang_luong_id=None,
                         event_code=None, rule=None, record=None):
        """Ghi nhật ký gửi thông báo vào thong_bao_log (không raise)."""
        try:
            if result.get('skipped'):
                trang_thai = 'bo_qua'
            else:
                trang_thai = 'da_gui' if result.get('ok') else 'loi'
            vals = {
                'bang_luong_id': bang_luong_id,
                'loai_thong_bao': loai,
                'nguoi_nhan': nguoi_nhan,
                'noi_dung': noi_dung,
                'trang_thai': trang_thai,
                'ngay_gui': fields.Datetime.now(),
                'loi': result.get('error'),
                'event_code': event_code,
                'rule_id': rule.id if rule else False,
            }
            if record is not None and record.exists():
                vals['record_model'] = record._name
                vals['record_res_id'] = record.id
                if record._name == 'bang_luong' and not bang_luong_id:
                    vals['bang_luong_id'] = record.id
            self.env['thong_bao_log'].sudo().create(vals)
        except Exception as exc:  # noqa: BLE001
            _logger.error('[Notification] Không ghi được nhật ký thông báo: %s', exc)

    # ==================================================================
    # HỆ THỐNG QUY TẮC THÔNG BÁO (notification.rule)
    # Sự kiện nghiệp vụ → tìm rule → gửi email theo template + Telegram.
    # Code nghiệp vụ chỉ hard-code event_code, KHÔNG hard-code template.
    # ==================================================================
    @api.model
    def send_email_by_template(self, record, template, email_to=None, extra_email_values=None):
        """
        Gửi email bằng mail.template.send_mail() — KHÔNG dùng mail.mail plain text.

        Input:
            record   – bản ghi nghiệp vụ (phải cùng model với template)
            template – bản ghi mail.template
            email_to – nếu có sẽ truyền qua email_values (đè người nhận của template)
        Output: True/False. Không raise — mọi lỗi ghi log.
        """
        try:
            if record is None or not record.exists():
                _logger.warning('[Notification] Bản ghi không tồn tại, bỏ qua gửi email template.')
                return False
            if template is None or not template.exists():
                _logger.warning('[Notification] Template không tồn tại, bỏ qua gửi email.')
                return False
            # Template phải đúng model với record — sai model thì không gửi
            if template.model != record._name:
                _logger.error(
                    '[Notification] Template model %s không khớp record model %s (template "%s").',
                    template.model, record._name, template.name,
                )
                return False
            config = self._get_email_config()
            if not config['enabled']:
                _logger.info('[Notification] Email đang tắt (email_notification_enabled=False), bỏ qua.')
                return False

            email_values = dict(extra_email_values or {})
            if email_to:
                email_values['email_to'] = email_to
            elif not template.email_to and not template.partner_to and not email_values.get('email_to'):
                _logger.warning(
                    '[Notification] Template "%s" chưa có người nhận và không có email_to — bỏ qua.',
                    template.name,
                )
                return False

            mail_id = template.sudo().send_mail(
                record.id,
                force_send=True,
                email_values=email_values or None,
            )
            mail = self.env['mail.mail'].sudo().browse(mail_id)
            if mail.exists() and mail.state == 'exception':
                _logger.error('[Notification] Email template "%s" gửi lỗi: %s',
                              template.name, mail.failure_reason)
                return False
            _logger.info('[Notification] Đã gửi email theo template "%s" cho %s#%s.',
                         template.name, record._name, record.id)
            return True
        except Exception:  # noqa: BLE001 — không được làm crash Odoo
            _logger.exception('[Notification] Lỗi khi gửi email theo template.')
            return False

    @api.model
    def _get_notification_rules(self, event_code):
        """Tìm các quy tắc thông báo đang kích hoạt cho sự kiện."""
        return self.env['notification.rule'].sudo().search([
            ('event_code', '=', event_code),
            ('active', '=', True),
        ])

    @api.model
    def _find_employee_email(self, record):
        """Tìm email nhân viên liên quan trên record một cách linh hoạt."""
        for emp_field in ('nhan_vien_id', 'employee_id'):
            employee = getattr(record, emp_field, None)
            if employee:
                for email_field in ('email', 'work_email'):
                    email = getattr(employee, email_field, None)
                    if email:
                        return email.strip()
        return ''

    @api.model
    def _get_email_recipients(self, rule, record, email_to=None):
        """Xác định danh sách email người nhận theo cấu hình của rule."""
        # email_to truyền trực tiếp luôn được ưu tiên cao nhất
        if email_to:
            return email_to.strip()

        hr_email = self._get_email_config()['hr_email']
        if rule.recipient_type == 'fixed':
            return (rule.email_to or '').strip()
        if rule.recipient_type == 'hr':
            return (hr_email or rule.email_to or '').strip()
        if rule.recipient_type == 'employee':
            emp_email = self._find_employee_email(record)
            if not emp_email:
                _logger.warning(
                    '[Notification] Rule "%s": không tìm được email nhân viên trên %s#%s.',
                    rule.name, record._name, record.id,
                )
            return emp_email
        if rule.recipient_type == 'both':
            emp_email = self._find_employee_email(record)
            emails = [e for e in [hr_email, emp_email] if e]
            if not emp_email:
                _logger.warning(
                    '[Notification] Rule "%s": không tìm được email nhân viên trên %s#%s.',
                    rule.name, record._name, record.id,
                )
            return ','.join(emails)
        return ''

    @api.model
    def send_notification_by_event(self, event_code, record, telegram_message=None,
                                   email_to=None, extra_email_values=None):
        """
        Điểm vào duy nhất cho thông báo nghiệp vụ:
        Sự kiện → tìm notification.rule → gửi Telegram (text) + Email (mail.template HTML).

        Return: True nếu ít nhất một kênh gửi thành công.
        Không raise — mọi lỗi chỉ ghi log + nhật ký thông báo.
        """
        rules = self._get_notification_rules(event_code)
        if not rules:
            _logger.warning('[Notification] Không có quy tắc thông báo nào active cho sự kiện "%s".',
                            event_code)
            return False

        any_success = False
        for rule in rules:
            # ---- Kênh Telegram: gửi text như cũ ----
            if rule.telegram_enabled and telegram_message:
                tg_result = self.send_telegram_message(telegram_message)
                if tg_result.get('ok'):
                    any_success = True
                self.log_notification(
                    'telegram', self._get_telegram_config()['chat_id'], telegram_message,
                    tg_result, event_code=event_code, rule=rule, record=record,
                )

            # ---- Kênh Email: bắt buộc qua mail.template ----
            if rule.email_enabled:
                if not rule.email_template_id:
                    self.log_notification(
                        'email', '', telegram_message or '',
                        {'ok': False, 'skipped': True,
                         'error': 'Quy tắc "%s" bật Gửi Email nhưng chưa chọn Mẫu email.' % rule.name},
                        event_code=event_code, rule=rule, record=record,
                    )
                    _logger.warning('[Notification] Rule "%s" chưa chọn mẫu email — bỏ qua kênh email.',
                                    rule.name)
                    continue
                recipients = self._get_email_recipients(rule, record, email_to=email_to)
                if not recipients:
                    self.log_notification(
                        'email', '', telegram_message or '',
                        {'ok': False, 'error': 'Không xác định được email người nhận.'},
                        event_code=event_code, rule=rule, record=record,
                    )
                    continue
                ok = self.send_email_by_template(
                    record, rule.email_template_id,
                    email_to=recipients, extra_email_values=extra_email_values,
                )
                if ok:
                    any_success = True
                self.log_notification(
                    'email', recipients,
                    '[Template: %s]\n%s' % (rule.email_template_id.name, telegram_message or ''),
                    {'ok': ok, 'error': None if ok else 'Gửi email theo template thất bại — xem log server.'},
                    event_code=event_code, rule=rule, record=record,
                )
        return any_success

# -*- coding: utf-8 -*-
import logging
import os
from urllib.parse import quote

from odoo import api, fields, models

_logger = logging.getLogger(__name__)

PUBLIC_URL_FILE = os.path.expanduser('~/.ttdn_public_url')


class EmailService(models.AbstractModel):
    _name = 'cham_cong.email_service'
    _description = 'Dịch vụ gửi email dùng chung (EmailService)'

    @api.model
    def get_base_url(self):
        """Ưu tiên link công khai đang hoạt động do scripts/tunnel.sh ghi, sau đó mới tới web.base.url."""
        try:
            with open(PUBLIC_URL_FILE, encoding='utf-8') as fh:
                url = fh.read().strip()
            if url.startswith('http'):
                return url.rstrip('/')
        except OSError:
            pass
        return (self.env['ir.config_parameter'].sudo().get_str('web.base.url') or 'http://localhost:8069').rstrip('/')

    @api.model
    def get_default_from(self):
        icp = self.env['ir.config_parameter'].sudo()
        return icp.get_str('mail.default.from') or self.env.company.email or 'haiquanai1@gmail.com'

    @api.model
    def get_active_mail_server(self):
        return self.env['ir.mail_server'].sudo().search([('active', '=', True)], order='sequence asc, id asc', limit=1)

    @api.model
    def _wrap_html(self, title, content_html, cta_label=None, cta_url=None, footer_note=''):
        cta_block = ''
        if cta_label and cta_url:
            cta_block = f"""
                <div style="text-align:center;margin:24px 0;">
                    <a href="{cta_url}"
                       style="display:inline-block;background:#059669;color:#ffffff;text-decoration:none;
                              font-weight:700;font-size:15px;padding:12px 26px;border-radius:10px;">
                        {cta_label}
                    </a>
                </div>
                <p style="font-size:12px;color:#64748b;word-break:break-all;">
                    Hoặc copy đường dẫn sau vào trình duyệt:<br/>
                    <a href="{cta_url}" style="color:#2563eb;">{cta_url}</a>
                </p>
            """
        return f"""
            <div style="font-family:'Segoe UI',Arial,sans-serif;background:#f8fafc;padding:24px;">
                <div style="max-width:560px;margin:0 auto;background:#ffffff;border:1px solid #e2e8f0;border-radius:14px;overflow:hidden;">
                    <div style="background:#0f172a;color:#ffffff;padding:18px 24px;">
                        <div style="font-size:13px;color:#94a3b8;letter-spacing:0.4px;text-transform:uppercase;">EmployeeManagement ERP</div>
                        <h2 style="margin:4px 0 0;font-size:20px;font-weight:700;">{title}</h2>
                    </div>
                    <div style="padding:22px 24px;color:#1e293b;font-size:14px;line-height:1.6;">
                        {content_html}
                        {cta_block}
                        <hr style="border:none;border-top:1px solid #e2e8f0;margin:20px 0;"/>
                        <p style="margin:0;color:#64748b;font-size:12px;">{footer_note or 'Email tự động từ hệ thống Chấm công &amp; Tính lương. Vui lòng không trả lời email này.'}</p>
                    </div>
                </div>
            </div>
        """

    @api.model
    def send_email(self, email_to, subject, body_html, raise_on_error=False):
        """Gửi email ngay qua Gmail SMTP đã cấu hình."""
        server = self.get_active_mail_server()
        vals = {
            'subject': subject,
            'email_from': self.get_default_from(),
            'email_to': (email_to or '').strip(),
            'body_html': body_html,
            'auto_delete': False,
        }
        if server:
            vals['mail_server_id'] = server.id
        mail = self.env['mail.mail'].sudo().create(vals)

        if not server:
            return {
                'ok': False, 'mail_id': mail.id, 'state': mail.state,
                'message': 'Chưa cấu hình máy chủ SMTP đang hoạt động. Email đã lưu trong hàng đợi.',
            }
        try:
            mail.send(raise_exception=True)
            return {'ok': True, 'mail_id': mail.id, 'state': mail.state,
                    'message': f'Đã gửi email thành công tới {email_to}.'}
        except Exception as exc:
            _logger.exception('EmailService failed sending to %s', email_to)
            if raise_on_error:
                raise
            return {'ok': False, 'mail_id': mail.id, 'state': mail.state,
                    'message': f'Gửi email thất bại: {exc}'}

    @api.model
    def _build_token_url(self, user, signup_type='reset'):
        """Link đặt lại mật khẩu chuẩn của Odoo (dùng cho luồng Quên mật khẩu)."""
        partner = user.sudo().partner_id
        partner.signup_prepare(signup_type=signup_type)
        urls = partner._get_signup_url_for_action()
        url = urls.get(partner.id) or f"{self.get_base_url()}/web/reset_password"
        # Odoo dựng link theo web.base.url; ép về link công khai đang hoạt động.
        base_param = (self.env['ir.config_parameter'].sudo().get_str('web.base.url') or '').rstrip('/')
        live = self.get_base_url()
        if base_param and url.startswith(base_param):
            url = live + url[len(base_param):]
        return url

    @api.model
    def send_activation_email(self, employee, user):
        """Gửi email kích hoạt: xác nhận thông tin -> đặt mật khẩu -> đăng ký khuôn mặt."""
        rec = self.env['cham_cong.kich_hoat'].sudo().issue(employee, user)
        activation_url = rec.get_url()
        email = (user.email or user.login or '').strip()
        code = employee.barcode or f'EMP{employee.id:03d}'
        content = f"""
            <p>Xin chào <strong>{employee.name}</strong> ({code}),</p>
            <p>Quản trị viên đã tạo tài khoản <strong>Nhân viên</strong> cho bạn trên hệ thống ERP
               <strong>Chấm công &amp; Tính lương</strong>.</p>
            <div style="background:#f1f5f9;border-radius:8px;padding:12px 14px;margin:12px 0;">
                <div><strong>Email đăng nhập:</strong> {email}</div>
                <div><strong>Phòng ban:</strong> {employee.department_id.name or '-'}</div>
            </div>
            <p>Nhấn nút bên dưới để kích hoạt tài khoản. Bạn sẽ lần lượt:</p>
            <ol style="margin:0 0 8px 18px;padding:0;">
                <li><strong>Xác nhận thông tin cá nhân</strong> đã đúng chưa</li>
                <li><strong>Tự đặt mật khẩu</strong> và mã PIN chấm công</li>
                <li><strong>Đăng ký khuôn mặt</strong> để chấm công trên điện thoại</li>
            </ol>
            <p style="color:#b45309;font-size:13px;">Link có hiệu lực <strong>7 ngày</strong>. Hãy mở bằng
               <strong>Safari / Chrome</strong> (không mở trong Zalo) để dùng được camera.</p>
        """
        body_html = self._wrap_html(
            title='Kích hoạt tài khoản nhân viên',
            content_html=content,
            cta_label='Kích hoạt tài khoản',
            cta_url=activation_url,
            footer_note='Nếu bạn không yêu cầu tài khoản này, vui lòng bỏ qua email hoặc liên hệ bộ phận Nhân sự.',
        )
        res = self.send_email(email, f'[{code}] Kích hoạt tài khoản EmployeeManagement', body_html)
        rec.last_sent = fields.Datetime.now()
        res['url'] = activation_url
        res['activation_id'] = rec.id
        return res

    @api.model
    def send_password_reset_email(self, user):
        """Gửi email đặt lại mật khẩu khi người dùng quên mật khẩu."""
        email = (user.email or user.login or '').strip()
        reset_url = self._build_token_url(user, signup_type='reset')
        content = f"""
            <p>Xin chào <strong>{user.name}</strong>,</p>
            <p>Chúng tôi nhận được yêu cầu <strong>đặt lại mật khẩu</strong> cho tài khoản
               <strong>{user.login}</strong> trên hệ thống <strong>EmployeeManagement</strong>.</p>
            <p>Nhấn nút bên dưới để tạo mật khẩu mới (link có hiệu lực 24 giờ):</p>
        """
        body_html = self._wrap_html(
            title='Đặt lại mật khẩu',
            content_html=content,
            cta_label='Đặt lại mật khẩu mới',
            cta_url=reset_url,
            footer_note='Nếu bạn không thực hiện yêu cầu này, mật khẩu hiện tại của bạn vẫn an toàn.',
        )
        res = self.send_email(email, '[EmployeeManagement] Yêu cầu đặt lại mật khẩu', body_html)
        res['url'] = reset_url
        return res

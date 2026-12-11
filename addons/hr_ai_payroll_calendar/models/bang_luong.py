# -*- coding: utf-8 -*-
import logging
import pytz
from datetime import datetime
from odoo import models, fields, api, _
from odoo.exceptions import UserError, ValidationError

_logger = logging.getLogger(__name__)

class BangLuong(models.Model):
    _inherit = 'bang_luong'

    email_da_gui = fields.Boolean(
        string='Đã gửi email phiếu lương',
        readonly=True,
        default=False,
        copy=False
    )
    ngay_gui_email = fields.Datetime(
        string='Ngày gửi email phiếu lương',
        readonly=True,
        copy=False
    )

    def fmt_vnd(self, amount):
        """Định dạng tiền VNĐ kiểu Việt Nam (10.000.000 VNĐ) — dùng trong email template QWeb.
        Bắt buộc phải có vì template email_template_payroll_slip gọi object.fmt_vnd(...)."""
        return '{:,.0f}'.format(amount or 0.0).replace(',', '.') + ' VNĐ'

    def get_trang_thai_hien_thi(self):
        """Trả về nhãn tiếng Việt của trạng thái phiếu lương (an toàn cho template,
        không cần truy cập object._fields trong QWeb)."""
        self.ensure_one()
        labels = dict(self._fields['state'].selection)
        return labels.get(self.state, self.state or 'Đã tính')

    def _get_email_nhan_luong(self):
        self.ensure_one()
        employee = self.nhan_vien_id
        email_fields = ['email', 'work_email', 'email_ca_nhan', 'email_cong_ty', 'email_lien_he']
        for field in email_fields:
            if field in employee._fields and employee[field]:
                return employee[field]
        # Fallback to system parameter
        fallback = self.env['ir.config_parameter'].sudo().get_param('hr_ai_payroll_calendar.payroll_test_email')
        return fallback

    def action_gui_email_phieu_luong(self):
        template = self.env.ref('hr_ai_payroll_calendar.email_template_payroll_slip', raise_if_not_found=False)
        if not template:
            template = self.env['mail.template'].search([
                ('model_id.model', '=', 'bang_luong'),
                ('name', 'ilike', 'Phiếu lương')
            ], limit=1)
        if not template:
            raise UserError(_('Không tìm thấy mẫu email Phiếu lương (hr_ai_payroll_calendar.email_template_payroll_slip).'))

        force_resend = self.env.context.get('force_resend_payroll_email', False)
        
        # Local time formatting for current_datetime context
        user_tz = self.env.user.tz or 'Asia/Ho_Chi_Minh'
        local_tz = pytz.timezone(user_tz)
        local_dt = datetime.now(pytz.utc).astimezone(local_tz)
        current_datetime_str = local_dt.strftime('%d/%m/%Y %H:%M:%S')
        
        for rec in self:
            if rec.email_da_gui and not force_resend:
                _logger.info("Bỏ qua gửi email cho bảng lương ID %s của nhân viên %s vì đã gửi trước đó.", rec.id, rec.nhan_vien_id.ho_va_ten)
                continue
                
            email_to = rec._get_email_nhan_luong()
            if not email_to:
                _logger.warning("Bỏ qua gửi email cho bảng lương ID %s vì nhân viên %s không có địa chỉ email.", rec.id, rec.nhan_vien_id.ho_va_ten)
                continue
                
            try:
                # Gửi email với context chứa current_datetime
                template.with_context(current_datetime=current_datetime_str).send_mail(
                    rec.id, 
                    force_send=True, 
                    email_values={'email_to': email_to}
                )
                rec.write({
                    'email_da_gui': True,
                    'ngay_gui_email': fields.Datetime.now()
                })
                # Ghi nhận vào Chatter
                rec.message_post(body=_('Đã gửi email phiếu lương tháng %s/%s cho nhân viên tại địa chỉ %s.') % (rec.thang, rec.nam, email_to))
            except Exception as e:
                _logger.error("Lỗi khi gửi email phiếu lương cho bảng lương ID %s: %s", rec.id, str(e))
                # Không crash toàn bộ quy trình
                
        return True


class DashboardChamCongLuong(models.Model):
    _inherit = 'dashboard_cham_cong_luong'

    def action_chot_cong_va_tinh_luong(self):
        # Gọi logic cũ để chốt công và sinh bảng lương
        res = super(DashboardChamCongLuong, self).action_chot_cong_va_tinh_luong()
        
        # Sau khi hệ thống tính lương xong, tự động gửi email phiếu lương
        # cho các bản ghi bảng lương vừa được tạo/cập nhật trong kỳ này
        payrolls = self.env['bang_luong'].search([
            ('thang', '=', self.thang),
            ('nam', '=', self.nam),
        ])
        if payrolls:
            # Gửi email phiếu lương tự động
            payrolls.action_gui_email_phieu_luong()
            
        return res

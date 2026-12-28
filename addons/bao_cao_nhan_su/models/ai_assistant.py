# -*- coding: utf-8 -*-
import json
import logging
import urllib.error
import urllib.request
from datetime import date

import pytz
from odoo import api, models

_logger = logging.getLogger(__name__)

GEMINI_API_BASE = 'https://generativelanguage.googleapis.com/v1beta'
DEFAULT_MODELS = [
    'models/gemini-flash-lite-latest',
    'models/gemini-2.5-flash-lite',
    'models/gemini-flash-latest',
]


def _fmt_money(val):
    try:
        return f"{int(round(float(val or 0))):,}".replace(',', '.') + ' ₫'
    except Exception:
        return '0 ₫'


class ErpAiAssistant(models.AbstractModel):
    _name = 'bao_cao_nhan_su.ai_assistant'
    _description = 'Trợ lý AI Gemini cho Hệ thống Quản lý Nhân sự, Chấm công & Tính lương'

    @api.model
    def _is_hr_admin(self):
        u = self.env.user
        return bool(u.has_group('hr.group_hr_user') or u.has_group('base.group_system'))

    @api.model
    def get_init_state(self):
        """Trả về thông tin khởi tạo UI cho Floating AI Widget theo đúng Role."""
        is_admin = self._is_hr_admin()
        user = self.env.user
        emp = self.env['hr.employee'].sudo().search([('user_id', '=', user.id)], limit=1)
        has_key = bool(self.env['ir.config_parameter'].sudo().get_str('bao_cao_nhan_su.gemini_api_key'))

        if is_admin:
            quick_prompts = [
                'Tóm tắt tình hình nhân sự & chấm công hôm nay',
                'Có đơn giải trình hoặc trường hợp nào cần xử lý không?',
                'Tổng hợp quỹ lương & cảnh báo sớm kỳ hiện tại',
                'Giải thích 6 ca làm việc chuẩn & 4 quy tắc chấm công',
            ]
            quick_actions = [
                {'label': 'Nhật ký ngày', 'tag': 'cham_cong.attendance_dashboard', 'context': {'default_tab': 'daily'}},
                {'label': 'Duyệt đơn', 'tag': 'cham_cong.attendance_dashboard', 'context': {'default_tab': 'requests'}},
                {'label': 'Tính lương', 'tag': 'tinh_luong.payroll_dashboard', 'context': {}},
                {'label': 'Báo cáo NS', 'tag': 'bao_cao_nhan_su.analytics_dashboard', 'context': {}},
            ]
            greeting = (
                f"Xin chào **{user.name}** (Quản trị viên HR)! 👋\n"
                "Tôi là **Trợ lý AI ERP**, kết nối trực tiếp với dữ liệu **Nhân sự, Chấm công khuôn mặt, Tính lương & Báo cáo**.\n"
                "Bạn có thể hỏi tôi về tình hình chấm công hôm nay, đơn chờ duyệt, bảng lương, cảnh báo sớm hoặc quy chế 6 ca làm việc."
            )
        else:
            quick_prompts = [
                'Kiểm tra ngày công, đi muộn & giờ OT tháng này của tôi',
                'Giải thích chi tiết phiếu lương tháng này của tôi',
                'Ca làm việc & quy định ân hạn đi muộn của tôi là gì?',
                'Hướng dẫn tôi gửi đơn giải trình / xin nghỉ phép / tăng ca',
            ]
            quick_actions = [
                {'label': 'Bảng công của tôi', 'tag': 'cham_cong.attendance_dashboard', 'context': {'default_tab': 'monthly'}},
                {'label': 'Gửi đơn giải trình', 'tag': 'cham_cong.attendance_dashboard', 'context': {'default_tab': 'requests'}},
                {'label': 'Phiếu lương', 'tag': 'tinh_luong.payroll_dashboard', 'context': {}},
                {'label': 'Báo cáo cá nhân', 'tag': 'bao_cao_nhan_su.analytics_dashboard', 'context': {}},
            ]
            emp_name = emp.name if emp else user.name
            greeting = (
                f"Xin chào **{emp_name}**! 👋\n"
                "Tôi là **Trợ lý AI cá nhân** của bạn trên hệ thống ERP.\n"
                "Tôi chỉ tra cứu **dữ liệu của riêng bạn** (ngày công, ca làm việc, phiếu lương, đơn giải trình) và hướng dẫn thao tác nhanh."
            )

        return {
            'is_admin': is_admin,
            'user_name': emp.name if (not is_admin and emp) else user.name,
            'role_label': 'Quản trị viên HR' if is_admin else 'Nhân viên',
            'configured': has_key,
            'greeting': greeting,
            'quick_prompts': quick_prompts,
            'quick_actions': quick_actions,
        }

    def _build_shift_summary(self):
        cas = self.env['cham_cong.ca_lam_viec'].sudo().search([('active', '=', True)], order='sequence asc')
        lines = []
        for c in cas:
            lines.append(
                f"- {c.display_label}: chuẩn {c.so_gio_chuan_ngay:g}h ({c.cong_chuan_ngay:g} công), "
                f"nghỉ giữa ca {c.gio_nghi_trua:g}h, ân hạn {c.phut_an_han}p, check-in sớm tối đa {c.phut_check_in_som_toi_da}p. "
                f"Phù hợp: {c.phu_hop_cho or 'Chung'}."
            )
        return '\n'.join(lines) or '- Chưa cấu hình ca làm việc.'

    def _build_admin_context(self):
        env = self.env
        today_str = date.today().strftime('%Y-%m-%d')
        emps = env['hr.employee'].sudo().search([('active', '=', True)])
        depts = env['hr.department'].sudo().search([])
        face_count = len(emps.filtered('da_dang_ky_khuon_mat'))

        daily = env['cham_cong.ky_cong'].with_user(env.uid).get_daily_logs_data(date_str=today_str)
        reqs = env['cham_cong.don_giai_trinh'].with_user(env.uid).get_requests_data(status='cho_duyet')
        analytics = env['bao_cao_nhan_su.service'].with_user(env.uid).get_analytics_data()

        kpis = analytics.get('kpis') or {}
        period = analytics.get('current_period') or {}
        alerts = [r for r in (analytics.get('watchlist') or []) if r.get('has_alert')][:10]
        pending_reqs = (reqs.get('items') or [])[:8]
        daily_issues = [r for r in (daily.get('rows') or []) if r.get('status') in ('pending', 'short')][:8]

        emp_lines = [
            f"- {e.barcode or f'EMP{e.id:03d}'} | {e.name} | {e.department_id.name or '-'} | {e.job_title or '-'} | "
            f"Ca: {e.ca_lam_viec_id.ma_ca if e.ca_lam_viec_id else '-'} | FaceID: {'Đã ĐK' if e.da_dang_ky_khuon_mat else 'Chưa ĐK'}"
            for e in emps[:25]
        ]

        ctx = [
            f"NGÀY HIỆN TẠI: {date.today().strftime('%d/%m/%Y')}",
            "VAI TRÒ NGƯỜI DÙNG: QUẢN TRỊ VIÊN / HR (được xem toàn công ty).",
            f"TỔNG QUAN NHÂN SỰ: {len(emps)} nhân viên đang hoạt động, {len(depts)} phòng ban, {face_count}/{len(emps)} đã đăng ký Face ID.",
            "DANH SÁCH NHÂN SỰ (tối đa 25 đầu tiên):\n" + ('\n'.join(emp_lines) if emp_lines else '- Chưa có nhân viên nào.'),
            f"NHẬT KÝ CHẤM CÔNG HÔM NAY ({date.today().strftime('%d/%m/%Y')}): "
            f"Tổng {daily['counts']['all']} lượt | Đủ công: {daily['counts'].get('full', 0)} | "
            f"Đi muộn/Thiếu giờ: {daily['counts'].get('short', 0)} | Cần xử lý (thiếu Check-out): {daily['counts'].get('pending', 0)}.",
        ]
        if daily_issues:
            ctx.append("CÁC LƯỢT CHẤM HÔM NAY CẦN LƯU Ý:\n" + '\n'.join(
                f"- {r['ten_nv']} ({r['ma_nv']}): vào {r['gio_vao'] or '--:--'} -> ra {r['gio_ra'] or '--:--'}, "
                f"{r['so_gio_lam']}h, trễ {r['phut_di_tre']}p, {r['status_note']}"
                for r in daily_issues
            ))
        ctx.append(f"ĐƠN GIẢI TRÌNH / PHÉP / OT CHỜ DUYỆT: {reqs['counts'].get('cho_duyet', 0)} đơn.")
        if pending_reqs:
            ctx.append('\n'.join(
                f"- {q['ten_nv']} ({q['ma_nv']}) | {q['loai_don_label']} | ngày {q['ngay_phat_sinh']} | lý do: {q['ly_do']}"
                for q in pending_reqs
            ))
        if period:
            ctx.append(
                f"KỲ LƯƠNG & BÁO CÁO HIỆN TẠI ({period.get('name')}): "
                f"Quân số {kpis.get('total_nv', 0)} NV (Chính thức {kpis.get('chinh_thuc', 0)}, Thử việc {kpis.get('thu_viec', 0)}, Thai sản {kpis.get('thai_san', 0)}), "
                f"Tỷ lệ chuyên cần TB {kpis.get('attendance_rate', 0)}%, Tổng OT {kpis.get('total_ot', 0)}h "
                f"(150%: {kpis.get('ot_150', 0)}h, 200%: {kpis.get('ot_200', 0)}h, 300%: {kpis.get('ot_300', 0)}h, quá tải >35h: {kpis.get('overload_count', 0)} NV), "
                f"Quỹ lương thực chi NET: {_fmt_money(kpis.get('total_net', 0))} (so tháng trước {kpis.get('delta_pct', 0):+.1f}%)."
            )
        if alerts:
            ctx.append("CẢNH BÁO SỚM (WATCHLIST):\n" + '\n'.join(
                f"- {a['ten_nv']} ({a['ma_nv']}): điểm {a['diem_chuyen_can']}/100, công {a['cong_thuc_te']}/{a['cong_chuan']}, "
                f"OT {a['gio_ot']}h, cờ: {', '.join(f['label'] for f in a['flags'])}"
                for a in alerts
            ))
        ctx.append("BỘ KHUNG 6 CA LÀM VIỆC CHUẨN:\n" + self._build_shift_summary())
        return '\n\n'.join(ctx)

    def _build_employee_context(self):
        env = self.env
        emp = env['hr.employee'].sudo().search([('user_id', '=', env.uid)], limit=1)
        if not emp:
            return (
                f"NGÀY HIỆN TẠI: {date.today().strftime('%d/%m/%Y')}\n"
                "VAI TRÒ: NHÂN VIÊN (tài khoản chưa được liên kết hồ sơ nhân viên nào — hãy hướng dẫn liên hệ Admin HR)."
            )

        shift = env['cham_cong.phan_ca'].sudo().get_effective_shift(emp, date.today())
        daily = env['cham_cong.ky_cong'].with_user(env.uid).get_daily_logs_data()
        reqs = env['cham_cong.don_giai_trinh'].with_user(env.uid).get_requests_data()
        analytics = env['bao_cao_nhan_su.service'].with_user(env.uid).get_analytics_data()
        own = analytics.get('own_employee') or {}
        period = analytics.get('current_period') or {}

        recent_daily = (daily.get('rows') or [])[:7]
        recent_reqs = (reqs.get('items') or [])[:5]

        ctx = [
            f"NGÀY HIỆN TẠI: {date.today().strftime('%d/%m/%Y')}",
            "VAI TRÒ NGƯỜI DÙNG: NHÂN VIÊN (CHỈ trả lời dữ liệu cá nhân của chính nhân viên này, tuyệt đối không bịa dữ liệu người khác).",
            f"HỒ SƠ CÁ NHÂN: {emp.name} (Mã NV: {emp.barcode or f'EMP{emp.id:03d}'}), "
            f"Phòng ban: {emp.department_id.name or '-'}, Chức danh: {emp.job_title or '-'}, "
            f"Trạng thái HĐ: {own.get('trang_thai_hd_label', 'Chính thức')}, "
            f"Face ID: {'Đã đăng ký (' + str(emp.so_mau_khuon_mat) + ' mẫu)' if emp.da_dang_ky_khuon_mat else 'Chưa đăng ký'}.",
            f"CA LÀM VIỆC ĐANG ÁP DỤNG: {shift.display_label if shift else 'Chưa phân ca'}"
            + (f" | Chuẩn {shift.so_gio_chuan_ngay:g}h ({shift.cong_chuan_ngay:g} công), nghỉ giữa ca {shift.gio_nghi_trua:g}h, "
               f"ân hạn đi muộn {shift.phut_an_han} phút, check-in sớm tối đa {shift.phut_check_in_som_toi_da} phút." if shift else ''),
        ]
        if own and period:
            ctx.append(
                f"BẢNG CÔNG & LƯƠNG KỲ {period.get('short')}: "
                f"Công thực tế {own.get('cong_thuc_te', 0)}/{own.get('cong_chuan', 26)}, Phép/lễ {own.get('cong_phep_le', 0)}, "
                f"Nghỉ không lương {own.get('nghi_khong_luong', 0)}, Đi muộn {own.get('so_lan_di_tre', 0)} lần, "
                f"OT {own.get('gio_ot', 0)}h (150%: {own.get('gio_ot_150', 0)}h, 200%: {own.get('gio_ot_200', 0)}h, 300%: {own.get('gio_ot_300', 0)}h), "
                f"Điểm chuyên cần {own.get('diem_chuyen_can', 100)}/100.\n"
                f"Lương cơ bản: {_fmt_money(own.get('luong_co_ban', 0))} | "
                f"(A) Lương công: {_fmt_money(own.get('tien_cong', 0))} | "
                f"(B) OT & Phụ cấp: +{_fmt_money(own.get('tien_ot', 0) + own.get('phu_cap_tong', 0))} | "
                f"(C) Khấu trừ: -{_fmt_money(own.get('tong_khau_tru', 0))} | "
                f"Thực lĩnh NET: {_fmt_money(own.get('thuc_linh', 0))}."
            )
        if recent_daily:
            ctx.append("LỊCH SỬ CHẤM CÔNG GẦN ĐÂY CỦA TÔI:\n" + '\n'.join(
                f"- {r['ngay']}: {r['gio_vao'] or '--:--'} -> {r['gio_ra'] or '--:--'} ({r['so_gio_lam']}h, {r['cong_ngay']} công, trễ {r['phut_di_tre']}p, {r['status_note']})"
                for r in recent_daily
            ))
        if recent_reqs:
            ctx.append("ĐƠN GIẢI TRÌNH / PHÉP / OT CỦA TÔI:\n" + '\n'.join(
                f"- {q['ngay_phat_sinh']} | {q['loai_don_label']} | Trạng thái: {q['trang_thai']} | Lý do: {q['ly_do']}"
                for q in recent_reqs
            ))
        return '\n\n'.join(ctx)

    def _call_gemini(self, system_prompt, contents):
        icp = self.env['ir.config_parameter'].sudo()
        api_key = (icp.get_str('bao_cao_nhan_su.gemini_api_key') or '').strip()
        if not api_key:
            return {'ok': False, 'message': 'Chưa cấu hình Gemini API Key trên hệ thống. Vui lòng liên hệ Quản trị viên.'}

        configured_model = (icp.get_str('bao_cao_nhan_su.gemini_model') or '').strip()
        models_to_try = ([configured_model] if configured_model else []) + [
            m for m in DEFAULT_MODELS if m != configured_model
        ]

        payload = json.dumps({
            'systemInstruction': {'parts': [{'text': system_prompt}]},
            'contents': contents,
            'generationConfig': {
                'temperature': 0.35,
                'maxOutputTokens': 900,
            },
        }).encode('utf-8')

        last_err = ''
        for model_name in models_to_try:
            url = f'{GEMINI_API_BASE}/{model_name}:generateContent?key={api_key}'
            req = urllib.request.Request(
                url,
                data=payload,
                headers={'Content-Type': 'application/json'},
                method='POST',
            )
            try:
                with urllib.request.urlopen(req, timeout=22) as resp:
                    body = json.loads(resp.read().decode('utf-8'))
                candidates = body.get('candidates') or []
                if not candidates:
                    return {'ok': False, 'message': 'Gemini không trả về nội dung phù hợp.'}
                parts = (candidates[0].get('content') or {}).get('parts') or []
                reply_text = ''.join(p.get('text', '') for p in parts).strip()
                if reply_text:
                    return {'ok': True, 'reply': reply_text, 'model': model_name}
            except urllib.error.HTTPError as exc:
                err_body = exc.read().decode('utf-8', 'ignore')[:250]
                _logger.warning('Gemini HTTP %s on %s: %s', exc.code, model_name, err_body)
                last_err = f'HTTP {exc.code}'
                if exc.code in (401, 403):
                    return {'ok': False, 'message': 'Khóa API Gemini không hợp lệ hoặc bị từ chối quyền truy cập.'}
                continue
            except Exception as exc:
                _logger.warning('Gemini error on %s: %s', model_name, exc)
                last_err = str(exc)
                continue

        return {'ok': False, 'message': f'Không thể kết nối tới Gemini API lúc này ({last_err}). Vui lòng thử lại sau vài giây.'}

    @api.model
    def chat(self, message, history=None):
        """Gửi câu hỏi tới Trợ lý AI kèm dữ liệu trực tiếp theo đúng quyền của user đang đăng nhập."""
        msg = (message or '').strip()
        if not msg:
            return {'ok': False, 'message': 'Vui lòng nhập câu hỏi.'}

        is_admin = self._is_hr_admin()
        live_context = self._build_admin_context() if is_admin else self._build_employee_context()

        system_prompt = (
            "Bạn là Trợ lý AI chính thức của hệ thống ERP Quản lý Nhân sự, Chấm công khuôn mặt & Tính lương trên Odoo 20.\n"
            "QUY TẮC TRẢ LỜI:\n"
            "1. Trả lời bằng tiếng Việt tự nhiên, ngắn gọn, rõ ràng, có cấu trúc gạch đầu dòng và bôi đậm (**...**) các con số quan trọng.\n"
            "2. Chỉ dựa vào DỮ LIỆU THỰC TẾ của hệ thống bên dưới. Nếu dữ liệu đang trống (0 nhân viên / chưa có công) thì nói rõ và hướng dẫn người dùng thao tác bước tiếp theo.\n"
            "3. CÔNG THỨC TÍNH LƯƠNG CHUẨN CỦA HỆ THỐNG:\n"
            "   - Đơn giá ngày = Lương cơ bản / 26; Đơn giá giờ = Đơn giá ngày / 8.\n"
            "   - (A) Lương công = Đơn giá ngày × (Công thực tế + Công phép/lễ).\n"
            "   - (B) OT & Phụ cấp = OT 150%/200%/300% + Phụ cấp ăn trưa (35.000 ₫/ngày đi làm thực tế) + Phụ cấp cố định.\n"
            "   - (C) Khấu trừ = Bảo hiểm bắt buộc 10.5% (BHXH 8% + BHYT 1.5% + BHTN 1%) + Phạt đi muộn (50.000 ₫/lần).\n"
            "   - Thực lĩnh (NET) = (A + B) − C.\n"
            "4. HƯỚNG DẪN THAO TÁC NHANH TRONG HỆ THỐNG:\n"
            "   - Chấm công Kiosk: mở link /cham-cong/kiosk trên Safari/Chrome điện thoại (không dùng trình duyệt Zalo), chớp mắt hoặc quay nhẹ đầu.\n"
            "   - Tạo đơn giải trình / nghỉ phép / OT / công tác: vào menu Chấm công -> Đơn giải trình -> nút + Tạo đơn.\n"
            "   - Xem phiếu lương: vào menu Tính lương -> bấm Xem phiếu lương.\n"
            "   - Xem báo cáo & tải CSV: vào menu Báo cáo NS.\n"
            "   - Cấu hình 6 ca chuẩn & đổi ca có ngày hiệu lực: vào Chấm công -> Cấu hình.\n"
            "5. TUYỆT ĐỐI giữ bí mật phân quyền: nếu người dùng là Nhân viên, không bao giờ bàn luận hay suy đoán dữ liệu của nhân viên khác.\n\n"
            "===== DỮ LIỆU THỰC TẾ HIỆN TẠI =====\n"
            f"{live_context}"
        )

        contents = []
        for item in (history or [])[-8:]:
            role = 'user' if item.get('role') == 'user' else 'model'
            text = (item.get('text') or '').strip()
            if text:
                contents.append({'role': role, 'parts': [{'text': text}]})
        contents.append({'role': 'user', 'parts': [{'text': msg}]})

        result = self._call_gemini(system_prompt, contents)
        if not result.get('ok'):
            return result

        # Suggest relevant in-app action shortcuts based on intent
        low = msg.lower()
        suggested = []
        if any(k in low for k in ('lương', 'phiếu', 'net', 'khấu trừ', 'bhxh', 'thu nhập')):
            suggested.append({'label': 'Mở Bảng lương', 'tag': 'tinh_luong.payroll_dashboard', 'context': {}})
        if any(k in low for k in ('đơn', 'giải trình', 'phép', 'tăng ca', 'ot', 'công tác')):
            suggested.append({'label': 'Mở Đơn giải trình', 'tag': 'cham_cong.attendance_dashboard', 'context': {'default_tab': 'requests'}})
        if any(k in low for k in ('hôm nay', 'nhật ký', 'check-in', 'check-out', 'quên', 'muộn')):
            suggested.append({'label': 'Mở Nhật ký ngày', 'tag': 'cham_cong.attendance_dashboard', 'context': {'default_tab': 'daily'}})
        if any(k in low for k in ('báo cáo', 'cảnh báo', 'chuyên cần', 'thống kê', 'csv')):
            suggested.append({'label': 'Mở Báo cáo NS', 'tag': 'bao_cao_nhan_su.analytics_dashboard', 'context': {}})

        return {
            'ok': True,
            'reply': result['reply'],
            'actions': suggested[:3],
        }

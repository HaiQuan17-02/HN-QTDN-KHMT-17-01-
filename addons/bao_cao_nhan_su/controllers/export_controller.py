import csv
import io
from odoo import http
from odoo.http import request


class BaoCaoExportController(http.Controller):

    @http.route('/bao-cao-nhan-su/export-csv', type='http', auth='user', methods=['GET'])
    def export_csv(self, ky_luong_id=None, department_id=None, alert_filter='all', search=None, **kwargs):
        try:
            kl_id = int(ky_luong_id) if ky_luong_id else None
        except ValueError:
            kl_id = None
        try:
            dept_id = int(department_id) if department_id else None
        except ValueError:
            dept_id = None

        # get_analytics_data strictly enforces RBAC (Admin: all/filtered, Employee: own row only)
        data = request.env['bao_cao_nhan_su.service'].get_analytics_data(
            ky_luong_id=kl_id,
            department_id=dept_id,
            alert_filter=alert_filter or 'all',
            search=search or None,
        )

        is_admin = bool(data.get('is_admin'))
        period = data.get('current_period') or {}
        period_slug = (period.get('short') or 'ky').replace('/', '_')
        rows = data.get('watchlist') or []

        buf = io.StringIO()
        buf.write('\ufeff')
        writer = csv.writer(buf)
        writer.writerow([
            'Mã NV',
            'Họ và tên',
            'Phòng ban',
            'Chức danh',
            'Trạng thái HĐ',
            'Điểm chuyên cần (/100)',
            'Công chuẩn',
            'Công thực tế',
            'Công phép/lễ',
            'Nghỉ không lương',
            'OT 150% (h)',
            'OT 200% (h)',
            'OT 300% (h)',
            'Tổng OT (h)',
            'Đi muộn (lần)',
            'Quên Face ID (lần)',
            'Tải công việc',
            'Cảnh báo sớm',
            'Lương cơ bản (VNĐ)',
            'Thực lĩnh NET (VNĐ)',
        ])

        for r in rows:
            alerts_text = ', '.join(f['label'] for f in (r.get('flags') or [])) or 'Ổn định'
            writer.writerow([
                r.get('ma_nv', ''),
                r.get('ten_nv', ''),
                r.get('department_full_name', ''),
                r.get('chuc_danh', ''),
                r.get('trang_thai_hd_label', ''),
                r.get('diem_chuyen_can', 0),
                r.get('cong_chuan', 26),
                r.get('cong_thuc_te', 0),
                r.get('cong_phep_le', 0),
                r.get('nghi_khong_luong', 0),
                r.get('gio_ot_150', 0),
                r.get('gio_ot_200', 0),
                r.get('gio_ot_300', 0),
                r.get('gio_ot', 0),
                r.get('so_lan_di_tre', 0),
                r.get('so_lan_quen_face', 0),
                r.get('tai_cong_viec_label', ''),
                alerts_text,
                int(round(r.get('luong_co_ban', 0))),
                int(round(r.get('thuc_linh', 0))),
            ])

        csv_bytes = buf.getvalue().encode('utf-8')
        if is_admin:
            filename = f'bao_cao_nhan_su_{period_slug}.csv'
        else:
            ma_nv = (rows[0].get('ma_nv') if rows else 'ca_nhan') or 'ca_nhan'
            filename = f'bao_cao_ca_nhan_{ma_nv}_{period_slug}.csv'

        return request.make_response(
            csv_bytes,
            headers=[
                ('Content-Type', 'text/csv; charset=utf-8'),
                ('Content-Disposition', f'attachment; filename="{filename}"'),
                ('Content-Length', str(len(csv_bytes))),
            ],
        )

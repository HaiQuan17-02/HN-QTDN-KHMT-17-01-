
import base64
import csv
from io import BytesIO, StringIO
from datetime import date, datetime, time, timedelta, timezone
from zipfile import ZipFile
from urllib.parse import urlencode

from openpyxl import Workbook, load_workbook

from odoo import models, fields
from odoo.exceptions import AccessError, ValidationError


LOCAL_TZ = timezone(timedelta(hours=7))

HEADERS = [
    'ma_nhan_vien',
    'ngay_cham_cong',
    'gio_vao',
    'gio_ra',
    'trang_thai',
    'ghi_chu',
]


class ImportChamCongWizard(models.TransientModel):
    _name = 'import_cham_cong_wizard'
    _description = 'Nhập dữ liệu chấm công'

    file_data = fields.Binary(string='Tệp chấm công', attachment=False)
    file_name = fields.Char(string='Tên tệp')
    file_mau = fields.Binary(attachment=False, readonly=True)
    ket_qua_import = fields.Text(
        string='Kết quả kiểm tra',
        readonly=True
    )

    def _check_import_rights(self):
        if not (
            self.env.user.has_group(
                'cham_cong_tinh_luong.group_cham_cong_nhan_su'
            )
            or self.env.user.has_group(
                'cham_cong_tinh_luong.group_cham_cong_quan_tri'
            )
        ):
            raise AccessError(
                'Chỉ Nhân sự hoặc Quản trị được nhập chấm công.'
            )

    def action_tai_mau(self):
        self.ensure_one()
        self._check_import_rights()

        wb = Workbook()
        ws = wb.active
        ws.title = 'Cham cong'
        ws.append(HEADERS)
        ws.freeze_panes = 'A2'

        widths = [25, 20, 25, 25, 20, 40]

        for i, width in enumerate(widths):
            ws.column_dimensions[chr(65+i)].width = width

        ws.column_dimensions['A'].number_format = '@'

        guide = wb.create_sheet('Huong dan')
        guide.append(['Cột', 'Hướng dẫn'])
        guide.append(['ma_nhan_vien', 'Mã định danh, nhập dưới dạng Text'])
        guide.append(['ngay_cham_cong', 'YYYY-MM-DD'])
        guide.append(['gio_vao', '08:00 hoặc YYYY-MM-DD 08:00'])
        guide.append(['gio_ra', '16:00 hoặc YYYY-MM-DD 16:00'])
        guide.append(['trang_thai', 'Ví dụ: di_lam'])
        guide.append(['ghi_chu', 'Nội dung ghi chú'])
        guide.column_dimensions['A'].width = 25
        guide.column_dimensions['B'].width = 65

        buf = BytesIO()
        wb.save(buf)
        self.file_mau = base64.b64encode(buf.getvalue())

        params = urlencode({
            'model': self._name,
            'id': self.id,
            'field': 'file_mau',
            'filename': 'Mau_cham_cong.xlsx',
            'download': 'true',
        })

        return {
            'type': 'ir.actions.act_url',
            'url': '/web/content?' + params,
            'target': 'self',
        }

    def _read_rows(self):
        if not self.file_data:
            raise ValidationError('Vui lòng chọn tệp chấm công.')

        try:
            content = base64.b64decode(self.file_data)

            if len(content) > 8 * 1024 * 1024:
                raise ValidationError('Dung lượng tệp tối đa là 8 MB.')

            name = (self.file_name or '').lower()

            if name.endswith('.xlsx'):
                with ZipFile(BytesIO(content)) as z:
                    if sum(x.file_size for x in z.infolist()) > 60 * 1024 * 1024:
                        raise ValidationError('Tệp Excel quá lớn.')

                wb = load_workbook(
                    BytesIO(content),
                    read_only=True,
                    data_only=False,
                )

                try:
                    ws = wb.worksheets[0]

                    if (ws.max_row or 0) > 5001:
                        raise ValidationError('Tối đa 5000 dòng dữ liệu.')

                    if (ws.max_column or 0) > 64:
                        raise ValidationError('Tệp có quá nhiều cột.')

                    rows = []

                    for row in ws.iter_rows(values_only=True):
                        rows.append(list(row))
                        if len(rows) > 5001:
                            raise ValidationError('Tối đa 5000 dòng dữ liệu.')

                finally:
                    wb.close()

            elif name.endswith('.csv'):
                reader = csv.reader(
                    StringIO(content.decode('utf-8-sig'))
                )
                rows = []

                for row in reader:
                    if len(row) > 64:
                        raise ValidationError('Tệp có quá nhiều cột.')

                    rows.append(row)

                    if len(rows) > 5001:
                        raise ValidationError('Tối đa 5000 dòng dữ liệu.')

            else:
                raise ValidationError('Chỉ hỗ trợ tệp XLSX hoặc CSV.')

        except ValidationError:
            raise
        except Exception:
            raise ValidationError(
                'Không đọc được tệp. Hãy sử dụng file Excel mẫu.'
            )

        if not rows:
            raise ValidationError('Tệp không có dữ liệu.')

        return rows

    def _text(self, value):
        return '' if value is None else str(value).strip()

    def _parse_day(self, value):
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        return date.fromisoformat(self._text(value))

    def _parse_clock(self, value, day):
        if value is None or value == '':
            return None

        if isinstance(value, datetime):
            dt = value
        elif isinstance(value, time):
            dt = datetime.combine(day, value)
        else:
            text = self._text(value)
            try:
                dt = datetime.combine(
                    day, time.fromisoformat(text)
                )
            except ValueError:
                dt = datetime.fromisoformat(text)

        if dt.tzinfo is None:
            return dt.replace(tzinfo=LOCAL_TZ)

        return dt.astimezone(LOCAL_TZ)

    def _prepare_row(self, row, idx, statuses):
        def cell(key):
            n = idx[key]
            return row[n] if n < len(row) else None

        ma = self._text(cell('ma_nhan_vien'))

        if not ma:
            raise ValidationError('Thiếu mã nhân viên.')

        employees = self.env['nhan_vien'].search(
            [('ma_dinh_danh', '=', ma)],
            limit=2,
        )

        if len(employees) != 1:
            raise ValidationError(
                'Mã nhân viên không tồn tại hoặc bị trùng: %s' % ma
            )

        day = self._parse_day(cell('ngay_cham_cong'))
        start = self._parse_clock(cell('gio_vao'), day)
        end = self._parse_clock(cell('gio_ra'), day)

        if start and start.date() != day:
            raise ValidationError('Ngày giờ vào không khớp ngày chấm công.')

        if end and not start:
            raise ValidationError('Có giờ ra nhưng thiếu giờ vào.')

        if start and end and end <= start:
            raise ValidationError('Giờ ra phải lớn hơn giờ vào.')

        status = self._text(cell('trang_thai')) or 'di_lam'

        if statuses and status not in statuses:
            raise ValidationError(
                'Trạng thái chấm công không hợp lệ: %s' % status
            )

        def utc_value(value):
            if not value:
                return False
            return value.astimezone(
                timezone.utc
            ).replace(tzinfo=None)

        return {
            'nhan_vien_id': employees.id,
            'ngay_cham_cong': day,
            'gio_vao': utc_value(start),
            'gio_ra': utc_value(end),
            'trang_thai': status,
            'ghi_chu': self._text(cell('ghi_chu')),
            'state': 'nhap',
        }

    def _process_rows(self, preview=False):
        self.ensure_one()
        self._check_import_rights()

        rows = self._read_rows()
        header = [self._text(x).lower() for x in rows[0]]

        for key in HEADERS:
            if header.count(key) != 1:
                raise ValidationError(
                    'Thiếu hoặc trùng tên cột: %s' % key
                )

        idx = {key: header.index(key) for key in HEADERS}

        C = self.env['cham_cong']

        statuses = dict(
            C.fields_get(['trang_thai'])
            .get('trang_thai', {})
            .get('selection', [])
        )

        total = success = duplicate = errors = 0
        seen = set()
        messages = []

        for line, row in enumerate(rows[1:], 2):
            if not any(self._text(x) for x in row):
                continue

            total += 1

            try:
                with self.env.cr.savepoint():
                    vals = self._prepare_row(row, idx, statuses)

                    eid = vals['nhan_vien_id']
                    day = vals['ngay_cham_cong']
                    key = (eid, day)

                    if not preview:
                        self.env.cr.execute(
                            'SELECT id FROM nhan_vien WHERE id=%s FOR UPDATE',
                            [eid]
                        )

                    exists = C.search_count([
                        ('nhan_vien_id', '=', eid),
                        ('ngay_cham_cong', '=', day),
                    ])

                    if key in seen or exists:
                        duplicate += 1
                        messages.append(
                            'Dòng %s: Trùng chấm công.' % line
                        )
                        continue

                    if not preview:
                        C.create(vals)

                seen.add(key)
                success += 1

            except Exception as exc:
                errors += 1
                messages.append(
                    'Dòng %s: %s' % (line, str(exc)[:250])
                )

        self.ket_qua_import = '\n'.join([
            'KẾT QUẢ KIỂM TRA' if preview else 'KẾT QUẢ NHẬP CHẤM CÔNG',
            'Tổng số dòng: %s' % total,
            '%s: %s' % (
                'Hợp lệ sơ bộ' if preview else 'Đã nhập thành công',
                success,
            ),
            'Trùng lặp, bỏ qua: %s' % duplicate,
            'Dòng bị lỗi: %s' % errors,
            '',
            '\n'.join(messages[:100]),
        ])

        if len(messages) > 100:
            self.ket_qua_import += '\nChỉ hiển thị 100 thông báo đầu.'

        return {
            'type': 'ir.actions.act_window',
            'name': 'Nhập dữ liệu chấm công',
            'res_model': self._name,
            'view_mode': 'form',
            'res_id': self.id,
            'target': 'new',
        }

    def action_kiem_tra(self):
        return self._process_rows(preview=True)

    def action_import(self):
        return self._process_rows(preview=False)

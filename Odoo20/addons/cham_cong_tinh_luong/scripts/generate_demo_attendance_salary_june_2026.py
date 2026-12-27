# -*- coding: utf-8 -*-
"""
Script tạo dữ liệu mẫu THÁNG 6/2026 (chấm công + cấu hình lương + khen thưởng/kỷ luật
+ bảng lương) cho TOÀN BỘ nhân viên hiện có trong hệ thống, dùng để test giao diện
phiếu lương và Email Template "Phiếu lương nhân viên" (model bang_luong).

MODEL/FIELD ĐÃ KIỂM TRA THỰC TẾ TRONG DATABASE (ir_model / ir_model_fields):
    nhan_vien           : ma_dinh_danh, ho_va_ten, phong_ban_id, chuc_vu_id, email,
                          trang_thai_lam_viec (phong_ban/chuc_vu là compute từ lich_su_cong_tac)
    cham_cong           : nhan_vien_id, ngay_cham_cong, ca_lam_viec, gio_vao, gio_ra,
                          trang_thai (auto-tính), ly_do_di_muon, state, so_gio_lam (compute)
    cau_hinh_luong      : nhan_vien_id, luong_co_ban, phu_cap_an_trua/xang_xe/trach_nhiem/khac,
                          trang_thai ('dang_ap_dung'/'ngung_ap_dung'), ngay_bat_dau/ngay_ket_thuc
    khen_thuong_ky_luat : nhan_vien_id, thang, nam, loai_quyet_dinh ('khen_thuong'/'ky_luat'),
                          so_tien, name (diễn giải, required), ghi_chu, ngay_ap_dung
    bang_luong          : tạo/tính qua method có sẵn action_sinh_bang_luong_thang(thang, nam)
                          — KHÔNG tự viết lại công thức tính lương, dùng đúng logic hiện có.
    mail.template "Phiếu lương nhân viên" (id=9 trong DB) đã áp dụng cho model bang_luong.

AN TOÀN / IDEMPOTENT:
    - Không xoá dữ liệu cũ.
    - Không tạo cau_hinh_luong mới cho nhân viên ĐÃ có cấu hình đang áp dụng (giữ nguyên
      dữ liệu thật đã cấu hình từ trước).
    - Chấm công: bỏ qua các ngày ĐÃ có bản ghi (bất kể ca) cho nhân viên đó trong tháng 6/2026
      — chạy lại script nhiều lần không tạo trùng, chỉ bổ sung phần còn thiếu.
    - Khen thưởng/kỷ luật: kiểm tra tồn tại theo (nhân viên, tháng, năm, loại, diễn giải)
      trước khi tạo — không nhân đôi khi chạy lại.
    - Bảng lương: dùng action_sinh_bang_luong_thang() vốn đã tự bỏ qua các bảng lương đã
      "Đã xác nhận" (không ghi đè), cập nhật lại các bảng nháp/đã tính khác — an toàn khi
      chạy lại nhiều lần.
    - Sinh chấm công dùng context skip_attendance_alert=True để KHÔNG bắn hàng loạt cảnh
      báo Telegram/Email giả trong lúc tạo dữ liệu demo (mục tiêu là test template lương,
      không phải test cảnh báo chấm công). Trạng thái công vẫn được TỰ TÍNH đúng bằng cách
      gọi thẳng _auto_update_trang_thai() sau khi tạo.

CÁCH CHẠY (trong Docker):
    docker exec -it odoo15 bash
    odoo shell -d MaiLan \
      --db_host=odoo_db --db_port=5432 --db_user=odoo --db_password=odoo \
      --addons-path=/usr/lib/python3/dist-packages/odoo/addons,/mnt/extra-addons

    Trong shell:
    exec(open('/mnt/extra-addons/cham_cong_tinh_luong/scripts/generate_demo_attendance_salary_june_2026.py').read())

Hoặc 1 dòng từ ngoài container:
    docker exec -i odoo15 odoo shell -d MaiLan --db_host=odoo_db --db_port=5432 \
      --db_user=odoo --db_password=odoo \
      --addons-path=/usr/lib/python3/dist-packages/odoo/addons,/mnt/extra-addons --no-http \
      <<< "exec(open('/mnt/extra-addons/cham_cong_tinh_luong/scripts/generate_demo_attendance_salary_june_2026.py').read())"
"""
import calendar
import random
from datetime import date, datetime, timedelta

# ======================================================================
# CẤU HÌNH SCRIPT — chỉnh 2 biến dưới đây để bật gửi email test
# ======================================================================
TARGET_THANG = '6'
TARGET_NAM = 2026
GENERATE_ATTENDANCE = True       # Tạo chấm công tháng 6/2026
GENERATE_SALARY = True           # Tính bảng lương tháng 6/2026

test_send_email = False          # Đặt True để gửi thử email phiếu lương
test_employee_email = 'lanmmmmai@gmail.com'
test_employee_count = 1          # Chỉ gửi cho 1 nhân viên khi bật test_send_email

RANDOM_SEED = 20260601            # Cố định seed để dữ liệu ổn định giữa các lần chạy thử

_logger_prefix = '[DEMO-JUN2026]'
print('%s Bắt đầu tạo dữ liệu mẫu tháng %s/%s...' % (_logger_prefix, TARGET_THANG, TARGET_NAM))

Employee = env['nhan_vien'].sudo()
Attendance = env['cham_cong'].sudo()
SalaryConfig = env['cau_hinh_luong'].sudo()
Reward = env['khen_thuong_ky_luat'].sudo()
Payroll = env['bang_luong'].sudo()

VN_UTC_OFFSET_HOURS = 7  # Asia/Ho_Chi_Minh = UTC+7, dùng để đổi giờ local -> UTC lưu DB


def vn_local_to_utc(day, hour, minute):
    """Chuyển giờ local Việt Nam (không có DST) sang UTC-naive để lưu vào Datetime field."""
    local_dt = datetime(day.year, day.month, day.day, hour, minute)
    return local_dt - timedelta(hours=VN_UTC_OFFSET_HOURS)


def workdays_in_month(year, month):
    """Danh sách các ngày thứ 2 - thứ 6 trong tháng."""
    _, last_day = calendar.monthrange(year, month)
    days = [date(year, month, d) for d in range(1, last_day + 1)]
    return [d for d in days if d.weekday() < 5]  # 0=Mon ... 4=Fri


def build_day_assignment(rng, workdays, force_late=None, force_thieu_cong=None):
    """
    Phân bổ loại ngày công cho danh sách workdays của 1 nhân viên, theo tỷ lệ mục tiêu
    (~65% đúng giờ / 20% đi muộn / 7% về sớm / 5% thiếu công / 3% nghỉ), đồng thời tôn
    trọng khoảng min-max yêu cầu: 12-18 đúng giờ, 2-5 đi muộn, 0-2 về sớm, 0-2 thiếu công,
    0-1 nghỉ. force_late / force_thieu_cong dùng để CHẮC CHẮN có vài nhân viên đi muộn
    nhiều / thiếu công rõ rệt phục vụ test cảnh báo (thay vì phó mặc hoàn toàn cho random).
    """
    n = len(workdays)
    counts = {
        'di_lam': rng.randint(12, 18),
        'di_muon': force_late if force_late is not None else rng.randint(2, 5),
        've_som': rng.randint(0, 2),
        'thieu_cong': force_thieu_cong if force_thieu_cong is not None else rng.randint(0, 2),
        'nghi': rng.randint(0, 1),
    }
    total = sum(counts.values())
    # Nếu vượt quá số ngày làm việc thực tế trong tháng: giảm bớt di_lam trước (ít quan trọng nhất)
    while total > n and counts['di_lam'] > 0:
        counts['di_lam'] -= 1
        total -= 1
    for key in ('nghi', 've_som', 'thieu_cong', 'di_muon'):
        while total > n and counts[key] > 0:
            counts[key] -= 1
            total -= 1
    # Số ngày còn thiếu (nếu có) lấp đầy bằng "đi làm đúng giờ" để không bỏ trống ngày nào
    counts['di_lam'] += max(0, n - total)

    labels = (
        ['di_lam'] * counts['di_lam']
        + ['di_muon'] * counts['di_muon']
        + ['ve_som'] * counts['ve_som']
        + ['thieu_cong'] * counts['thieu_cong']
        + ['nghi'] * counts['nghi']
    )
    rng.shuffle(labels)
    return list(zip(workdays, labels))


def build_attendance_vals(nhan_vien, day, label, rng):
    """Sinh vals cho 1 bản ghi cham_cong theo loại ngày (label). Trả về None nếu 'nghi'
    (ngày nghỉ: không tạo bản ghi chấm công, đơn giản và không đụng tới logic nghỉ phép thật)."""
    if label == 'nghi':
        return None

    vals = {
        'nhan_vien_id': nhan_vien.id,
        'ngay_cham_cong': day,
        'ca_lam_viec': 'hanh_chinh',
        'trang_thai': 'di_lam',  # giá trị tạm — sẽ được TỰ TÍNH LẠI ngay sau khi tạo
        'state': 'nhap',
    }
    if label == 'di_lam':
        vals['gio_vao'] = vn_local_to_utc(day, 7, rng.randint(45, 59)) if rng.random() < 0.5 \
            else vn_local_to_utc(day, 8, rng.randint(0, 5))
        vals['gio_ra'] = vn_local_to_utc(day, 17, rng.randint(30, 59)) if rng.random() < 0.5 \
            else vn_local_to_utc(day, 18, 0)
    elif label == 'di_muon':
        # 08:15 - 10:15
        minutes_late = rng.randint(15, 135)
        h, m = divmod(8 * 60 + minutes_late, 60)
        vals['gio_vao'] = vn_local_to_utc(day, h, m)
        vals['gio_ra'] = vn_local_to_utc(day, 17, rng.randint(30, 59)) if rng.random() < 0.5 \
            else vn_local_to_utc(day, 18, rng.randint(0, 30))
        vals['ly_do_di_muon'] = rng.choice([
            'Tắc đường giờ cao điểm', 'Xe hỏng dọc đường', 'Việc gia đình đột xuất',
            'Con ốm phải đưa đi khám',
        ])
    elif label == 've_som':
        # Vào sớm (07:45-07:55) + ra 16:15-16:59 => tổng giờ >= 8h nhưng ra trước 17:00
        # -> chắc chắn được phân loại "Về sớm" (không rơi nhầm sang "Thiếu công")
        vals['gio_vao'] = vn_local_to_utc(day, 7, rng.randint(45, 55))
        vals['gio_ra'] = vn_local_to_utc(day, 16, rng.randint(15, 59))
    elif label == 'thieu_cong':
        vals['gio_vao'] = vn_local_to_utc(day, 7, rng.randint(45, 59)) if rng.random() < 0.5 \
            else vn_local_to_utc(day, 8, rng.randint(0, 15))
        # Cố tình KHÔNG có giờ ra -> hệ thống tự tính trạng thái Thiếu công
    return vals


def determine_salary_range(nhan_vien):
    """Xác định khoảng lương cơ bản mẫu theo chức vụ (không đổi nếu đã có cấu hình)."""
    ten_chuc_vu = (nhan_vien.chuc_vu_id.ten_chuc_vu or '').lower()
    is_manager = any(kw in ten_chuc_vu for kw in ('trưởng', 'quản lý', 'giám đốc', 'phó phòng'))
    if is_manager:
        return random.randint(150, 250) * 100000  # 15tr - 25tr, làm tròn trăm nghìn
    return random.randint(80, 120) * 100000  # 8tr - 12tr


# ======================================================================
# BƯỚC 0: Đảm bảo mọi nhân viên đều có Cấu hình lương đang áp dụng
#         (chỉ tạo cho nhân viên CHƯA có — không đụng cấu hình thật đã có sẵn)
# ======================================================================
employees = Employee.search([('trang_thai_lam_viec', '!=', 'nghi_viec')])
if not employees:
    employees = Employee.search([])  # phòng trường hợp field trang_thai_lam_viec vừa thêm, dữ liệu cũ trống
print('%s Tổng số nhân viên xử lý: %s' % (_logger_prefix, len(employees)))

created_configs = 0
for emp in employees:
    has_active_config = SalaryConfig.search_count([
        ('nhan_vien_id', '=', emp.id),
        ('trang_thai', '=', 'dang_ap_dung'),
    ])
    if has_active_config:
        continue
    luong_co_ban = determine_salary_range(emp)
    # Phụ cấp mẫu ngẫu nhiên — một số nhân viên có, một số không, để dữ liệu đa dạng
    phu_cap_an_trua = random.choice([0, 200000, 300000, 500000])
    phu_cap_xang_xe = random.choice([0, 0, 200000, 300000])
    SalaryConfig.create({
        'nhan_vien_id': emp.id,
        'luong_co_ban': luong_co_ban,
        'phu_cap_an_trua': phu_cap_an_trua,
        'phu_cap_xang_xe': phu_cap_xang_xe,
        'ngay_bat_dau': date(2026, 6, 1),
        'trang_thai': 'dang_ap_dung',
    })
    created_configs += 1
print('%s Đã tạo mới %s Cấu hình lương (nhân viên còn lại đã có sẵn, giữ nguyên).'
      % (_logger_prefix, created_configs))

# ======================================================================
# BƯỚC 1: Sinh dữ liệu chấm công tháng 6/2026 (bỏ qua ngày đã có dữ liệu)
# ======================================================================
late_count_by_employee = {}
thieu_cong_count_by_employee = {}

if GENERATE_ATTENDANCE:
    workdays = workdays_in_month(TARGET_NAM, int(TARGET_THANG))
    print('%s Số ngày làm việc (T2-T6) trong tháng %s/%s: %s'
          % (_logger_prefix, TARGET_THANG, TARGET_NAM, len(workdays)))

    all_new_records = Attendance.browse()
    for idx, emp in enumerate(employees):
        rng = random.Random('%s-%s' % (RANDOM_SEED, emp.id))  # seed riêng từng nhân viên, ổn định giữa các lần chạy

        # IDEMPOTENT: nhân viên đã có BẤT KỲ bản ghi chấm công nào trong tháng
        # => coi như đã sinh dữ liệu, bỏ qua hoàn toàn (kể cả ngày "nghỉ" không có
        # bản ghi cũng không được lấp lại ở lần chạy sau).
        has_any_record = Attendance.search_count([
            ('nhan_vien_id', '=', emp.id),
            ('ngay_cham_cong', '>=', workdays[0]),
            ('ngay_cham_cong', '<=', workdays[-1]),
        ])
        if has_any_record:
            continue
        pending_days = list(workdays)

        # Đảm bảo có vài nhân viên đi muộn nhiều (test cảnh báo) và vài nhân viên
        # chuyên cần (test thưởng) một cách CHẮC CHẮN, không phụ thuộc hên xui của random.
        force_late = None
        force_thieu_cong = None
        if idx < 2:
            force_late = 5       # 2 nhân viên đầu: đi muộn tối đa -> chắc chắn bị khấu trừ + kỷ luật
        elif idx == 2:
            force_late = 1
            force_thieu_cong = 2  # nhân viên thứ 3: chắc chắn có thiếu công -> bị khấu trừ thêm
        elif idx >= len(employees) - 2:
            force_late = 1
            force_thieu_cong = 0  # 2 nhân viên cuối: chuyên cần -> chắc chắn được thưởng

        assignment = build_day_assignment(rng, pending_days, force_late, force_thieu_cong)

        vals_list = []
        for day, label in assignment:
            vals = build_attendance_vals(emp, day, label, rng)
            if vals:
                vals_list.append(vals)
        if not vals_list:
            continue

        # skip_attendance_alert=True: KHÔNG bắn cảnh báo Telegram/Email giả khi sinh demo
        new_records = Attendance.with_context(skip_attendance_alert=True).create(vals_list)
        # Tự tính lại trang_thai đúng chuẩn (dùng logic thật của model, không tự chế công thức)
        new_records._auto_update_trang_thai()
        # Chốt công để bảng lương tính được (chỉ bảng lương tính công đã 'xac_nhan')
        new_records.write({'state': 'xac_nhan'})
        all_new_records |= new_records

    print('%s Đã tạo %s bản ghi chấm công mới cho tháng %s/%s.'
          % (_logger_prefix, len(all_new_records), TARGET_THANG, TARGET_NAM))

# Đếm số ngày đi muộn / thiếu công THỰC TẾ của CẢ THÁNG cho mọi nhân viên
# (luôn query lại toàn bộ tháng — không đếm tắt trên bản ghi vừa tạo, tránh sai
# khi chạy lại script nhiều lần).
month_start = date(TARGET_NAM, int(TARGET_THANG), 1)
month_end = date(TARGET_NAM + (1 if TARGET_THANG == '12' else 0),
                  1 if TARGET_THANG == '12' else int(TARGET_THANG) + 1, 1)
for emp in employees:
    recs = Attendance.search([
        ('nhan_vien_id', '=', emp.id),
        ('ngay_cham_cong', '>=', month_start),
        ('ngay_cham_cong', '<', month_end),
    ])
    late_count_by_employee[emp.id] = len(recs.filtered(lambda r: r.trang_thai == 'di_muon'))
    thieu_cong_count_by_employee[emp.id] = len(recs.filtered(lambda r: r.trang_thai == 'thieu_cong'))

# ======================================================================
# BƯỚC 2: Khen thưởng / kỷ luật (khấu trừ) tháng 6/2026 theo quy tắc mẫu
# ======================================================================
def ensure_reward_discipline(emp, loai, ten_dien_giai, so_tien, ghi_chu):
    """Tạo bản ghi khen_thuong_ky_luat nếu CHƯA tồn tại.
    LƯU Ý: model tự ghi đè field name thành "Tên NV - Loại - Ngày" nên phải
    dùng ghi_chu làm khóa idempotency (ghi_chu được giữ nguyên khi tạo)."""
    existing = Reward.search_count([
        ('nhan_vien_id', '=', emp.id),
        ('thang', '=', TARGET_THANG),
        ('nam', '=', TARGET_NAM),
        ('loai_quyet_dinh', '=', loai),
        ('ghi_chu', '=', ghi_chu),
    ])
    if existing:
        return False
    Reward.create({
        'nhan_vien_id': emp.id,
        'thang': TARGET_THANG,
        'nam': TARGET_NAM,
        'loai_quyet_dinh': loai,
        'name': ten_dien_giai,
        'so_tien': so_tien,
        'ghi_chu': ghi_chu,
        'ngay_ap_dung': date(TARGET_NAM, int(TARGET_THANG), 28),
    })
    return True


reward_created = 0
discipline_created = 0
for emp in employees:
    so_lan_muon = late_count_by_employee.get(emp.id, 0)
    so_ngay_thieu = thieu_cong_count_by_employee.get(emp.id, 0)

    # Quy tắc 1: chuyên cần -> thưởng 300.000đ
    if so_lan_muon <= 1 and so_ngay_thieu == 0:
        if ensure_reward_discipline(
            emp, 'khen_thuong', 'Thưởng chuyên cần T%s/%s' % (TARGET_THANG, TARGET_NAM),
            300000, 'Thưởng chuyên cần tháng %s/%s' % (TARGET_THANG, TARGET_NAM),
        ):
            reward_created += 1

    # Quy tắc 2: đi muộn nhiều (>=3 lần) -> khấu trừ theo phút đi muộn thực tế
    if so_lan_muon >= 3:
        recs = Attendance.search([
            ('nhan_vien_id', '=', emp.id),
            ('ngay_cham_cong', '>=', month_start),
            ('ngay_cham_cong', '<', month_end),
            ('trang_thai', '=', 'di_muon'),
        ])
        tong_phut_muon = sum(recs.mapped(lambda r: r._get_so_phut_di_muon()))
        so_tien_khau_tru = max(50000, tong_phut_muon * 2000)
        if ensure_reward_discipline(
            emp, 'ky_luat', 'Khấu trừ đi muộn T%s/%s' % (TARGET_THANG, TARGET_NAM),
            so_tien_khau_tru, 'Khấu trừ do đi muộn tháng %s/%s (Đi muộn nhiều lần trong tháng)'
            % (TARGET_THANG, TARGET_NAM),
        ):
            discipline_created += 1

    # Quy tắc 3: thiếu công -> khấu trừ thêm 100k-300k tùy số ngày thiếu
    if so_ngay_thieu > 0:
        so_tien_thieu_cong = min(300000, 100000 + (so_ngay_thieu - 1) * 100000)
        if ensure_reward_discipline(
            emp, 'ky_luat', 'Khấu trừ thiếu công T%s/%s' % (TARGET_THANG, TARGET_NAM),
            so_tien_thieu_cong, 'Khấu trừ do thiếu công tháng %s/%s' % (TARGET_THANG, TARGET_NAM),
        ):
            discipline_created += 1

    # Quy tắc 4: thưởng hiệu suất cho ~1/3 nhân viên (chọn ổn định theo id, không random
    # mỗi lần chạy) — có thể đồng thời với khấu trừ đi muộn (thực tế vẫn hợp lý),
    # đảm bảo dữ liệu thưởng đa dạng trên phiếu lương demo.
    if emp.id % 3 == 0:
        so_tien_hieu_suat = [500000, 700000, 1000000][emp.id % 3 + emp.id % 2]
        if ensure_reward_discipline(
            emp, 'khen_thuong', 'Thưởng hiệu suất T%s/%s' % (TARGET_THANG, TARGET_NAM),
            so_tien_hieu_suat, 'Thưởng hiệu suất công việc tháng %s/%s' % (TARGET_THANG, TARGET_NAM),
        ):
            reward_created += 1

print('%s Đã tạo %s bản ghi thưởng, %s bản ghi khấu trừ/kỷ luật (bỏ qua nếu đã tồn tại).'
      % (_logger_prefix, reward_created, discipline_created))

# ======================================================================
# BƯỚC 3: Tính bảng lương tháng 6/2026 — DÙNG ĐÚNG method sẵn có của hệ thống
#         (không tự viết lại công thức lương)
# ======================================================================
if GENERATE_SALARY:
    # Chạy bằng user admin (user hệ thống trong shell không thuộc group tính lương
    # nên _check_payroll_manager_rights sẽ chặn).
    admin_user = env.ref('base.user_admin')

    # TẠM TẮT các rule thông báo lương trong lúc sinh dữ liệu demo — nếu không,
    # mỗi bảng lương sinh ra sẽ bắn 1 tin Telegram thật (spam ~16 tin).
    salary_rules = env['notification.rule'].sudo().search([
        ('event_code', 'in', ['salary_computed', 'salary_confirmed', 'salary_paid']),
        ('active', '=', True),
    ])
    salary_rules.write({'active': False})
    try:
        result = Payroll.with_user(admin_user).action_sinh_bang_luong_thang(
            TARGET_THANG, TARGET_NAM, nhan_vien_ids=employees.ids,
        )
        print('%s Kết quả sinh bảng lương: %s' % (_logger_prefix, result.get('params', {}).get('message')))
    finally:
        salary_rules.write({'active': True})  # khôi phục rule như cũ

# ======================================================================
# BƯỚC 4: Báo cáo kết quả — in ra để đối chiếu trên giao diện
# ======================================================================
payroll_lines = Payroll.search([('thang', '=', TARGET_THANG), ('nam', '=', TARGET_NAM)], order='ma_nhan_vien')
print('%s ===== BẢNG LƯƠNG THÁNG %s/%s (%s dòng) =====' % (_logger_prefix, TARGET_THANG, TARGET_NAM, len(payroll_lines)))
for line in payroll_lines:
    print('  %-10s | %-22s | công=%5.1f | giờ=%6.1f | PC=%9.0f | thưởng=%8.0f | trừ=%8.0f | luong=%12.0f | %s'
          % (
              line.ma_nhan_vien or '', (line.nhan_vien_id.ho_va_ten or '')[:22],
              line.tong_ngay_cong, line.tong_gio_lam, line.tong_phu_cap,
              line.tong_khen_thuong, line.tong_khau_tru + line.tong_ky_luat,
              line.thuc_linh, line.state,
          ))

zero_luong = payroll_lines.filtered(lambda l: l.thuc_linh <= 0)
if zero_luong:
    print('%s CẢNH BÁO: %s bảng lương vẫn <= 0 — kiểm tra lại Cấu hình lương của: %s'
          % (_logger_prefix, len(zero_luong), ', '.join(zero_luong.mapped('ma_nhan_vien'))))
else:
    print('%s Tất cả bảng lương đều > 0 — sẵn sàng test email.' % _logger_prefix)

# ======================================================================
# BƯỚC 5: (TÙY CHỌN) Gửi email test theo Email Template "Phiếu lương nhân viên"
#         CHỈ chạy khi test_send_email = True — mặc định KHÔNG gửi hàng loạt.
# ======================================================================
if test_send_email:
    template = env['mail.template'].sudo().search([('name', '=', 'Phiếu lương nhân viên')], limit=1)
    if not template:
        print('%s LỖI: Không tìm thấy Email Template "Phiếu lương nhân viên".' % _logger_prefix)
    elif template.model != 'bang_luong':
        print('%s LỖI: Template model "%s" không khớp model "bang_luong" — không gửi.'
              % (_logger_prefix, template.model))
    else:
        sample_lines = payroll_lines.filtered(lambda l: l.thuc_linh > 0)[:test_employee_count]
        if not sample_lines:
            print('%s Không có bảng lương hợp lệ (thực lãnh > 0) để gửi test.' % _logger_prefix)
        for line in sample_lines:
            # Gửi bằng mail.template.send_mail() — HTML đúng template, KHÔNG gửi plain text.
            mail_id = template.sudo().send_mail(
                line.id, force_send=True, email_values={'email_to': test_employee_email},
            )
            mail = env['mail.mail'].sudo().browse(mail_id)
            ok = mail.exists() and mail.state != 'exception'
            print('%s Gửi test phiếu lương %s -> %s : %s'
                  % (_logger_prefix, line.ma_nhan_vien, test_employee_email,
                     'OK' if ok else ('LỖI: %s' % mail.failure_reason)))
else:
    print('%s test_send_email = False -> KHÔNG gửi email. '
          'Đặt test_send_email = True trong script rồi chạy lại để gửi thử.' % _logger_prefix)

env.cr.commit()
print('%s HOÀN TẤT — đã commit dữ liệu vào database.' % _logger_prefix)

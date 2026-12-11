# Bản thiết kế tách module `cham_cong_tinh_luong` → `cham_cong` + `tinh_luong`

> **Trạng thái: CHỜ XÁC NHẬN GIẢNG VIÊN — chưa thực hiện.**
> Tài liệu này là blueprint đầy đủ để tách khi được duyệt.

## 1. Vì sao chưa tách ngay (phân tích rủi ro)

Database `MaiLan` đang chạy demo hoàn chỉnh với module `cham_cong_tinh_luong` **installed**.
Tách module trên hệ thống đang chạy KHÔNG phải chỉ là chia file:

1. **Mọi model/group/menu/view của module cũ được định danh trong DB qua `ir_model_data`
   với `module='cham_cong_tinh_luong'`.** Tách = phải "re-home" từng XML ID sang module mới
   bằng SQL trực tiếp. Sót một record → lần upgrade sau Odoo tự xóa record đó (kể cả **DROP cột/bảng**).
2. **17 file trong 2 module khác** (`hr_ai_payroll_calendar`, `cham_cong_ai_chatbot`) đang
   tham chiếu cứng XML ID dạng `cham_cong_tinh_luong.*` (groups, menu cha, view kế thừa,
   model_id, report) — tất cả phải đổi đồng bộ trong cùng một lần.
3. **Uninstall module cũ theo cách thông thường sẽ XÓA DỮ LIỆU** (bảng cham_cong, bang_luong...).
   Bắt buộc dùng thủ thuật SQL đánh dấu uninstalled sau khi đã re-home, không được bấm Uninstall.
4. Một số thành phần **dùng chung cho cả hai nghiệp vụ**, phải chọn "nhà" cẩn thận:
   - `nhan_vien_thong_tin.mixin` (cham_cong, cau_hinh_luong, bang_luong đều inherit)
   - `notification.service` / `notification.rule` / `thong_bao_log` (gửi cảnh báo chấm công **và** thông báo lương)
   - `dashboard_cham_cong_luong` (đọc cả cham_cong lẫn bang_luong, chứa nút "Chốt công & Tính lương")
   - `res.config.settings` (Telegram/Email/grace minutes dùng chung)

**Kết luận:** với yêu cầu "không làm mất chức năng đang chạy", việc tách cần ~1 buổi làm việc
riêng + test lại toàn bộ, và nên hỏi giảng viên: *"Cấu trúc 1 module Chấm công & Tính lương
(menu đã tách rõ Chấm công / Tính lương trên giao diện) có được chấp nhận không, hay bắt buộc
tách 2 module kỹ thuật?"* — vì trên UI người dùng đã thấy 2 menu gốc riêng biệt.

## 2. Cấu trúc thư mục đích (khi được duyệt)

```text
addons/
├── nhan_su/                      # giữ nguyên
├── cham_cong/                    # MỚI — depends: nhan_su
│   ├── models/   (nhan_vien_thong_tin_mixin, cham_cong, canh_bao_cham_cong,
│   │              telegram_service, notification_service, notification_rule,
│   │              thong_bao_log, res_config_settings, nhan_vien_extend_cham_cong)
│   ├── wizards/  (import_cham_cong, phan_tich_cham_cong)
│   ├── views/ security/ data/ demo/
├── tinh_luong/                   # MỚI — depends: nhan_su, cham_cong
│   ├── models/   (cau_hinh_luong, bang_luong, khen_thuong_ky_luat,
│   │              dashboard_cham_cong_luong, nhan_vien_extend_tinh_luong)
│   ├── wizards/  (sinh_bang_luong, xuat_bang_luong, phieu_luong_preview, chot_cong_thang)
│   ├── report/ views/ security/ data/ demo/
```

## 3. Phân chia file từ `cham_cong_tinh_luong`

### 3.1. Sang `cham_cong` (hạ tầng thông báo đặt ở đây vì cảnh báo chấm công cần nó, tinh_luong dùng lại qua depends)

| Loại | File |
|---|---|
| models | `nhan_vien_thong_tin_mixin.py`, `cham_cong.py`, `canh_bao_cham_cong.py`, `telegram_service.py`, `notification_service.py`, `notification_rule.py`, `thong_bao_log.py`, `res_config_settings.py`, phần chấm công của `nhan_vien_extend.py` |
| views | `cham_cong_view.xml`, `canh_bao_cham_cong_view.xml`, `notification_rule_views.xml`, `thong_bao_log_view.xml`, `res_config_settings_view.xml`, menu gốc **Chấm công** |
| wizards | `import_cham_cong_wizard*`, `phan_tich_cham_cong_wizard*` |
| data | `mail_template_data.xml` (template cảnh báo — nếu tách), cron `ir_cron_send_attendance_alerts`, `ir_cron_auto_analyze_attendance`, rule mẫu attendance_* trong `notification_rule_data.xml` |
| security | groups `group_cham_cong_*` (giữ nguyên TÊN group để đỡ vỡ tham chiếu), ACL của cham_cong/canh_bao/notification/log |

### 3.2. Sang `tinh_luong`

| Loại | File |
|---|---|
| models | `cau_hinh_luong.py`, `bang_luong.py`, `khen_thuong_ky_luat.py`, `dashboard_cham_cong_luong.py`, phần lương của `nhan_vien_extend.py` |
| views | `cau_hinh_luong_view.xml`, `bang_luong_view.xml`, `khen_thuong_ky_luat_view.xml`, `dashboard_views.xml`, menu gốc **Tính lương** |
| wizards | `sinh_bang_luong_wizard*`, `xuat_bang_luong_wizard*`, `phieu_luong_preview_wizard*`, `chot_cong_thang_wizard*` |
| report | `bang_luong_report.xml` |
| data | template "Phiếu lương nhân viên", cron `ir_cron_auto_calculate_payroll`, rule mẫu salary_* |
| security | ACL của cau_hinh_luong/bang_luong/khen_thuong, record rules bảng lương |

## 4. Manifest mới (rút gọn)

```python
# cham_cong/__manifest__.py
{
    'name': 'Chấm công',
    'summary': 'Chấm công, tự tính trạng thái công, cảnh báo Email/Telegram',
    'author': 'Nhóm Business Internship - Đoàn Mai Lan',
    'category': 'Human Resources', 'version': '15.0.1.0.0', 'license': 'LGPL-3',
    'depends': ['base', 'web', 'mail', 'nhan_su'],
    'data': ['security/security.xml', 'security/ir.model.access.csv', 'security/rules.xml',
             'data/mail_template_data.xml', 'data/ir_cron_data.xml', 'data/notification_rule_data.xml',
             'views/cham_cong_view.xml', 'views/canh_bao_cham_cong_view.xml',
             'views/notification_rule_views.xml', 'views/thong_bao_log_view.xml',
             'views/res_config_settings_view.xml',
             'wizards/import_cham_cong_wizard_view.xml', 'wizards/phan_tich_cham_cong_wizard_view.xml',
             'views/menu.xml'],
    'demo': ['demo/demo.xml'],
    'installable': True, 'application': True,
}

# tinh_luong/__manifest__.py
{
    'name': 'Tính lương',
    'summary': 'Cấu hình lương, bảng lương, phiếu lương PDF, gửi email phiếu lương',
    'author': 'Nhóm Business Internship - Đoàn Mai Lan',
    'category': 'Human Resources', 'version': '15.0.1.0.0', 'license': 'LGPL-3',
    'depends': ['nhan_su', 'cham_cong'],          # đọc dữ liệu chấm công qua depends
    'data': ['security/ir.model.access.csv', 'security/rules.xml',
             'data/mail_template_data.xml', 'data/ir_cron_data.xml', 'data/notification_rule_data.xml',
             'views/cau_hinh_luong_view.xml', 'report/bang_luong_report.xml',
             'views/bang_luong_view.xml', 'views/khen_thuong_ky_luat_view.xml',
             'views/dashboard_views.xml',
             'wizards/sinh_bang_luong_wizard_view.xml', 'wizards/xuat_bang_luong_wizard_view.xml',
             'wizards/phieu_luong_preview_wizard_view.xml', 'views/menu.xml'],
    'demo': ['demo/demo.xml'],
    'installable': True, 'application': True,
}
```

Security groups đặt ở `cham_cong` (đổi prefix XML ID thành `cham_cong.group_cham_cong_*`);
`tinh_luong` và 2 module AI tham chiếu qua prefix mới.

## 5. Tách `ir.model.access.csv`

- `cham_cong/security/ir.model.access.csv`: các dòng `model_cham_cong`, `model_canh_bao_cham_cong`,
  `model_notification_rule`, `model_thong_bao_log`, `model_phan_tich_cham_cong_wizard`, `model_import_cham_cong_wizard`,
  `model_dashboard_cham_cong_luong` (nếu dashboard về cham_cong — xem mục 7).
- `tinh_luong/security/ir.model.access.csv`: các dòng `model_cau_hinh_luong`, `model_bang_luong`,
  `model_khen_thuong_ky_luat`, `model_sinh_bang_luong_wizard`, `model_xuat_bang_luong_wizard`,
  `model_phieu_luong_preview_wizard`.
- Cột `group_id:id` đổi prefix `cham_cong_tinh_luong.` → `cham_cong.`.

## 6. Menu — tránh trùng

- `cham_cong/views/menu.xml` giữ `menu_cham_cong_root` ("Chấm công") + các menu con chấm công/cảnh báo/nhật ký/quy tắc thông báo.
- `tinh_luong/views/menu.xml` giữ `menu_tinh_luong_root` ("Tính lương") + menu lương.
- "Dashboard chấm công" (action thuộc model dashboard) đặt theo module chứa model dashboard.
- 2 module AI đổi `parent="cham_cong_tinh_luong.menu_*"` → `cham_cong.menu_cham_cong_root` / `tinh_luong.menu_tinh_luong_root`.

## 7. Điểm cần quyết định trước khi tách (hỏi giảng viên / chốt kỹ thuật)

1. `dashboard_cham_cong_luong` chứa cả thống kê chấm công LẪN nút "Chốt công & Tính lương" (tạo bảng lương)
   → đề xuất: model về `tinh_luong` (vì đọc bang_luong), menu "Dashboard chấm công" do `tinh_luong` khai báo
   dưới root Chấm công. Chấp nhận được không, hay cần tách model dashboard làm hai?
2. Có chấp nhận đổi prefix group `cham_cong_tinh_luong.group_*` → `cham_cong.group_*` (ảnh hưởng phân quyền
   đã gán cho user — cần migrate `res_groups` giữ nguyên id, chỉ đổi ir_model_data)?
3. Demo trên DB mới hay phải migrate DB `MaiLan` đang chấm?

## 8. Kịch bản migrate DB đang chạy (khi thực hiện)

```sql
-- 1. Re-home XML ID (chạy TRƯỚC khi đổi thư mục, lặp cho từng nhóm name):
UPDATE ir_model_data SET module='cham_cong'
 WHERE module='cham_cong_tinh_luong' AND name IN (/* danh sách id nhóm chấm công */);
UPDATE ir_model_data SET module='tinh_luong'
 WHERE module='cham_cong_tinh_luong' AND name IN (/* danh sách id nhóm lương */);

-- 2. Đăng ký 2 module mới là installed, module cũ thành uninstalled (KHÔNG bấm Uninstall trên UI):
INSERT INTO ir_module_module (name, state, demo, latest_version)
 VALUES ('cham_cong','installed',false,'15.0.1.0.0'), ('tinh_luong','installed',false,'15.0.1.0.0');
UPDATE ir_module_module SET state='uninstalled' WHERE name='cham_cong_tinh_luong';

-- 3. Cập nhật dependency records (ir_module_module_dependency) cho 2 module AI.
```

Sau đó: đổi tham chiếu trong 17 file của `hr_ai_payroll_calendar` + `cham_cong_ai_chatbot`,
xóa thư mục cũ, chạy `-u cham_cong,tinh_luong,hr_ai_payroll_calendar,cham_cong_ai_chatbot`,
test lại đủ 12 mục checklist trong README trước khi demo.

## 9. Phương án tối thiểu ĐÃ áp dụng trong lúc chờ duyệt

- Trên giao diện đã có **2 menu gốc riêng biệt "Chấm công" và "Tính lương"** với phân quyền riêng
  (đạt tiêu chí nhìn thấy của giảng viên).
- Manifest, demo data, README, sơ đồ business flow đã chuẩn hóa.
- Blueprint này sẵn sàng thực hiện trong ~1 buổi khi được xác nhận.

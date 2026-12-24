# HRM + Chấm công + Tính lương tích hợp Telegram API
**Odoo 15 – Đề tài: HRM + Chấm công + Tính lương**

---

## Mức 1 – Liên kết dữ liệu giữa 03 module

| Module | Model | Liên kết |
|--------|-------|----------|
| **HRM** (`nhan_su`) | `nhan_vien` | Model trung tâm: tên, mã NV, phòng ban, chức vụ, lương cơ bản, trạng thái làm việc, Telegram Chat ID |
| **Chấm công** | `cham_cong` | `Many2one → nhan_vien` (lấy tên, phòng ban, chức vụ từ HRM) |
| **Cấu hình lương** | `cau_hinh_luong` | `Many2one → nhan_vien` (lưu lương cơ bản, phụ cấp, bảo hiểm) |
| **Tính lương** | `bang_luong` | `Many2one → nhan_vien` + đọc `cham_cong` + `cau_hinh_luong` |
| **Nhật ký API** | `thong_bao_log` | `Many2one → bang_luong` (lưu log gọi Telegram API) |

**Quan hệ One2many trên nhân viên:**
- `nhan_vien.cham_cong_ids` → danh sách chấm công
- `nhan_vien.bang_luong_ids` → danh sách phiếu lương
- `nhan_vien.cau_hinh_luong_ids` → cấu hình lương

---

## Mức 2 – Tự động hóa quy trình

**Trigger:** Nút **"Chốt công tháng"** (menu: Chấm công → Chốt công tháng)

### Luồng tự động hóa
```
HRM (nhan_vien) ──► Chấm công (cham_cong) ──► Tính lương (bang_luong)
```

### Khi bấm "Chốt công tháng", hệ thống tự động:
1. Lấy danh sách nhân viên **đang làm việc** từ HRM (`trang_thai_lam_viec = 'dang_lam_viec'`)
2. Chốt toàn bộ chấm công đã xác nhận → trạng thái `Đã chốt công`
3. Tạo phiếu lương tự động cho từng nhân viên

### Phiếu lương tự lấy dữ liệu từ 2 nguồn:
| Dữ liệu | Nguồn |
|---------|-------|
| Nhân viên, Phòng ban, Chức vụ | **HRM** → `nhan_vien` |
| Lương cơ bản, Phụ cấp, Bảo hiểm | **HRM** → `cau_hinh_luong` |
| Tổng ngày công, Giờ làm | **Chấm công** → `cham_cong.so_ngay_cong` |
| Giờ tăng ca | **Chấm công** → `cham_cong.so_gio_tang_ca` |
| Số ngày nghỉ | **Chấm công** → đếm `trang_thai in (nghi, nghi_co_phep, nghi_khong_phep)` |

### Công thức tính lương
```
Lương ngày      = Lương cơ bản / Số ngày chuẩn (26)
Lương theo công = Lương ngày × Số ngày đi làm thực tế
Tiền tăng ca    = Đơn giá giờ × Hệ số × Tổng giờ tăng ca
Tổng lương      = Lương theo công + Phụ cấp + Tăng ca + Khen thưởng
Thực lĩnh       = Tổng lương - Bảo hiểm - Thuế TNCN - Kỷ luật - Khấu trừ khác
```

---

## Mức 3 – Tích hợp External API: Telegram Bot API

### External API sử dụng
**Telegram Bot API** – endpoint: `https://api.telegram.org/bot{TOKEN}/sendMessage`

### Luồng Input → Processing → Output

```
INPUT                    PROCESSING                    OUTPUT
─────────────────────    ──────────────────────────    ────────────────────────
Dữ liệu nhân viên       Format nội dung thông báo     Tin nhắn Telegram
  (từ HRM)         ──►  từ dữ liệu phiếu lương   ──►  đến Chat ID
Dữ liệu chấm công       Gọi Telegram Bot API           người nhận
  (từ cham_cong)        POST /sendMessage
Dữ liệu phiếu lương     Nhận response JSON             Trạng thái gửi
  (từ bang_luong)       Ghi log kết quả           ──►  lưu trong Odoo
Telegram Bot Token       (thong_bao_log)
  (từ ir.config_parameter)                             Nhật ký API
Chat ID                                                 (phan_hoi_api, loi)
  (từ nhan_vien hoặc
   HR Chat ID mặc định)
```

### Vị trí tích hợp API
1. **Tự động** – Ngay sau khi tạo phiếu lương từ "Chốt công tháng" (nếu bật auto-send)
2. **Thủ công** – Button **"📨 Gửi Telegram"** trên form phiếu lương (có thể gửi lại)

### Nội dung thông báo Telegram (sinh từ dữ liệu thật)
```
📋 THÔNG BÁO BẢNG LƯƠNG
──────────────────────────
👤 Nhân viên: Nguyễn Văn A
🆔 Mã NV: nguyenvana
🏢 Phòng ban: Phòng Kinh doanh
💼 Chức vụ: Nhân viên kinh doanh
──────────────────────────
📅 Kỳ lương: Tháng 6/2026
📆 Ngày công thực tế: 24 ngày
⏰ Giờ làm thêm: 8 giờ
🏖️ Ngày nghỉ: 2 ngày
──────────────────────────
💰 Lương cơ bản: 10,000,000 VNĐ
💵 Lương theo công: 9,230,769 VNĐ
⭐ Tiền tăng ca: 576,923 VNĐ
🎁 Tổng phụ cấp: 1,500,000 VNĐ
➖ Tổng khấu trừ: 1,000,000 VNĐ
✅ Thực lĩnh: 10,307,692 VNĐ
──────────────────────────
📊 Trạng thái: Đã tính – Chờ xác nhận

Vui lòng đăng nhập hệ thống Odoo để kiểm tra chi tiết phiếu lương.
```

### Cấu hình Telegram (không hardcode)
Vào **Settings → Cài đặt → Chấm công & Lương – Telegram**:
- `payroll.telegram_bot_token` – Bot Token từ @BotFather
- `payroll.telegram_default_chat_id` – Chat ID HR/Kế toán mặc định
- `payroll.telegram_tu_dong_gui` – Bật/tắt gửi tự động

### Telegram Chat ID cho nhân viên
Mở form nhân viên → trường **"Telegram Chat ID"** (nhóm "Thông tin công việc")

### Xử lý lỗi API
| Tình huống | Hành vi |
|-----------|---------|
| Token rỗng | Ghi lỗi, `telegram_trang_thai = 'loi'`, phiếu lương vẫn tạo được |
| Chat ID rỗng | Thử HR Chat ID mặc định; nếu vẫn rỗng → ghi lỗi |
| Mất mạng | Bắt `ConnectionError`, ghi lỗi vào `telegram_loi` |
| Timeout (15s) | Bắt `Timeout`, ghi lỗi |
| Token sai | Telegram trả `{"ok": false, "description": "..."}`, ghi vào log |
| Gửi lỗi | Phiếu lương **không bị crash**, chỉ `telegram_trang_thai = 'loi'` |

### Trạng thái Telegram trong phiếu lương
- `chua_gui` – Chưa gửi
- `da_gui` – Đã gửi thành công
- `loi` – Gửi lỗi (xem chi tiết trong tab Thông báo Telegram)

---

## Sơ đồ Business Flow (BPMN/Swimlane)

```
┌─────────┬──────────────────┬──────────────────────────────┬──────────────────┐
│   HR    │    Nhân viên     │       Hệ thống Odoo          │  Telegram API    │
├─────────┼──────────────────┼──────────────────────────────┼──────────────────┤
│ Tạo hồ │                  │                              │                  │
│ sơ NV  │                  │                              │                  │
│ (HRM)  │                  │                              │                  │
│   │     │                  │                              │                  │
│   │     │ Phát sinh dữ     │                              │                  │
│   │     │ liệu chấm công   │                              │                  │
│   │     │ (giờ vào/ra)  ──►│ Lưu cham_cong              │                  │
│   │     │                  │                              │                  │
│ Chọn   │                  │                              │                  │
│ tháng/ │                  │                              │                  │
│ năm    │                  │                              │                  │
│   │     │                  │                              │                  │
│ Bấm   ─────────────────────►[TRIGGER MỨC 2]             │                  │
│ "Chốt  │                  │ Tổng hợp chấm công          │                  │
│ công   │                  │ Lấy lương cơ bản từ HRM     │                  │
│ tháng" │                  │ Tạo phiếu lương (bang_luong) │                  │
│         │                  │           │                  │                  │
│         │                  │           ▼                  │                  │
│         │                  │ [TRIGGER MỨC 3]             │                  │
│         │                  │ Format nội dung thông báo ──►│ POST sendMessage │
│         │                  │ Gọi Telegram Bot API        │ Gửi tin nhắn    │
│         │                  │ Nhận response JSON         ◄─│ đến Chat ID     │
│         │                  │ Lưu thong_bao_log           │                  │
│         │                  │           │                  │                  │
│ Kiểm  ◄─────────────────────│ Hiển thị kết quả          │                  │
│ tra &  │                  │ (số phiếu tạo, Telegram OK) │                  │
│ xác   │                  │                              │                  │
│ nhận  │                  │                              │                  │
│ lương  │                  │                              │                  │
└─────────┴──────────────────┴──────────────────────────────┴──────────────────┘

[TRIGGER MỨC 2] = "Chốt công tháng → Tự động tạo phiếu lương"
[TRIGGER MỨC 3] = "Input: Phiếu lương + NV + CC → Processing: Telegram API → Output: Tin nhắn + Log"
```

---

## Hướng dẫn demo từng bước

### Bước 1: Cấu hình Telegram Bot
1. Tạo bot trên Telegram: nhắn tin `@BotFather → /newbot`
2. Copy **Bot Token** (dạng `12345:AAAA...`)
3. Lấy **Chat ID**: nhắn `@userinfobot` trên Telegram
4. Vào Odoo: **Settings → Cài đặt → Chấm công & Lương – Telegram**
5. Nhập Bot Token, Chat ID mặc định, bật "Tự động gửi"

### Bước 2: Tạo nhân viên trong HRM
1. Vào **Nhân sự → Nhân viên → Tạo mới**
2. Nhập: Họ tên, Mã định danh, Email
3. Thêm **Lịch sử công tác** → chọn Phòng ban, Chức vụ
4. Nhập **Telegram Chat ID** (trường "Telegram Chat ID")
5. Trạng thái làm việc: `Đang làm việc`
6. Tạo **Cấu hình lương**: Lương cơ bản, Phụ cấp (smart button "Lương cơ bản")

### Bước 3: Nhập dữ liệu chấm công
1. Vào **Chấm công → Dữ liệu chấm công → Tạo mới**
2. Chọn Nhân viên (từ HRM), Ngày, Ca, Giờ vào, Giờ ra
3. Bấm **Xác nhận** để chuyển sang `Đã xác nhận`

### Bước 4: Chốt công tháng (Mức 2 + Mức 3)
1. Vào **Chấm công → Chốt công tháng**
2. Chọn **Tháng** và **Năm**
3. Bấm **"Chốt công tháng"**
4. Hệ thống tự động:
   - ✅ Chốt chấm công → `Đã chốt công`
   - ✅ Tạo phiếu lương (lấy dữ liệu từ HRM + Chấm công)
   - ✅ Gọi Telegram Bot API → gửi thông báo

### Bước 5: Kiểm tra phiếu lương
1. Vào **Tính lương → Bảng lương**
2. Mở phiếu lương vừa tạo
3. Kiểm tra:
   - ✅ Nhân viên, Phòng ban, Chức vụ lấy từ HRM
   - ✅ Lương cơ bản lấy từ Cấu hình lương
   - ✅ Ngày công, Giờ tăng ca lấy từ Chấm công
   - ✅ Thực lĩnh được tính tự động
   - ✅ Tab "📨 Thông báo Telegram" hiển thị trạng thái gửi và phản hồi API

### Bước 6: Kiểm tra Telegram nhận thông báo
- Mở Telegram → kiểm tra tin nhắn từ Bot

### Bước 7: Xem nhật ký API
- Vào **Tính lương → Nhật ký thông báo Telegram**
- Xem: Chat ID người nhận, nội dung đã gửi, phản hồi JSON từ Telegram API, lỗi (nếu có)

### Bước 8: Gửi lại thủ công (nếu cần)
- Mở phiếu lương → Bấm **"📨 Gửi Telegram"**
- Kết quả cập nhật trong tab Thông báo Telegram

---

## Tổng hợp các file đã sửa/thêm

### Files mới tạo
| File | Mô tả |
|------|-------|
| `models/telegram_service.py` | AbstractModel dịch vụ gọi Telegram Bot API (không hardcode) |
| `models/thong_bao_log.py` | Model log nhật ký gọi API (lưu input/output/lỗi) |
| `models/res_config_settings.py` | Kế thừa `res.config.settings` – cấu hình Telegram trong Settings |
| `views/thong_bao_log_view.xml` | View tree/form nhật ký thông báo |
| `views/res_config_settings_view.xml` | View cấu hình Telegram trong Settings |
| `data/hide_menus.xml` | Ẩn menu Quản lý văn bản |

### Files đã sửa
| File | Thay đổi |
|------|----------|
| `models/__init__.py` | Import 3 model mới |
| `models/bang_luong.py` | Thêm `import json`, 7 fields Telegram, 6 methods (build message, send, action button, log) |
| `models/nhan_vien_extend.py` | Thêm `telegram_chat_id`, `trang_thai_lam_viec` |
| `models/nhan_vien_thong_tin_mixin.py` | Thêm `store=True` cho `phong_ban_id`, `chuc_vu_id` |
| `models/cham_cong.py` | (không sửa – đã đủ) |
| `wizards/chot_cong_thang_wizard.py` | Auto-send Telegram sau tạo phiếu lương, lọc NV đang làm |
| `views/bang_luong_view.xml` | Thêm button "📨 Gửi Telegram", smart button log, tab Thông báo Telegram |
| `views/nhan_vien_extend_view.xml` | Thêm `telegram_chat_id`, `trang_thai_lam_viec`, `luong_co_ban` |
| `views/menu.xml` | Thêm menu "Nhật ký thông báo Telegram" |
| `security/ir.model.access.csv` | Thêm quyền cho `thong_bao_log` |
| `__manifest__.py` | Khai báo các file mới |

### Models được cập nhật
- `nhan_vien` (inherit): +`telegram_chat_id`, +`trang_thai_lam_viec`
- `bang_luong`: +7 fields Telegram, +phương thức gọi API
- `nhan_vien_thong_tin.mixin`: `phong_ban_id`/`chuc_vu_id` thêm `store=True`
- **Mới:** `telegram.service` (AbstractModel), `thong_bao_log`, `res.config.settings`

### API được gọi
- **Telegram Bot API** `POST https://api.telegram.org/bot{TOKEN}/sendMessage`
- **Input:** `chat_id`, `text` (sinh từ dữ liệu phiếu lương), `parse_mode='HTML'`
- **Output:** JSON `{"ok": true, "result": {"message_id": ...}}` hoặc lỗi

---

## Kết luận

Hệ thống đạt **Mức 3** vì:

> Ngoài việc tự động hóa quy trình **HRM → Chấm công → Tính lương** (Mức 2), hệ thống tích hợp **Telegram Bot API thật** để gửi thông báo bảng lương.
>
> - **Không hardcode** dữ liệu: token, chat_id, nội dung thông báo đều lấy từ database
> - **Input rõ ràng**: dữ liệu nhân viên + chấm công + phiếu lương + cấu hình API
> - **Processing rõ ràng**: gọi HTTP POST đến Telegram API, xử lý response
> - **Output rõ ràng**: tin nhắn Telegram gửi đến người nhận + log API lưu trong Odoo
> - **Xử lý lỗi**: không crash khi API lỗi, ghi log đầy đủ

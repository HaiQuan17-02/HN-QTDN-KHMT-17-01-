# BÁO CÁO BÀI TẬP LỚN

## Đề tài số 2: Chấm công + Tính lương (kết hợp Quản lý Nhân sự)

**Học phần:** Thực tập CNTT7 – Thực tập Doanh nghiệp / Hội nhập và Quản trị phần mềm doanh nghiệp
**Nền tảng:** Python Odoo 15, PostgreSQL 15, Docker
**Nguồn kế thừa:** Kho GitHub học phần của Khoa — https://github.com/FIT-DNU/Business-Internship (module `nhan_su` gốc), đã cải tiến và mở rộng theo yêu cầu đề tài.

---

# PHẦN 0. TÓM TẮT DÀNH CHO NGƯỜI CHẤM (đọc trong 1 phút)

| Tiêu chí | Trạng thái | Minh chứng nhanh |
|---|---|---|
| **Mức 1** — 3 module + tích hợp dữ liệu | ✅ Hoàn thành | 4 module, HRM là dữ liệu gốc, mọi nghiệp vụ chọn nhân viên qua Many2one, có demo data cài là test được |
| **Mức 2** — Tự động hóa liên module | ✅ Hoàn thành (mức "rất tốt": luồng qua đủ 3 module) | Nút **"Chốt công & Tính lương"**: HRM → Chấm công → Tính lương → tự gửi email/Telegram |
| **Mức 3** — AI / External API | ✅ Hoàn thành (3 tích hợp thật) | Chatbot **Groq AI**, **Telegram Bot API**, **Email SMTP Gmail** — đều có Input → Xử lý → Output, không hardcode key |
| Sơ đồ business flow | ✅ | `docs/business-flow/NhomXX_BusinessFlow_ChamCongTinhLuong.pdf` (swimlane 5 actor, đánh dấu trigger Mức 2 + điểm AI/API Mức 3) |
| README + dữ liệu mẫu | ✅ | `README.md` (thứ tự cài, cấu hình key, 8 kịch bản demo) + demo data tự nạp khi cài |
| Poster, video, đẩy GitHub | ⚠️ Việc còn lại của nhóm | Xem Phần 8 |

**Luồng end-to-end 1 câu:** HR tạo nhân viên (HRM) → cấu hình lương → nhân viên chấm công chỉ nhập giờ vào/ra, hệ thống **tự tính trạng thái** Đi muộn/Về sớm/Thiếu công và **tự bắn cảnh báo Email + Telegram** → cuối tháng HR bấm **"Chốt công & Tính lương"** → hệ thống **tự sinh bảng lương** cho toàn bộ nhân viên từ dữ liệu công + cấu hình lương → HR xác nhận → **tự gửi email phiếu lương HTML kèm PDF** → nhân viên nhận lương và có thể hỏi **Chatbot AI** về nội quy/lương bất cứ lúc nào.

---

# PHẦN 1. KIẾN TRÚC HỆ THỐNG — 4 MODULE

```
┌─────────────────────────────────────────────────────────────────┐
│                        nhan_su (HRM — DỮ LIỆU GỐC)              │
│   nhan_vien · don_vi · chuc_vu · lich_su_cong_tac · chứng chỉ   │
└───────────────┬─────────────────────────────┬───────────────────┘
                │ Many2one nhan_vien_id       │
┌───────────────▼─────────────────┐  ┌────────▼────────────────────┐
│  cham_cong_tinh_luong           │  │  hr_ai_payroll_calendar     │
│  ── Chấm công ──                │  │  · Chatbot nội quy (Groq)   │
│  cham_cong · canh_bao_cham_cong │  │  · Chatbot tính lương       │
│  ── Tính lương ──               │  │  · Lịch cuộc họp (Calendar) │
│  cau_hinh_luong · bang_luong    │  │  · Bảng lương tháng + PDF   │
│  khen_thuong_ky_luat            │  │  · Panel chấm công theo ngày│
│  ── Hạ tầng thông báo ──        │  └─────────────────────────────┘
│  notification.rule/service      │  ┌─────────────────────────────┐
│  thong_bao_log · cron           │  │  cham_cong_ai_chatbot       │
└─────────────────────────────────┘  │  Chat hội thoại AI (mở rộng)│
                                     └─────────────────────────────┘
```

| Module | Vai trò | Ghi chú |
|---|---|---|
| `nhan_su` | **HRM — module nền bắt buộc.** Hồ sơ nhân viên, phòng ban, chức vụ, quá trình công tác, chứng chỉ, dashboard, wizard tạo tài khoản đăng nhập | Kế thừa từ kho Khoa, đã cải tiến (xem 1.4) |
| `cham_cong_tinh_luong` | **2 module nghiệp vụ của đề tài** (Chấm công + Tính lương), trên giao diện tách thành **2 menu gốc riêng biệt** "Chấm công" và "Tính lương" với phân quyền riêng | Phương án tách thành 2 module kỹ thuật riêng đã thiết kế đầy đủ tại `docs/module-split-plan.md` (chưa thực hiện để không rủi ro dữ liệu — cần xác nhận giảng viên) |
| `hr_ai_payroll_calendar` | Trợ lý AI (Mức 3) + Lịch họp + Bảng lương tháng | Module mở rộng |
| `cham_cong_ai_chatbot` | Chatbot hội thoại tự do (function calling) | Module mở rộng, không trùng chức năng với module trên |

---

# PHẦN 2. MỨC 1 — TÁCH MODULE VÀ TÍCH HỢP DỮ LIỆU

> Yêu cầu: đủ 3 module, mỗi module có model/menu/view/dữ liệu riêng; HRM là dữ liệu gốc; các module khác **chọn nhân viên từ HRM, không nhập lại**; có quan hệ Many2one/One2many rõ ràng; có dữ liệu mẫu.

## 2.1. Mô hình dữ liệu và quan hệ giữa các module

**HRM (`nhan_su`) — dữ liệu gốc:**

| Model | Nội dung | Quan hệ |
|---|---|---|
| `nhan_vien` | Mã NV, họ tên, ngày sinh, giới tính, CCCD, ngày vào làm, **trạng thái làm việc**, email, SĐT, quản lý trực tiếp | `user_id` Many2one → `res.users` (đăng nhập); `quan_ly_truc_tiep_id` Many2one → chính nó |
| `don_vi` (phòng ban), `chuc_vu` | Danh mục | — |
| `lich_su_cong_tac` | Quá trình công tác | Many2one → `nhan_vien`, `don_vi`, `chuc_vu`. **Phòng ban/chức vụ hiện tại của nhân viên là field compute từ bản ghi công tác mới nhất** — thiết kế này tránh nhập trùng |
| `danh_sach_chung_chi_bang_cap` | Chứng chỉ của NV | One2many trên `nhan_vien` |

**Chấm công — mọi bản ghi đều trỏ về HRM:**

| Model | Quan hệ với HRM |
|---|---|
| `cham_cong` | `nhan_vien_id` Many2one → `nhan_vien` (**required**, chọn từ danh sách HRM, không gõ tay); mã NV/phòng ban/chức vụ là **related/compute** kéo từ HRM |
| `canh_bao_cham_cong` | `nhan_vien_id` Many2one → `nhan_vien` |

**Tính lương — đọc từ cả HRM lẫn Chấm công:**

| Model | Quan hệ |
|---|---|
| `cau_hinh_luong` | Many2one → `nhan_vien`; lương cơ bản, 4 loại phụ cấp, bảo hiểm, thuế, số ngày công chuẩn |
| `bang_luong` | Many2one → `nhan_vien`; **compute đọc `cham_cong` đã xác nhận trong tháng** (ngày công, giờ làm, tăng ca) + `cau_hinh_luong` + `khen_thuong_ky_luat` → tính ra thực lĩnh; Many2many hiển thị chi tiết chấm công của kỳ |
| `khen_thuong_ky_luat` | Many2one → `nhan_vien` |

**Module mở rộng:** `hr.meeting.calendar` (người phụ trách + người tham dự Many2many → `nhan_vien`), `hr.payroll.month/line`, `hr.chatbot.history` (Many2one → `res.users`).

➡ **Điểm nhấn khi trình bày:** không có bất kỳ chỗ nào nhập lại tên nhân viên thủ công — tất cả là Many2one về `nhan_vien`, và thông tin phòng ban/chức vụ trên chấm công/bảng lương là **related/compute tự kéo** từ quá trình công tác trong HRM (mixin `nhan_vien_thong_tin.mixin` dùng chung cho 3 model).

## 2.2. Menu, view, phân quyền — mỗi module một mảng riêng

- **3 menu gốc rõ ràng:** Quản lý nhân sự · Chấm công · Tính lương (+ Lịch). Mỗi menu có tree/form/search/graph/pivot đầy đủ, tên hoàn toàn tiếng Việt.
- **Phân quyền 4 nhóm** (`security.xml` + `ir.model.access.csv` + record rules):
  - *Nhân viên (self-service):* chỉ thấy "Chấm công của tôi", "Bảng lương của tôi" (record rule lọc theo `user_id`), hỏi chatbot.
  - *Nhân sự:* quản lý chấm công, cảnh báo, hồ sơ.
  - *Kế toán:* cấu hình lương, bảng lương, xuất Excel/PDF.
  - *Quản trị:* toàn quyền + cấu hình Quy tắc thông báo.
- Form chấm công **chỉ nhập giờ:phút** (widget `float_time`) — chọn "Ngày chấm công" một lần, không phải chọn lại ngày trong datetime picker (cải tiến UX có thật, xem 5.2).

## 2.3. Dữ liệu mẫu để giảng viên kiểm thử ngay

Khi tạo database mới có tick **"Load demonstration data"**, hệ thống tự nạp:

- 2 phòng ban, 3 chức vụ, **5 nhân viên** + quá trình công tác (`nhan_su/demo/demo.xml`);
- 5 cấu hình lương, **chấm công các ngày gần nhất tính động theo ngày cài** (đúng giờ / đi muộn / thiếu công), 2 bảng lương mẫu đã có số liệu, 1 cảnh báo (`cham_cong_tinh_luong/demo/demo.xml`);
- 5 nội quy công ty, 6 lịch họp đủ loại, đợt lương mẫu (`hr_ai_payroll_calendar/data/demo_data.xml`).

Ngoài ra có **script sinh dữ liệu lớn** `cham_cong_tinh_luong/scripts/generate_demo_attendance_salary_june_2026.py`: tạo cả tháng chấm công cho toàn bộ nhân viên (65% đúng giờ / 20% muộn / 7% về sớm / 5% thiếu công / 3% nghỉ), thưởng chuyên cần – khấu trừ đi muộn theo quy tắc, rồi tính bảng lương bằng đúng nút của hệ thống. Script **idempotent** (chạy lại không nhân đôi dữ liệu).

## 2.4. Cải tiến so với mã nguồn gốc của Khoa (yêu cầu bắt buộc "phải có cải tiến")

Module `nhan_su` gốc chỉ có CRUD nhân viên/phòng ban/chức vụ đơn giản. Nhóm đã:

1. Bổ sung field nghiệp vụ thật: giới tính, CCCD/ngày cấp/nơi cấp, ngày vào làm, **trạng thái làm việc** (đang làm/tạm nghỉ/nghỉ việc), quản lý trực tiếp, địa chỉ.
2. Tổ chức lại form nhân viên thành notebook 4 tab (Cơ bản / Công việc / Định danh / Liên quan), list view gọn đúng cột nghiệp vụ, search + filter + group by theo phòng ban/chức vụ/trạng thái.
3. Dọn manifest chuẩn (name/summary/description/license/demo thật), sửa bug khai báo file demo không tồn tại.
4. Wizard tạo tài khoản đăng nhập cho nhân viên, dashboard nhân sự.
5. Toàn bộ 3 module nghiệp vụ phía sau xây mới hoàn toàn trên nền HRM này.

---

# PHẦN 3. MỨC 2 — TỰ ĐỘNG HÓA QUY TRÌNH GIỮA CÁC MODULE

> Thang chấm: tự động hóa 1 module = yếu; 2 module = đạt; **qua đủ 3 module HRM → nghiệp vụ 1 → nghiệp vụ 2 = tốt nhất**. Dưới đây trình bày theo đúng format "trước / sau" của tài liệu hướng dẫn.

## 3.1. Trigger chính: "Chốt công & Tính lương" — luồng qua đủ 3 module ⭐

| Trước khi có tự động hóa | Sau khi có tự động hóa (hệ thống hiện tại) |
|---|---|
| HR nhập chấm công, tự chọn trạng thái đúng/muộn | Nhân viên chỉ nhập **giờ vào/giờ ra**, hệ thống **tự tính trạng thái** (Đi muộn/Về sớm/Thiếu công/Đi làm) theo ca + số phút cho phép trễ |
| Kế toán tự mở module lương, chọn từng nhân viên, tự đếm ngày công, tự tính | Bấm **1 nút "Chốt công & Tính lương"** trên Dashboard: hệ thống xác nhận toàn bộ công trong tháng → **tự sinh bảng lương cho từng nhân viên** — nhân viên lấy từ **HRM**, ngày công/giờ làm/tăng ca lấy từ **Chấm công**, lương cơ bản + phụ cấp + bảo hiểm lấy từ **Cấu hình lương**, thưởng/kỷ luật cộng trừ tự động |
| HR tự soạn mail thông báo từng người | Xác nhận bảng lương → **tự gửi email phiếu lương HTML + PDF đính kèm** cho đúng nhân viên + Telegram cho HR (chống gửi trùng bằng cờ, có nút "Gửi lại") |

**Điểm bấm demo:** *Chấm công → Dashboard chấm công → nút đỏ "Chốt công & Tính lương"*.
**Code chứng minh:** `bang_luong.action_sinh_bang_luong_thang()` — prefetch chống N+1 query, idempotent (chạy lại chỉ cập nhật bản nháp, **không đè bảng lương đã xác nhận**), kết thúc trả notification "Đã tạo X, cập nhật Y" rồi **tự mở danh sách bảng lương vừa sinh**.

## 3.2. Trigger tự tính trạng thái công (tự động hóa trong nghiệp vụ chấm công)

- Nhập giờ vào `08:30` ca hành chính → trạng thái **tự nhảy "Đi muộn" ngay trên form** (onchange) và giữ đúng khi lưu (create/write dùng chung một bộ quy tắc).
- Ưu tiên phân loại: **Thiếu công > Đi muộn > Về sớm > Đi làm**; giờ ca cấu hình được (hành chính 08:00–17:00, sáng, chiều 13:30–17:30, tối), phút cho phép trễ qua `attendance_late_grace_minutes`.
- Công tắc `auto_update_status` trên form: bật (mặc định) = trạng thái luôn bám theo giờ; tắt = HR chọn tay, hệ thống không ghi đè. Trạng thái Nghỉ/Nửa ngày luôn được tôn trọng (không suy được từ giờ).
- Giờ ca tính theo **múi giờ công ty** (`attendance_timezone`, mặc định Asia/Ho_Chi_Minh) — không phụ thuộc timezone của user thao tác (bug thật đã phát hiện và sửa, xem 5.1).

## 3.3. Hệ thống Quy tắc thông báo (notification.rule) — tự động hóa cấu hình được, không sửa code

Kiến trúc: **Sự kiện nghiệp vụ → notification.rule (admin cấu hình) → Email theo mail.template HTML + Telegram → Nhật ký thông báo**.

- 8 loại sự kiện: đi muộn, thiếu công, về sớm, bất thường, bảng lương đã tính/xác nhận/thanh toán, thông báo chung.
- Mỗi rule chọn: model áp dụng, **mẫu email** (admin tạo template mới trên UI và gắn vào rule là chạy ngay — **code chỉ hard-code event_code, không hard-code template**), bật/tắt từng kênh, kiểu người nhận (HR / nhân viên liên quan / email cố định / cả hai).
- Ràng buộc an toàn: template sai model bị chặn khi lưu; thiếu template/thiếu người nhận → ghi nhật ký "Bỏ qua" kèm lý do, không crash.
- **Nhật ký thông báo** (`thong_bao_log`): mọi lần gửi đều lưu sự kiện, quy tắc, người nhận, nội dung, trạng thái (Đã gửi/Lỗi/Bỏ qua), thông tin lỗi — minh chứng "không hardcode, dữ liệu thật".

## 3.4. Cron tự động (3 job)

| Cron | Lịch | Việc |
|---|---|---|
| Tự động gửi cảnh báo chấm công | **17:30 hàng ngày** | Quét bản ghi bất thường trong ngày chưa gửi cảnh báo → gửi Email+Telegram |
| Tự động phân tích cảnh báo | Hàng tháng | Sinh bản ghi `canh_bao_cham_cong` (đi muộn nhiều, thiếu công, lương bất thường) |
| Tự động sinh bảng lương nháp | Hàng tháng | Chạy cùng logic nút Chốt công |

## 3.5. Tự động hóa bổ trợ khác

- Sửa bảng lương chỉ được ở trạng thái Nháp; workflow Nháp → Đã tính → Đã xác nhận → Đã thanh toán, mỗi bước chuyển tự bắn sự kiện thông báo tương ứng, có cờ chống gửi trùng **riêng từng sự kiện**.
- Màn hình **Lịch**: click một ngày → panel bên phải tự hiển thị danh sách chấm công của ngày đó (tên, giờ vào→ra, badge màu theo trạng thái) + tổng quan tháng + **ngày tính lương đọc từ lịch họp loại "Chốt công/Thanh toán lương"** — tích hợp dữ liệu Lịch ↔ Chấm công ↔ Tính lương ngay trên một màn hình.
- Import chấm công CSV/XLSX, xuất Excel bảng lương, in PDF phiếu lương/danh sách bảng lương (QWeb report, có ô chữ ký).

---

# PHẦN 4. MỨC 3 — AI VÀ EXTERNAL API (Input → Xử lý → Output rõ ràng)

> Thang chấm yêu cầu: có đầu vào – xử lý – đầu ra thật, không phải nút "AI" hình thức, không dữ liệu giả lập. **Cả 3 tích hợp dưới đây đều đọc/ghi dữ liệu thật trong DB và key/token đều lưu `ir.config_parameter`, không hard-code trong code.**

## 4.1. Chatbot AI — Groq API (LLM)

**a) Chatbot nội quy công ty** (*Quản lý nhân sự → Chatbot nội quy*, nhân viên vào từ menu Chấm công):

| | Chi tiết |
|---|---|
| **Input** | Câu hỏi tiếng Việt của nhân viên: "Đi muộn bị phạt bao nhiêu?", "Quy định nghỉ phép thế nào?" |
| **Xử lý** | Gom toàn bộ **nội quy đang hiệu lực** (model `hr.company.rule` — admin soạn trên UI, 5 nhóm: lương/chấm công/nghỉ phép/phụ cấp/kỷ luật) làm ngữ cảnh → gọi **Groq API** (chat completions, model `llama-3.3-70b-versatile`) với system prompt **ép chỉ trả lời dựa trên nội quy, cấm bịa**. Không có key hoặc API lỗi → **fallback**: thuật toán chấm điểm từ khóa (bỏ dấu tiếng Việt) tìm nội quy khớp nhất — chatbot vẫn hoạt động offline |
| **Output** | Câu trả lời hiển thị trên wizard; **mọi lượt hỏi lưu vào `hr.chatbot.history`** (người hỏi, câu hỏi, trả lời, thời gian, nguồn Groq/nội bộ) — HR xem được lịch sử, nhân viên chỉ xem của mình (record rule) |

**b) Chatbot tính lương** (*Tính lương → Chatbot tính lương*):

| | Chi tiết |
|---|---|
| **Input** | "Lương tháng này của tôi là bao nhiêu?", "Tôi bị phạt đi muộn bao nhiêu?", "Tháng này tôi đi làm bao nhiêu ngày?" |
| **Xử lý** | Nhận diện ý định câu hỏi → truy vấn **dữ liệu thật** (chấm công + cấu hình lương trong DB) và tính theo công thức. **Chủ ý không đưa số liệu lương qua LLM** để không sai/lộ số liệu. **Phân quyền chặt ở tầng Python:** nhân viên thường bị ép hỏi về chính mình kể cả khi cố truyền id người khác (đã test); HR/Kế toán được chọn nhân viên khác |
| **Output** | Trả lời đầy đủ: lương cơ bản, ngày công thực tế/chuẩn, lương theo ngày, phụ cấp, phạt, thực lãnh — khớp 100% bảng lương; lưu lịch sử hỏi đáp |

**c) Chat hội thoại** (`cham_cong_ai_chatbot`): giao diện chat tự do trong Odoo, có function calling thao tác nghiệp vụ — module mở rộng, demo phụ.

## 4.2. Telegram Bot API

| | Chi tiết |
|---|---|
| **Input** | Sự kiện nghiệp vụ phát sinh: bản ghi đi muộn/thiếu công/về sớm mới; bảng lương chuyển trạng thái |
| **Xử lý** | Quy tắc thông báo xác định sự kiện nào gửi → POST `https://api.telegram.org/bot{token}/sendMessage` (token + chat_id đọc từ `ir.config_parameter`: `telegram_bot_token`, `telegram_chat_id`, công tắc `telegram_enabled`). Timeout, try/except đầy đủ — **lỗi API không bao giờ làm crash Odoo**, chỉ ghi log |
| **Output** | Tin nhắn realtime đến điện thoại HR: "[CẢNH BÁO CHẤM CÔNG] Nhân viên… Giờ vào… Số phút đi muộn…"; kết quả (ok/lỗi) lưu Nhật ký thông báo |

## 4.3. Email SMTP (Gmail) — mail.template QWeb HTML

| | Chi tiết |
|---|---|
| **Input** | Bản ghi chấm công đi muộn / bảng lương được xác nhận |
| **Xử lý** | Render **mail.template QWeb** (cú pháp Odoo 15 chuẩn: subject `{{ object… }}`, body `<t t-out=…/>` — không còn `${…}` lỗi thời): template "Cảnh báo chấm công muộn" (HTML nền xanh) và "Phiếu lương nhân viên" (**bảng 15 dòng**: lương cơ bản, ngày công chuẩn/thực tế, giờ làm, tăng ca, phụ cấp, khen thưởng, kỷ luật, bảo hiểm, thuế TNCN, khấu trừ, thực lãnh — tiền định dạng `10.000.000 VNĐ`, kèm **PDF phiếu lương đính kèm**). Gửi qua Outgoing Mail Server `smtp.gmail.com:587 STARTTLS + App Password`. Chống gửi trùng bằng cờ `email_da_gui`/`late_email_sent` + nút "Gửi lại" |
| **Output** | Email HTML về hộp thư nhân viên/HR (đã demo nhận thật trên Gmail); trạng thái sent/exception tra được ở Settings → Emails + Nhật ký thông báo |

## 4.4. Bảng cấu hình tập trung (chứng minh không hard-code)

*Cài đặt → Cấu hình chung* có 2 khối riêng, chỉ Admin thấy:

| Key trong `ir.config_parameter` | Ý nghĩa |
|---|---|
| `groq_api_key`, `groq_model` | Groq API |
| `telegram_bot_token`, `telegram_chat_id`, `telegram_enabled` | Telegram |
| `email_notification_enabled`, `notification_hr_email` | Email cảnh báo |
| `meeting_notification_enabled`, `payroll_notification_enabled` | Bật/tắt từng loại thông báo |
| `attendance_late_grace_minutes`, `attendance_timezone` | Nghiệp vụ chấm công |

---

# PHẦN 5. NHỮNG VẤN ĐỀ KỸ THUẬT ĐÃ GẶP VÀ CÁCH GIẢI QUYẾT

> Phần này quan trọng cho **liêm chính học thuật**: chứng minh nhóm hiểu code, tự chẩn đoán và sửa lỗi thật chứ không dùng AI sinh code thụ động. Mỗi mục đều kể được "triệu chứng → truy vết → nguyên nhân → cách sửa".

## 5.1. Bug timezone: cài lên máy khác là toàn bộ trạng thái công sai

- **Triệu chứng:** trên database mới, mọi bản ghi 08:00–17:00 đều bị phân loại "Về sớm".
- **Truy vết:** hàm phân loại dùng timezone của **user đang thao tác**; user hệ thống trên DB mới mang tz Brussels → 08:00 VN bị hiểu là 03:00 sáng.
- **Giải pháp:** giờ ca làm việc phải theo **múi giờ công ty**, không theo user → thêm param `attendance_timezone` (mặc định Asia/Ho_Chi_Minh) dùng thống nhất cho phân loại + ô nhập giờ.

## 5.2. Nhập giờ kiểu float_time và 2 bug ORM sâu

- Muốn người dùng chỉ nhập `08:15` thay vì chọn cả ngày-giờ → thêm `gio_vao_float/gio_ra_float` (compute + inverse, widget `float_time`), tự ghép với "Ngày chấm công" thành Datetime UTC.
- **Bug 1:** hai field float dùng chung một hàm compute → khi gán `gio_vao`, framework invalidate cache của cả hai, đọc `gio_ra_float` ngay sau đó bị recompute từ giá trị cũ → mất giờ ra. **Sửa:** tách 2 compute riêng + đọc giá trị vào biến cục bộ trước khi gán.
- **Bug 2:** phép gán trực tiếp trong inverse (`record.gio_vao = ...`) kích hoạt một `write()` lồng khiến hook tự tính trạng thái chạy sớm và ghi đè lựa chọn của người dùng. **Sửa:** inverse ghi bằng `write()` kèm context skip, để hook tầng ngoài quyết định.

## 5.3. Email template hiển thị sai ("0 ngày công nhưng thực nhận 17,5 triệu")

- **Nguyên nhân 1:** template trong DB dùng cú pháp Odoo 14 (`${object.x}`) — Odoo 15 đổi sang `{{ }}` cho subject và **QWeb `<t t-out>`** cho body (body_html của mail.template render bằng engine qweb) → placeholder hiện nguyên văn.
- **Nguyên nhân 2:** template gọi field **không tồn tại** (`so_ngay_cong`, `phu_cap`, `thuong`…) có guard `else 0` nên hiện 0, trong khi `tong_luong` tồn tại nên hiện số lớn → nhìn như dữ liệu ảo dù model tính đúng.
- **Nguyên nhân 3 (kinh nghiệm hay):** `body_html` trả về đối tượng `Markup` — hàm `.replace()` của Markup **tự escape chuỗi tìm kiếm** nên script sửa hàng loạt không khớp; phải ép `str()` trước.
- **Giải pháp:** viết lại 2 template chuẩn QWeb với đúng tên field đã kiểm tra qua `_fields`, thêm helper `fmt_vnd()` trên model, phiếu 0 ngày công hiện **ô cảnh báo vàng giải thích** thay vì im lặng.

## 5.4. Bug "chọn Đi muộn lưu xong nhảy về Đi làm" và ngược lại

- Xung đột giữa 2 yêu cầu: "trạng thái bám theo giờ" vs "tôn trọng lựa chọn tay". Heuristic "trang_thai có trong vals = chọn tay" thất bại vì form Odoo echo lại giá trị cũ.
- **Giải pháp cuối:** field `auto_update_status` (mặc định bật = giờ là nguồn sự thật; tắt = giữ trạng thái tay) — minh bạch, người dùng kiểm soát được, cả hai use-case đều sống. Kèm đợt "heal" tính lại 18 bản ghi tồn đọng sai trạng thái.

## 5.5. Bug cài đặt trên database mới (giảng viên chấm sẽ gặp)

- Manifest nạp `mail_template_data.xml` **trước** report mà nó tham chiếu → ParseError khi cài fresh (trên DB cũ không lộ vì record đã tồn tại). Menuitem khai báo trong file view nạp trước menu cha → lỗi tương tự. **Đã sửa thứ tự nạp và kiểm chứng bằng cách cài thật lên database mới có demo data: 0 lỗi.**
- Khai báo `demo/demo.xml` trong manifest nhưng file không tồn tại → tạo demo thật.

## 5.6. Các kỹ thuật đáng nói khác

- **Idempotent mọi nơi:** sinh bảng lương, script demo, khen thưởng/kỷ luật đều chống nhân đôi khi chạy lại (kể cả xử lý model tự ghi đè field `name` phải đổi khóa dedupe sang `ghi_chu`).
- **Chống spam thông báo:** cờ riêng từng loại cảnh báo/sự kiện; kênh tắt thì giữ cờ để cron gửi bù khi bật lại; test tự động tắt rule tạm thời để không bắn hàng loạt tin thật.
- **Prefetch chống N+1** khi sinh bảng lương hàng loạt; **Chart.js nạp lazy từ thư viện local của Odoo** (dashboard chạy offline, không CDN); JS calendar mở rộng bằng `js_class` chuẩn Odoo 15 không phá view gốc.
- Số liệu biểu đồ dashboard và danh sách **dùng chung một hàm domain** (`_get_attendance_warning_domain/stats`) → không bao giờ lệch nhau.

---

# PHẦN 6. SƠ ĐỒ BUSINESS FLOW (yêu cầu bắt buộc nộp GitHub)

- **File:** `docs/business-flow/NhomXX_BusinessFlow_ChamCongTinhLuong.pdf` (kèm nguồn `.html` và `.drawio`). ⚠️ **Nhớ đổi "NhomXX" thành số nhóm thật trước khi nộp.**
- **Dạng:** Swimlane 1 trang A4 ngang, **5 actor** (HR, Nhân viên, Hệ thống Odoo, Quản lý, Kế toán), **9 bước happy path** đánh số ①→⑨ (trong giới hạn 8–15 bước).
- Đánh dấu rõ **3 trigger Mức 2** (viền cam đứt): Chốt công & Tính lương · Tự động sinh bảng lương · Tự động gửi thông báo.
- Bảng **3 điểm AI/API Mức 3** với đủ cột Input – Xử lý – Output (Groq, Telegram, SMTP).
- README đã có 1–2 dòng mô tả sơ đồ theo đúng yêu cầu minh bạch.

---

# PHẦN 7. KỊCH BẢN DEMO KHI BẢO VỆ (8 bước, ~10 phút)

1. **Mức 1 — dữ liệu gốc HRM:** tạo nhân viên mới (form 4 tab) → sang Chấm công tạo bản ghi → chỉ ra ô "Nhân viên" là dropdown chọn từ HRM, phòng ban/chức vụ tự kéo về.
2. **Mức 2 — tự tính trạng thái:** nhập giờ vào `08:30` → trạng thái nhảy "Đi muộn" ngay trên form; sửa về `08:00` → tự đổi "Đi làm". Bật/tắt công tắc "Tự tính trạng thái theo giờ" để show quyền kiểm soát.
3. **Mức 3 — cảnh báo realtime:** lưu bản ghi đi muộn → mở Gmail (email HTML xanh) + Telegram trên điện thoại (tin cảnh báo) → mở *Tính lương → Nhật ký thông báo* chỉ vào dòng log tương ứng.
4. **Mức 2 luồng 3 module:** *Dashboard chấm công* → bấm nút đỏ **"Chốt công & Tính lương"** → danh sách bảng lương tự sinh mở ra, mở 1 phiếu chỉ rõ: nhân viên từ HRM, ngày công từ Chấm công, lương từ Cấu hình lương.
5. **Xác nhận + phiếu lương:** xác nhận bảng lương → email phiếu lương 15 dòng + PDF về Gmail; in "Danh sách bảng lương" PDF có ô chữ ký.
6. **Mức 3 — chatbot:** Chatbot nội quy hỏi "Đi muộn bị phạt bao nhiêu?" (trả lời từ nội quy); Chatbot tính lương hỏi "Lương tháng này của tôi?" — **đăng nhập bằng tài khoản nhân viên** để show phân quyền chỉ xem được lương mình.
7. **Quy tắc thông báo:** mở *Tính lương → Quy tắc thông báo* — đổi template của sự kiện đi muộn sang template khác → tạo bản ghi muộn mới → email đổi theo, **không sửa code**.
8. **Lịch:** click 1 ngày trên *Lịch → Cuộc họp* → panel phải hiện danh sách chấm công ngày đó có màu; card "Ngày tính lương" đọc từ lịch họp.

**Câu hỏi giảng viên có thể hỏi & ý trả lời:**

| Câu hỏi | Ý trả lời |
|---|---|
| Vì sao Chấm công + Tính lương chung 1 module kỹ thuật? | Trên UI đã tách 2 menu gốc + phân quyền riêng; tách module kỹ thuật đụng `ir_model_data` của DB đang chạy (17 tham chiếu chéo từ 2 module khác) — đã có blueprint đầy đủ tại `docs/module-split-plan.md`, xin ý kiến thầy/cô trước khi phẫu thuật |
| Trạng thái đi muộn tính thế nào? | Giờ vào (đổi về múi giờ công ty) so với giờ bắt đầu ca + phút cho phép trễ (param); ưu tiên Thiếu công > Muộn > Về sớm; code tại `cham_cong._tinh_trang_thai_tu_dong()` |
| Nếu Groq API chết thì chatbot còn chạy không? | Còn — fallback chấm điểm từ khóa trên nội quy nội bộ, đồng thời chatbot lương vốn không phụ thuộc LLM |
| Làm sao chứng minh không gửi trùng thông báo? | Cờ chống trùng riêng từng kênh/sự kiện + Nhật ký thông báo; demo lưu lại bản ghi đã gửi → log không tăng |
| Công thức lương? | Lương theo công = lương cơ bản / ngày công chuẩn × ngày đi làm; + phụ cấp + tăng ca (đơn giá giờ × hệ số 1.5) + thưởng − bảo hiểm − thuế − kỷ luật; hiển thị ngay trên phiếu lương |

---

# PHẦN 8. VIỆC CÒN LẠI NHÓM PHẢI TỰ HOÀN THIỆN TRƯỚC KHI NỘP

| Việc | Yêu cầu gốc | Gợi ý |
|---|---|---|
| **Đẩy GitHub với lịch sử commit theo tiến độ** | Bắt buộc (liêm chính: không được chỉ commit 1 lần cuối kỳ, phải có commit theo thành viên) | Chia commit theo từng tính năng/thành viên; viết mô tả phần việc từng người trong README hoặc Wiki |
| **Poster giới thiệu hệ thống** | Bắt buộc | Lấy kiến trúc ở Phần 1 + luồng 9 bước + 3 điểm AI/API làm nội dung; màu theo dashboard |
| **Đổi `NhomXX`** trong tên file business flow | Quy cách nộp | `docs/business-flow/` |
| **Ghi nguồn kho Khoa vào README** | Bắt buộc ("phải ghi nguồn tham khảo") | Thêm mục "Nguồn kế thừa: FIT-DNU/Business-Internship, các cải tiến liệt kê tại Phần 2.4 báo cáo này" |
| **Video giới thiệu sản phẩm** | Khuyến khích (Mức nâng cao) | Quay đúng kịch bản 8 bước ở Phần 7, để vào `docs/videos/` |
| Ảnh chụp màn hình | Minh chứng | Chụp mỗi bước demo bỏ vào `docs/images/` |
| Điền tên nhóm/thành viên | — | Manifest hiện để "Nhóm Business Internship - Đoàn Mai Lan", sửa theo danh sách nhóm thật |

---

# PHỤ LỤC A. THỐNG KÊ SẢN PHẨM

- **4 module** — khoảng **20 model nghiệp vụ**, 10+ wizard, 2 report PDF QWeb, 3 cron, 2 mail template HTML, 1 rule engine thông báo, 3 dashboard, 1 calendar view mở rộng bằng JS.
- **Tài liệu:** `README.md` (cài đặt, cấu hình API, 8 kịch bản demo), `docs/business-flow/` (PDF + drawio), `docs/module-split-plan.md`, script demo data, file báo cáo này.
- **Kiểm thử:** mọi tính năng đều được test bằng dữ liệu thật trên database `MaiLan` (email về Gmail thật, Telegram về điện thoại thật) + cài thử fresh database có demo data thành công 0 lỗi; các test case chi tiết nằm trong lịch sử phát triển.

# PHỤ LỤC B. HƯỚNG DẪN CÀI ĐẶT NHANH (cho người chấm)

```bash
# 1. Khởi động hệ thống
docker compose up -d          # Odoo 15 tại http://localhost:8069

# 2. Tạo database MỚI, tick "Load demonstration data" rồi cài theo thứ tự:
#    nhan_su → cham_cong_tinh_luong → hr_ai_payroll_calendar → cham_cong_ai_chatbot
# (hoặc bằng lệnh)
docker exec odoo15 odoo -d <TEN_DB> -i nhan_su,cham_cong_tinh_luong,hr_ai_payroll_calendar,cham_cong_ai_chatbot \
  --db_host=odoo_db --db_port=5432 --db_user=odoo --db_password=odoo \
  --addons-path=/usr/lib/python3/dist-packages/odoo/addons,/mnt/extra-addons --stop-after-init
docker restart odoo15

# 3. Cấu hình Mức 3 (Settings → Cấu hình chung):
#    - Groq API Key (console.groq.com — miễn phí)
#    - Telegram Bot Token (@BotFather) + Chat ID (@userinfobot)
#    - SMTP Gmail: smtp.gmail.com / 587 / STARTTLS / App Password
```

Chi tiết đầy đủ hơn: xem `README.md` ở gốc repo.

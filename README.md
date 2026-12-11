<h2 align="center">
    <a href="https://dainam.edu.vn/vi/khoa-cong-nghe-thong-tin">
    🎓 Faculty of Information Technology (DaiNam University)
    </a>
</h2>
<h2 align="center">
   Hệ thống quản lý nhân sự, chấm công và tính lương trên nền tảng Odoo 20
</h2>
<div align="center">
    <p align="center">
        <img src="docs/logo/aiotlab_logo.png" alt="AIoTLab Logo" width="170"/>
        <img src="docs/logo/fitdnu_logo.png" alt="FIT DNU Logo" width="180"/>
        <img src="docs/logo/dnu_logo.png" alt="DaiNam University Logo" width="200"/>
    </p>

[![AIoTLab](https://img.shields.io/badge/AIoTLab-green?style=for-the-badge)](https://www.facebook.com/DNUAIoTLab)
[![Faculty of Information Technology](https://img.shields.io/badge/Faculty%20of%20Information%20Technology-blue?style=for-the-badge)](https://dainam.edu.vn/vi/khoa-cong-nghe-thong-tin)
[![DaiNam University](https://img.shields.io/badge/DaiNam%20University-orange?style=for-the-badge)](https://dainam.edu.vn)
</div>

## 1. Tổng quan về hệ thống

Hệ thống được xây dựng trên nền tảng **Odoo 20** nhằm hỗ trợ doanh nghiệp quản lý tập trung các nghiệp vụ cốt lõi: **quản lý nhân sự, chấm công và tính lương** (Đề tài số 2 — Bài tập lớn học phần Thực tập Doanh nghiệp / Hội nhập và Quản trị phần mềm doanh nghiệp). Hệ thống thiết kế theo mô hình ERP module hóa: mỗi nghiệp vụ là một module độc lập nhưng liên kết và chia sẻ dữ liệu chặt chẽ, trong đó **module Quản lý nhân sự đóng vai trò dữ liệu gốc** — mọi bản ghi chấm công, bảng lương, lịch họp đều chọn nhân viên từ HRM, không nhập lại thủ công.

Điểm nổi bật của hệ thống là mức độ **tự động hóa quy trình**: nhân viên chỉ nhập giờ vào/ra, hệ thống tự phân loại trạng thái công (đi muộn, về sớm, thiếu công) và tự gửi cảnh báo; cuối tháng chỉ cần một nút **"Chốt công & Tính lương"** để sinh bảng lương cho toàn bộ nhân viên từ dữ liệu công thực tế và cấu hình lương. Bên cạnh đó, hệ thống tích hợp **Chatbot AI (Groq API)** hỗ trợ tra cứu nội quy và hỏi đáp về lương, gửi thông báo thời gian thực qua **Telegram Bot API** và **Email SMTP (Gmail)** — tiệm cận nhu cầu vận hành thực tế của doanh nghiệp hiện nay.

> **Nguồn kế thừa:** module `nhan_su` từ kho học phần của Khoa — [FIT-DNU/Business-Internship](https://github.com/FIT-DNU/Business-Internship), đã được cải tiến (bổ sung trạng thái làm việc, CCCD, ngày vào làm, quản lý trực tiếp; tổ chức lại form/list/search; chuẩn hóa manifest, demo data, phân quyền) và phát triển mới toàn bộ các module nghiệp vụ phía trên.

## 2. Các chức năng chính

Hệ thống gồm 4 module, cài đặt theo thứ tự: `nhan_su` → `cham_cong_tinh_luong` → `hr_ai_payroll_calendar` → `cham_cong_ai_chatbot`.

### 2.1. Quản lý nhân sự (`nhan_su` — module nền)
- Quản lý hồ sơ nhân viên (thông tin cơ bản, công việc, định danh CCCD, trạng thái làm việc), phòng ban, chức vụ, quá trình công tác, chứng chỉ bằng cấp.
- Phòng ban/chức vụ hiện tại của nhân viên tự xác định từ quá trình công tác — không nhập trùng dữ liệu.
- Phân quyền người dùng theo 4 vai trò: Nhân viên – Nhân sự – Kế toán – Quản trị; wizard tạo tài khoản đăng nhập cho nhân viên; dashboard thống kê nhân sự.

### 2.2. Quản lý chấm công (menu **Chấm công**)
- Chấm công hàng ngày theo ca (hành chính/sáng/chiều/tối): chỉ nhập **giờ vào – giờ ra** dạng `08:15`, hệ thống tự ghép ngày và **tự phân loại trạng thái**: Đi làm đúng giờ / Đi muộn / Về sớm / Thiếu công (ưu tiên nghiệp vụ rõ ràng, có số phút cho phép trễ cấu hình được, tính theo múi giờ công ty).
- Tự động **gửi cảnh báo Email (template HTML) + Telegram** khi phát sinh chấm công bất thường, theo **Quy tắc thông báo** cấu hình được trên giao diện; chống gửi trùng; toàn bộ lịch sử lưu trong **Nhật ký thông báo**.
- Cảnh báo thông minh theo tháng (đi muộn nhiều, thiếu công, lương bất thường), cron quét 17:30 hàng ngày, import chấm công từ CSV/XLSX, báo cáo graph/pivot.

### 2.3. Quản lý tính lương (menu **Tính lương**)
- Cấu hình lương từng nhân viên: lương cơ bản, 4 loại phụ cấp, bảo hiểm, thuế TNCN, số ngày công chuẩn.
- **Tự động tính lương**: nút "Chốt công & Tính lương" xác nhận công cả tháng và sinh bảng lương cho toàn bộ nhân viên — nhân viên lấy từ HRM, ngày công/giờ làm/tăng ca từ Chấm công, cộng thưởng trừ kỷ luật tự động; workflow Nháp → Đã tính → Đã xác nhận → Đã thanh toán.
- **In phiếu lương PDF, in danh sách bảng lương** (có ô chữ ký), xuất Excel; khi xác nhận bảng lương hệ thống **tự gửi email phiếu lương HTML 15 dòng kèm PDF** cho từng nhân viên (chống gửi trùng, có nút gửi lại).
- Dashboard quỹ lương 6 tháng + phân bổ cảnh báo (biểu đồ Chart.js, số liệu khớp danh sách).

### 2.4. Trợ lý AI & Lịch họp (`hr_ai_payroll_calendar`, `cham_cong_ai_chatbot`)
- **Chatbot nội quy**: nhân viên hỏi bằng tiếng Việt ("Đi muộn bị phạt bao nhiêu?"), hệ thống ghép câu hỏi với dữ liệu nội quy công ty và gọi **Groq API** trả lời — chỉ trả lời theo nội quy, không bịa; mất kết nối API vẫn hoạt động nhờ cơ chế fallback nội bộ; mọi lượt hỏi lưu lịch sử.
- **Chatbot tính lương**: trả lời từ dữ liệu thật trong hệ thống (lương tháng này, số ngày công, tiền phạt đi muộn...), **phân quyền chặt — nhân viên chỉ hỏi được lương của chính mình**.
- **Lịch cuộc họp** dạng Calendar (ngày/tuần/tháng/năm, màu theo loại lịch) kèm **panel chấm công theo ngày**: click một ngày trên lịch, panel hiển thị ngay danh sách chấm công của ngày đó và ngày tính lương đọc từ lịch "Chốt công/Thanh toán lương"; chatbot hội thoại tự do (module mở rộng).

📄 Sơ đồ luồng nghiệp vụ end-to-end (swimlane 5 actor, đánh dấu trigger tự động hóa Mức 2 và điểm AI/API Mức 3 kèm Input–Xử lý–Output): [docs/business-flow/NhomXX_BusinessFlow_ChamCongTinhLuong.pdf](docs/business-flow/NhomXX_BusinessFlow_ChamCongTinhLuong.pdf)

## 3. Công nghệ sử dụng

![OS](https://img.shields.io/badge/OS-Ubuntu%20%2F%20macOS-orange?logo=ubuntu&logoColor=white)
![ERP](https://img.shields.io/badge/ERP-Odoo%2020-purple)
[![Python](https://img.shields.io/badge/Python-3.12-blue)](https://www.python.org/)
![Database](https://img.shields.io/badge/Database-PostgreSQL%2015-blue?logo=postgresql&logoColor=white)
![Container](https://img.shields.io/badge/Container-Docker-blue?logo=docker&logoColor=white)
![AI](https://img.shields.io/badge/AI-Groq%20API%20(LLM)-black)
![Telegram](https://img.shields.io/badge/API-Telegram%20Bot-26A5E4?logo=telegram&logoColor=white)
![Email](https://img.shields.io/badge/Email-SMTP%20Gmail-red?logo=gmail&logoColor=white)
![Repository](https://img.shields.io/badge/Repository-GitHub-black?logo=github&logoColor=white)

Hệ thống chạy hoàn toàn trên **Docker** (container `odoo20` + PostgreSQL `odoo_db`), lõi ERP là **Odoo 20** với các module viết bằng **Python + XML/OWL**. Tầng tích hợp gồm **Groq API** (chatbot LLM), **Telegram Bot API** (cảnh báo realtime), **SMTP Gmail** (email template HTML + PDF đính kèm bằng wkhtmltopdf), biểu đồ dashboard dùng **Chart.js** bản local của Odoo (chạy được offline). Mã nguồn quản lý trên **GitHub**.

## 4. Cài đặt công cụ, môi trường và các thư viện cần thiết

### 4.1. Clone project

```bash
git clone https://github.com/FIT-DNU/Business-Internship.git   # kho gốc của Khoa (nguồn kế thừa)
git clone <repository-cua-nhom>                                 # kho của nhóm
cd Business-Internship
```

### 4.2. Yêu cầu môi trường

Chỉ cần cài **Docker** và **Docker Compose** (toàn bộ Odoo, PostgreSQL, wkhtmltopdf đã đóng gói trong container — không cần cài Python/thư viện thủ công trên máy host).

### 4.3. Khởi động hệ thống

```bash
docker compose up -d
```

Hai container sẽ chạy: `odoo20` (Odoo 20, cổng **8069**) và `odoo_db` (PostgreSQL 15). Truy cập hệ thống tại **http://localhost:8069/**.

### 4.4. Tạo database và cài module

1. Tạo database mới, **tick "Load demonstration data"** — hệ thống tự nạp dữ liệu mẫu để kiểm thử ngay: 2 phòng ban, 3 chức vụ, **5 nhân viên**, cấu hình lương, chấm công các ngày gần nhất (đúng giờ / đi muộn / thiếu công — ngày tính động theo ngày cài), 2 bảng lương mẫu, nội quy công ty, 6 lịch họp.
2. Vào **Apps → Update Apps List**, cài theo thứ tự: `nhan_su` → `cham_cong_tinh_luong` → `hr_ai_payroll_calendar` → `cham_cong_ai_chatbot`.

Hoặc cài bằng dòng lệnh:

```bash
docker exec odoo20 odoo -d <TEN_DB> -i nhan_su,cham_cong_tinh_luong,hr_ai_payroll_calendar,cham_cong_ai_chatbot \
  --db_host=odoo_db --db_port=5432 --db_user=odoo --db_password=odoo \
  --addons-path=/usr/lib/python3/dist-packages/odoo/addons,/mnt/extra-addons \
  --stop-after-init
docker restart odoo20
```

Khi sửa code, cập nhật module bằng tham số `-u <ten_module>` với cùng cú pháp trên.

### 4.5. Cấu hình AI/API (không hard-code trong mã nguồn)

Tất cả key/token lưu trong **System Parameters** (`ir.config_parameter`), nhập tại **Cài đặt → Cấu hình chung** (chỉ Admin thấy):

| Cấu hình | Key | Ghi chú |
|---|---|---|
| Groq API | `groq_api_key`, `groq_model` | Lấy miễn phí tại console.groq.com; bỏ trống → chatbot chạy chế độ fallback nội bộ |
| Telegram | `telegram_bot_token`, `telegram_chat_id`, `telegram_enabled` | Bot tạo qua @BotFather, Chat ID qua @userinfobot |
| Email cảnh báo | `email_notification_enabled`, `notification_hr_email` | Công tắc tổng + email HR nhận cảnh báo |
| Chấm công | `attendance_late_grace_minutes`, `attendance_timezone` | Phút cho phép trễ (mặc định 5); múi giờ ca làm việc (mặc định Asia/Ho_Chi_Minh) |

**SMTP Gmail** (Settings → Technical → Email → Outgoing Mail Servers): `smtp.gmail.com`, port `587`, `TLS (STARTTLS)`, mật khẩu là **App Password** (bật 2FA rồi tạo tại myaccount.google.com/apppasswords) → bấm *Test Connection*.

### 4.6. Kịch bản demo nhanh (8 bước)

1. Tạo nhân viên mới tại *Quản lý nhân sự → Hồ sơ nhân viên* (kèm Quá trình công tác).
2. *Chấm công → Dữ liệu chấm công*: nhập giờ vào `08:00`, giờ ra `17:00` → trạng thái "Đi làm".
3. Nhập giờ vào `08:30` → trạng thái **tự nhảy "Đi muộn"** → lưu → HR nhận **email HTML + tin Telegram**; tra *Tính lương → Nhật ký thông báo*.
4. *Dashboard chấm công → nút đỏ "Chốt công & Tính lương"* → bảng lương cả tháng tự sinh.
5. In phiếu lương PDF / In danh sách bảng lương (có ô chữ ký).
6. Nút "Gửi email phiếu lương" → Gmail nhận phiếu lương 15 dòng + PDF đính kèm.
7. *Chatbot nội quy* hỏi "Đi muộn bị phạt bao nhiêu?"; *Chatbot tính lương* hỏi "Lương tháng này của tôi?" — đăng nhập bằng tài khoản nhân viên để thấy phân quyền chỉ xem được lương mình.
8. *Lịch → Cuộc họp*: click một ngày → panel phải hiện danh sách chấm công ngày đó theo màu trạng thái.

Tài liệu chi tiết: **[Báo cáo BTL đối chiếu tiêu chí Mức 1–2–3](docs/BaoCao_ChamCong_TinhLuong.md)** · [Thiết kế tách module](docs/module-split-plan.md) · [Ảnh demo](docs/images/) · [Video demo](docs/videos/)

## 5. Poster
<p align="center">
    <img src="docs/Poster.png" alt="Poster giới thiệu hệ thống" width="562"/>
</p>

## 6. Liên hệ

- 👨‍🎓 **Sinh viên thực hiện**: Đoàn Mai Lan, Nguyễn Hải Nam, Ngô Văn Minh, Lương Đức Thành
- 🎓 **Khoa**: Công nghệ thông tin – Đại học Đại Nam

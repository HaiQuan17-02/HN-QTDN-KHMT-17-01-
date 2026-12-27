# ☀️ DNU - Hệ thống quản trị nhân sự thông minh

> Đồ án sinh viên - Trường Đại học Đại Nam  
> Nhóm KHMT 17-01

## 1. Giới thiệu đề tài

Hệ thống quản trị nhân sự DNU được phát triển trên nền tảng Odoo 20, hướng đến số hóa quy trình quản lý nhân viên, chấm công, phân ca, đơn từ và tính lương trong doanh nghiệp.

Hệ thống tích hợp trợ lý AI nhằm hỗ trợ tra cứu thông tin và nâng cao hiệu quả quản lý nhân sự.

## 2. Mục tiêu đề tài

- Tự động hóa nghiệp vụ quản lý nhân sự.
- Theo dõi ngày công và lịch làm việc.
- Hỗ trợ tính toán và kiểm tra bảng lương.
- Phân quyền theo chức vụ và phòng ban.
- Hỗ trợ quản lý, tra cứu thông tin bằng AI.
- Hướng tới sử dụng trên máy tính và điện thoại.

## 3. Công nghệ sử dụng

| Công nghệ | Vai trò |
|---|---|
| Odoo 20 | Nền tảng quản trị doanh nghiệp |
| Python | Xử lý nghiệp vụ phía máy chủ |
| PostgreSQL 16 | Quản lý cơ sở dữ liệu |
| JavaScript, OWL | Xử lý giao diện tương tác |
| XML, HTML, SCSS | Thiết kế giao diện |
| Gemini AI | Trợ lý quản trị nhân sự |
| GitHub | Quản lý phiên bản mã nguồn |

## 4. Chức năng chính

### Quản lý nhân sự

- Quản lý hồ sơ nhân viên.
- Quản lý phòng ban, chức vụ và tài khoản.
- Phân quyền theo cơ cấu tổ chức.

### Chấm công và phân ca

- Chấm công vào ca và ra ca.
- Hỗ trợ chấm công bằng khuôn mặt.
- Ghi nhận thông tin vị trí và minh chứng.
- Quản lý lịch phân ca.
- Thống kê ngày công và giờ làm việc.

### Quản lý đơn từ

- Tạo đơn nghỉ phép và bổ sung công.
- Duyệt hoặc từ chối đơn.
- Theo dõi trạng thái và lịch sử xử lý.

Quy trình đơn trưởng phòng:

Trưởng phòng → Phó trưởng phòng Nhân sự → Giám đốc.

### Quản lý bảng lương

- Rà soát dữ liệu chấm công.
- Tính toán bảng lương theo kỳ.
- Trình Giám đốc duyệt và ký xác nhận nội bộ.
- Gửi phiếu lương đến nhân viên.
- Tiếp nhận phản hồi và thắc mắc.
- Hỗ trợ tự xác nhận sau 24 giờ khi tác vụ định kỳ được cấu hình.
- Ghi nhận lịch sử phê duyệt.

### Trợ lý DNU AI

- Tra cứu thông tin nghiệp vụ nhân sự.
- Hỗ trợ giải đáp câu hỏi.
- Tổng hợp thông tin trong phạm vi quyền truy cập.

## 5. Phân quyền hệ thống

| Vai trò | Quyền hạn chính |
|---|---|
| Nhân viên | Chấm công, xem lương, gửi đơn |
| Trưởng phòng | Quản lý nhân viên thuộc phòng mình |
| Phó trưởng phòng Nhân sự | Duyệt cấp Nhân sự đối với đơn trưởng phòng |
| Kế toán viên | Đối soát dữ liệu, nghiệp vụ bảng lương theo quyền |
| Kế toán trưởng | Kiểm tra và xử lý nghiệp vụ kế toán |
| Giám đốc | Giám sát và phê duyệt cấp cuối |
| Quản trị viên | Quản lý cấu hình và tài khoản |

## 6. Cấu trúc module

| Module | Chức năng |
|---|---|
| nhan_su | Quản lý hồ sơ nhân sự |
| cham_cong_tinh_luong | Chấm công và tính lương |
| cc_studio | Nghiệp vụ và tích hợp hệ thống |
| cham_cong_ai_chatbot | Chatbot AI |
| dnu_native_hr | Giao diện quản trị DNU |
| dnu_attendance_review | Rà soát chấm công |
| dnu_org_workflow | Phân quyền và duyệt đơn |
| fbi_payroll_approval | Quy trình duyệt bảng lương |
| hr_ai_payroll_calendar | Lịch và nghiệp vụ lương |
| nhip_people | Danh bạ nhân sự |

## 7. Yêu cầu cài đặt

- Odoo 20 core tương thích với phiên bản dự án.
- Python và các thư viện theo cấu hình môi trường.
- PostgreSQL 16.
- Cơ sở dữ liệu và cấu hình kết nối hợp lệ.
- Các tệp dữ liệu riêng cần thiết cho môi trường triển khai.
- Gemini API key nếu sử dụng chatbot AI.

Repository không chứa Odoo core, cơ sở dữ liệu,
mật khẩu, khóa API hoặc dữ liệu nhân viên riêng tư.
Các thành phần này cần được chuẩn bị riêng.

## 8. Khởi động trên môi trường Windows của nhóm

Sau khi thiết lập đầy đủ môi trường tại D:\QTDN:

```powershell
cd D:\QTDN\Odoo20
.\Chay-Odoo20.cmd
```

Truy cập:

http://localhost:8070

## 9. Hướng phát triển

- Triển khai trên VPS hoạt động 24/7.
- Hoàn thiện giao diện dành cho điện thoại.
- Cấu hình HTTPS và sao lưu tự động.
- Nâng cao khả năng phân tích dữ liệu bằng AI.
- Kiểm thử bảo mật, phân quyền và hiệu năng.

## 10. Kết luận

Đề tài vận dụng kiến thức lập trình, cơ sở dữ liệu và quản trị doanh nghiệp để xây dựng hệ thống hỗ trợ quản lý nhân sự tập trung.

Hệ thống phục vụ mục đích học tập, nghiên cứu và trình diễn đồ án; cần kiểm thử đầy đủ trước khi áp dụng cho nghiệp vụ nhân sự và thanh toán lương thực tế.

---

**Trường Đại học Đại Nam - Nhóm KHMT 17-01**

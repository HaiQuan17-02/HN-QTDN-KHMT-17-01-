# QTDN • Nhịp trên Odoo 20 Community

## Mở lần đầu trên máy Windows của bạn

1. Giữ nguyên D:\QTDN\addons, venv và odoo.conf của bản 15. Nếu đang chạy bản 15, bạn có thể dừng bằng Ctrl+C trong cửa sổ chạy bản đó. Giữ dịch vụ PostgreSQL 16 hoạt động.
2. Giải nén vào D:\QTDN để có D:\QTDN\Odoo20\Chay-Odoo20.cmd. Nếu đã giải nén ra thư mục Downloads, chỉ cần chạy file này từ thư mục Odoo20, chương trình sẽ chép cả thư mục vào D:\QTDN nếu chưa tồn tại. Tránh đường dẫn quá dài. Không dán đè lên bản Odoo20 đã chỉnh sửa.
3. Nháy đúp Chay-Odoo20.cmd. Lần đầu có tải uv, Python 3.12 nếu chưa có và thư viện qua Internet. Tệp tạm, bộ nhớ đệm, môi trường Python và dữ liệu máy chủ nằm trong D:\QTDN20_runtime. Giữ nguyên D:\QTDN\venv vì Python trong đó khởi động trình cài.
4. Khi trang tự mở, đăng nhập bằng admin / admin trên database mới, đổi ngay mật khẩu trong hồ sơ tài khoản. Mở http://127.0.0.1:8070/cham-cong nếu trình duyệt chưa tự mở. Để tránh dùng chung cookie, dùng localhost cho bản cũ và 127.0.0.1 cho bản mới. Giữ cửa sổ chạy mở, Ctrl+C để dừng.
5. Để làm tiếp trong VS Code, mở D:\QTDN\Odoo20 bằng File → Open Folder. Nhấn Ctrl+Shift+B để chạy lại sau khi đã dừng lần chạy trước. Hoặc tại Terminal của D:\QTDN chạy .\Odoo20\Chay-Odoo20.cmd

## Dữ liệu và phạm vi nâng cấp

Bản 15 dùng qtdn ở 8069. Bản 20 dùng database mới qtdn20 ở 8070 trên cùng PostgreSQL. Trình khởi động chỉ đọc thông tin kết nối từ odoo.conf và truyền cho tiến trình Odoo, không chép mật khẩu vào bộ mã nguồn. Tài khoản PostgreSQL odoo cần có quyền CREATEDB. Không trỏ Odoo 20 vào database qtdn. Gói này nâng mã nguồn, không tự chuyển các tài khoản, thiết lập, đơn từ hoặc lịch sử cũ. Không có nhân viên mẫu được tạo tự động. Nếu có dữ liệu quan trọng, sao lưu bản 15 cùng filestore trước khi làm việc. Giữ thông tin đăng nhập và các bản sao lưu ngoài Git.

Mã giao diện HTML/CSS/JS nằm tại addons/cc_studio/app.html. Xử lý nghiệp vụ và phân quyền trang mới nằm tại addons/cc_studio/portal.py. Bốn mô-đun nghiệp vụ là nhan_su, cham_cong_tinh_luong, cham_cong_ai_chatbot và hr_ai_payroll_calendar. Hãy sửa trong Odoo20/addons. Thư mục core chứa mã Odoo 20. Đừng sao chép thư mục addons của bản 15 vào đây.

Bắt đầu bằng Thêm nhân viên. Liên kết tài khoản nhân viên và cấp nhóm Chấm công/Lương – Self-service nếu muốn từng người tự chấm. Đặt múi giờ Asia/Ho_Chi_Minh. Quản trị viên được cấp quyền quản trị nhân sự và chấm công. Lịch tuần cho phép một ca mỗi người mỗi ngày. Đơn nghỉ phép và bổ sung công cần quản lý khác duyệt. Phần tổng hợp tháng chỉ tính ca đã xác nhận. Cần kiểm tra chính sách nghỉ, lương, ca và quyền của mô-đun gốc trước khi dùng dữ liệu thật.

Đây là cấu hình học tập trên máy cục bộ. max_cron_threads = 0 tạm tắt tác vụ định kỳ để không gửi nhầm thông báo hoặc tự chốt công khi thử nghiệm. Sau khi kiểm tra cấu hình và tác vụ, đổi thành 1 trong odoo20.conf rồi khởi động lại nếu cần. Email, Telegram, dịch vụ AI cần thiết lập riêng. Xuất PDF có thể cần công cụ ngoài. Chưa thử đầy đủ các tính năng đó. Không chia sẻ ứng dụng ra Internet.

## Kiểm tra khi gặp lỗi

- Cổng 8070 bận → thử mở địa chỉ ở trên, tránh chạy hai cửa sổ cùng lúc.
- Không kết nối được → kiểm tra Get-Service *postgres* và thông tin db_host, db_user, db_password, db_port của cấu hình cũ. Không gửi mật khẩu lên chat.
- Lỗi khi tải thư viện → giữ nguyên thư mục, kiểm tra mạng rồi mở lại file chạy. Nếu database tồn tại nhưng chưa đủ năm mô-đun, chương trình có thể dừng để tránh cập nhật nhầm. Không xóa database cũ.
- Quay lại bản 15 → mở PowerShell tại D:\QTDN rồi chạy .\venv\Scripts\python.exe -X utf8 odoo-bin -c odoo.conf -d qtdn

## Nguồn

Mã nghiệp vụ được chuyển từ https://github.com/HaiQuan17-02/HN-QTDN-KHMT-17-01- . Odoo Community 20.0 từ https://github.com/odoo/odoo/tree/5bfc0abd80aaeb2bc1b2c6639da3fbc22db927b9 . Gói giữ lõi, addons chuẩn, tệp mẫu dịch, tiếng Việt và giao diện gốc tiếng Anh. Xem core/LICENSE, core/COPYRIGHT và giấy phép riêng của từng mô-đun. windows.lock được giải phụ thuộc cho Windows x64 Python 3.12 dựa trên requirements-win.txt. Bản Windows sử dụng psycopg2-binary và pywin32.

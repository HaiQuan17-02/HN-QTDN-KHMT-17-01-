# DNU Native HR — chuyển giao diện trực tiếp vào Odoo

Module bổ sung dành cho mã nguồn addons.zip đã gửi ngày 25/12/2026. Module không thay
thế/chỉnh file Python của 9 addon hiện có. Không chứa database, API key, dữ liệu sinh
trắc học hoặc mật khẩu. Không tạo bản ghi công, phiếu lương, tài khoản hoặc giao dịch
thanh toán khi cài đặt.

## Kiến trúc

- ir.actions.client và OWL/QWeb XML, JS/SCSS được tải trong web.assets_backend.
- Giao diện nhân sự dùng ir.actions.act_window, list/form và dashboard Odoo đã có;
  những chức năng đặc thù dùng component OWL ở vùng nội dung của webclient Odoo.
- Các thao tác tiếp tục gọi API nội bộ Odoo đã có, bằng phiên đăng nhập hiện tại với
  CSRF. Không iframe, không mở /cham-cong, /nhan-su hay trang HTML riêng từ menu mới.
  URL API dữ liệu có thể còn những tiền tố đó; đây không phải trang HTML.
- Không cấp thêm group/ACL, không thay yêu cầu xác nhận lương, giờ công, phân quyền
  hay kiểm tra khuôn mặt. Hook chỉ chuyển trang khởi động của các tài khoản đang dùng
  URL cũ và lưu ánh xạ trong tham số hệ thống để hỗ trợ khôi phục.
- Cập nhật menu cũ để mở action Odoo; bỏ asset sidebar cũ của nhip_people trong bundle
  khi addon này được cài. Các controller/HTML cũ vẫn còn để dự phòng.
- Phiếu/kỳ mô phỏng vẫn ghi rõ là dữ liệu mô phỏng; module không chuyển khoản thật.

## Cài đặt

1. Sao lưu database qtdn20 và mã nguồn hiện tại trước khi cài.
2. Giải nén ZIP vào D:/QTDN/Odoo20/addons, kiểm tra chính xác:
   D:/QTDN/Odoo20/addons/dnu_native_hr/__manifest__.py.
   Không thay/xóa các thư mục addon cũ.
3. Dừng Odoo bằng Ctrl+C trong terminal đang chạy Odoo. Khởi động bằng launcher thường
   dùng (ví dụ Chay-Odoo20.cmd). Gemini/API key không bị module này chỉnh sửa.
4. Đăng nhập quản trị tại http://127.0.0.1:8070/odoo. Nếu trang mặc định vẫn là cổng
   chấm công, bấm Ứng dụng/Odoo hoặc mở menu Ứng dụng từ giao diện Odoo.
5. Bật chế độ nhà phát triển trong Cài đặt. Vào Ứng dụng > Cập nhật danh sách ứng dụng.
   Tìm tên DNU - Quản trị nhân sự trong Odoo hoặc tên kỹ thuật dnu_native_hr.
   Bấm Kích hoạt. Chờ quá trình cài hoàn tất, không tắt máy chủ khi đang cài.
6. Nhấn Ctrl+F5, đăng xuất/đăng nhập. Vào ứng dụng DNU · Quản trị nhân sự.
   Không chạy nâng cấp hàng loạt các module cũ chỉ để cài module mới.

## Kiểm thử nghiệm thu tại chỗ

- Quản trị: Mở tổng quan, hồ sơ nhân viên, biểu mẫu gốc, tài khoản; không có nút ký
  lương thay Giám đốc.
- Nhân viên: Chỉ thấy công/đơn/phiếu lương của mình theo API hiện có, gửi đơn, xác
  minh camera, hỏi DNU AI. Dùng một tài khoản thử để kiểm tra, không sửa công thật.
- Trưởng phòng: nhìn lịch, phân ca ngày tương lai và duyệt/từ chối đúng nhân viên
  thuộc quyền; không tự duyệt.
- Kế toán viên: xem lịch sử phòng ban và trình hồ sơ công khi kỳ đủ điều kiện.
- Kế toán trưởng: xác nhận hồ sơ, trình Giám đốc; tính lương, trình phiếu hợp lệ.
- Giám đốc: giám sát theo phòng ban, xem lịch công, ký/trả hồ sơ đúng trạng thái.
- Kế toán gửi phiếu đã ký; nhân viên xác nhận/thắc mắc; kế toán nhận thông báo,
  trả lời hoặc mở lại theo quy trình và trình ký lại. Không ghi nhận thanh toán
  nếu không có chứng từ; bộ dữ liệu đồ án chỉ dùng mã mô phỏng theo backend.
- Đối chiếu số lượng nhân viên, bảng công và số tiền trước/sau cài; không bấm
  sinh lương hàng loạt nếu chỉ đang kiểm thử giao diện.

## Phạm vi và giới hạn

Đã kiểm tra cú pháp mã nguồn Python, JavaScript và XML, các tham chiếu XML đối với
add-on được gửi và mô phỏng các luồng UI với dữ liệu giả lập từ các endpoint. Chưa
chạy cài đặt trên Odoo 20/database thực tế của máy người dùng (ZIP không có lõi Odoo
và database). Cần nghiệm thu thực tế trước khi bảo vệ đồ án. Không khẳng định đã
kiểm chứng toàn bộ phân quyền hay camera trên thiết bị.

Chức năng GPS chấm công ngoài công ty không được bật thêm: bản nguồn hiện tại chặn
thao tác in/out trực tiếp để buộc xác minh khuôn mặt; module mới không đi vòng qua
kiểm tra này. Có thể xem minh chứng đã có khi API trả về. Mã giao diện tuyết rơi và
các hiệu ứng trang HTML cũ không được đưa vào phiên bản chuyển đổi đầu tiên. Phiếu
lương trong module dùng in/lưu PDF qua trình duyệt; bản mẫu báo cáo Odoo cũ vẫn có
trong module lương, chưa được thiết kế lại. Các wizard/báo cáo chuyên biệt thuộc
các ứng dụng Odoo gốc vẫn giữ nguyên, không phải đều được đưa vào dashboard mới.

Nếu không cài được, giữ nguyên mã nguồn; gửi ảnh lỗi đầu tiên trong terminal Odoo
hoặc thông báo cài ứng dụng. Không xóa database/module cũ. Nếu cần quay về cấu hình
trước đó, ưu tiên bản sao lưu; gỡ module DNU Native có hook khôi phục menu và ánh
xạ trang khởi động cũ, nhưng chưa được kiểm thử trên database thật.

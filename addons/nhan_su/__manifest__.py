# -*- coding: utf-8 -*-
{
    'name': 'Quản lý Nhân sự',
    'summary': 'Quản lý hồ sơ nhân viên, phòng ban, chức vụ, quá trình công tác và chứng chỉ bằng cấp',
    'description': """
Module Quản lý Nhân sự (Mức 1) — dữ liệu nhân sự gốc cho toàn hệ thống:
    - Hồ sơ nhân viên: thông tin cơ bản, công việc, định danh (CCCD), liên hệ.
    - Phòng ban / Đơn vị và Chức vụ.
    - Quá trình công tác (xác định phòng ban/chức vụ hiện tại của nhân viên).
    - Chứng chỉ, bằng cấp.
    - Dashboard thống kê nhân sự.
    - Wizard tạo tài khoản đăng nhập cho nhân viên.
    - Phân quyền 3 cấp: Nhân viên / Nhân sự / Quản trị.

Các module Chấm công, Tính lương và Chatbot AI đều phụ thuộc module này.
    """,
    'author': 'Nhóm Business Internship - Đoàn Mai Lan',
    'website': '',
    'category': 'Human Resources',
    'version': '20.0.1.0.0',
    'license': 'LGPL-3',

    # Chỉ phụ thuộc lõi Odoo — module nền của toàn hệ thống
    'depends': ['base', 'web'],

    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'wizards/tao_tai_khoan_nhan_vien_wizard_view.xml',
        'views/chuc_vu.xml',
        'views/don_vi.xml',
        'views/nhan_vien.xml',
        'views/lich_su_cong_tac.xml',
        'views/chung_chi_bang_cap.xml',
        'views/danh_sach_chung_chi_bang_cap.xml',
        'views/dashboard_nhan_su.xml',
        'views/menu.xml',
    ],

    # Dữ liệu demo: 2 phòng ban, 3 chức vụ, 5 nhân viên + quá trình công tác.
    # Chỉ nạp khi tạo database mới có tick "Load demonstration data".
    'demo': [
        'demo/demo.xml',
    ],

    'installable': True,
    'application': True,
}

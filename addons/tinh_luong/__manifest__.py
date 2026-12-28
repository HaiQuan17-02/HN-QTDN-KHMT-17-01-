# -*- coding: utf-8 -*-
{
    'name': 'Tính lương & Hồ sơ đánh giá',
    'summary': 'Căn cứ tính lương, bảng lương kỳ từ bảng công đã duyệt, đối soát/rà soát 2 chiều, phiếu lương và hồ sơ đánh giá trả về Nhân sự',
    'description': 'Module Tính lương kết nối trực tiếp với Nhân sự (hr.employee) và Chấm công (cham_cong).',
    'author': 'Business Internship',
    'category': 'Human Resources/Payroll',
    'license': 'LGPL-3',
    'version': '20.0.1.0.0',
    'depends': ['base', 'web', 'hr', 'cham_cong'],
    'data': [
        'security/ir.access.csv',
        'views/hr_employee_views.xml',
        'views/ky_luong_views.xml',
        'views/ho_so_danh_gia_views.xml',
        'views/menu.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'tinh_luong/static/src/scss/tinh_luong.scss',
            'tinh_luong/static/src/xml/payroll_dashboard.xml',
            'tinh_luong/static/src/js/payroll_dashboard.js',
        ],
    },
    'application': True,
    'installable': True,
}

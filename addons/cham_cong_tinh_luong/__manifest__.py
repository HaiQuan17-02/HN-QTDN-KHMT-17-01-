# -*- coding: utf-8 -*-
{
    'name': 'Chấm công và Tính lương',
    'summary': 'Quản lý chấm công, cấu hình lương và bảng lương nhân viên',
    'description': """
Module chấm công và tính lương tích hợp với module Quản lý nhân sự.
    """,
    'author': 'Business Internship',
    'website': '',
    'category': 'Human Resources',
    'version': '20.0.1.0.0',

    'depends': [
        'base',
        'web',
        'nhan_su',
        'mail',
    ],

    'assets': {
        'web.assets_backend': [
            'cham_cong_tinh_luong/static/src/scss/theme_global.scss',
            'cham_cong_tinh_luong/static/src/scss/cham_cong_tinh_luong.scss',
            'cham_cong_tinh_luong/static/src/js/dashboard_chart_widget.js',
        ],
    },

    'data': [
        # 1. Security group phải load trước access rights
        'security/security.xml',

        # 2. Access rights dùng group ở security.xml
        'security/ir.model.access.csv',

        # 3. Record rule load sau access rights
        'security/rules.xml',

        # LƯU Ý: mail_template_data.xml tham chiếu report action nên phải nạp
        # SAU report/bang_luong_report.xml (xem mục 6-7 bên dưới).
        'data/ir_cron_data.xml',
        'data/notification_rule_data.xml',

        # 4. View chính
        'views/cham_cong_view.xml',
        'views/cau_hinh_luong_view.xml',
        'views/canh_bao_cham_cong_view.xml',
        'views/nhan_vien_extend_view.xml',

        # 5. Wizard
        'wizards/phan_tich_cham_cong_wizard_view.xml',
        'wizards/xuat_bang_luong_wizard_view.xml',
        'wizards/sinh_bang_luong_wizard_view.xml',
        'wizards/import_cham_cong_wizard_view.xml',
        'wizards/phieu_luong_preview_wizard_view.xml',

        # 6. Report
        'report/bang_luong_report.xml',

        # 6b. Mail template dùng report action ở trên nên nạp sau report
        'data/mail_template_data.xml',

        # 7. View dùng report/action nên nạp sau khi report đã có XML ID
        'views/bang_luong_view.xml',
        'views/khen_thuong_ky_luat_view.xml',
        'views/dashboard_views.xml',
        'views/res_config_settings_view.xml',
        'views/thong_bao_log_view.xml',
        'views/notification_rule_views.xml',

        # 8. Menu nên để cuối cùng
        'views/menu.xml',
    ],

    # Dữ liệu demo: cấu hình lương, chấm công các ngày gần nhất
    # (đúng giờ / đi muộn / thiếu công), 2 bảng lương mẫu, 1 cảnh báo.
    # Chỉ nạp khi tạo database mới có tick "Load demonstration data".
    'demo': [
        'demo/demo.xml',
    ],

    'installable': True,
    'application': True,
    'license': 'LGPL-3',
}

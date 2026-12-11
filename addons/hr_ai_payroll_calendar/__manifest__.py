# -*- coding: utf-8 -*-
{
    'name': 'HR AI - Chatbot, Bảng lương tháng & Lịch họp',
    'summary': 'Chatbot nội quy (Groq AI), Chatbot tính lương, Bảng lương tháng + báo cáo PDF, Lịch cuộc họp',
    'description': """
Module mở rộng cho hệ thống Quản lý nhân sự - Chấm công - Tính lương:
  1. Chatbot nội quy công ty (Groq API + fallback từ dữ liệu nội quy).
  2. Chatbot tính lương AI Assistant (trả lời từ dữ liệu thật, phân quyền chặt).
  3. Tự động tính lương theo tháng + In danh sách bảng lương PDF.
  4. Lịch cuộc họp dạng Calendar (ngày/tuần/tháng/năm, màu theo loại lịch).
  5. Gửi email thông báo lịch họp và bảng lương qua SMTP có sẵn của Odoo.
  6. Dữ liệu mẫu để demo.
    """,
    'author': 'Business Internship',
    'category': 'Human Resources',
    'version': '20.0.1.0.0',
    'license': 'LGPL-3',

    # Phụ thuộc module nhân sự và chấm công - tính lương hiện có
    'depends': [
        'base',
        'web',
        'mail',
        'nhan_su',
        'cham_cong_tinh_luong',
    ],

    # Assets cho panel "Thông báo chấm công" trên màn hình Lịch
    'assets': {
        'web.assets_backend': [
            'hr_ai_payroll_calendar/static/src/scss/attendance_summary_panel.scss',
            'hr_ai_payroll_calendar/static/src/js/attendance_summary_calendar.js',
            'hr_ai_payroll_calendar/static/src/xml/attendance_summary_panel.xml',
        ],
    },

    'data': [
        # 1. Security: record rules + quyền truy cập model
        'security/security.xml',
        'security/ir.model.access.csv',

        # 2. Dữ liệu hệ thống: sequence mã bảng lương
        'data/ir_sequence_data.xml',
        'data/mail_template_data.xml',

        # 3. Views
        'views/hr_company_rule_view.xml',
        'views/hr_chatbot_history_view.xml',
        'views/hr_payroll_month_view.xml',
        'views/hr_meeting_calendar_view.xml',
        'views/chatbot_wizard_views.xml',
        'views/res_config_settings_view.xml',
        'views/bang_luong_view.xml',

        # 4. Report PDF
        'report/payroll_report.xml',

        # 5. Menu (load sau khi đã có action)
        'views/menu.xml',

        # 6. Dữ liệu demo (noupdate)
        'data/demo_data.xml',
    ],

    'installable': True,
    'application': False,
}

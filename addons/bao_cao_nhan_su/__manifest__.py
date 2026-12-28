{
    'name': 'Phân tích & Báo cáo Nhân sự',
    'version': '20.0.1.0.0',
    'category': 'Human Resources',
    'summary': 'Dashboard Read-only tổng hợp dữ liệu từ Nhân sự, Chấm công khuôn mặt & Tính lương, cảnh báo sớm Watchlist, xuất CSV & Trợ lý AI Gemini',
    'author': 'Business Internship Team',
    'license': 'LGPL-3',
    'depends': ['base', 'web', 'hr', 'cham_cong', 'tinh_luong'],
    'data': [
        'views/menu.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'bao_cao_nhan_su/static/src/scss/bao_cao.scss',
            'bao_cao_nhan_su/static/src/scss/ai_assistant.scss',
            'bao_cao_nhan_su/static/src/xml/analytics_dashboard.xml',
            'bao_cao_nhan_su/static/src/xml/ai_assistant.xml',
            'bao_cao_nhan_su/static/src/js/analytics_dashboard.js',
            'bao_cao_nhan_su/static/src/js/ai_assistant.js',
        ],
    },
    'installable': True,
    'application': True,
}

{
    'name': 'DNU - Quản trị nhân sự trong Odoo',
    'summary': 'Không gian chấm công, nhân sự, đối soát, lương và Gemini ngay trong Odoo',
    'version': '20.0.1.1.0',
    'category': 'Human Resources',
    'license': 'LGPL-3',
    'depends': ['web', 'nhan_su', 'cham_cong_tinh_luong', 'cc_studio', 'nhip_people',
                'fbi_payroll_approval', 'dnu_attendance_review', 'dnu_org_workflow'],
    'data': ['views/actions.xml'],
    'assets': {
        'web.assets_backend': [
            ('remove', 'nhip_people/static/src/native.js'),
            ('remove', 'nhip_people/static/src/native.css'),
            'dnu_native_hr/static/src/js/workspace.js',
            'dnu_native_hr/static/src/xml/workspace.xml',
            'dnu_native_hr/static/src/scss/workspace.scss',
        ],
    },
    'post_init_hook': 'post_init_hook',
    'uninstall_hook': 'uninstall_hook',
    'application': True,
    'installable': True,
}

# -*- coding: utf-8 -*-
{
    'name': 'Quản lý văn bản',
    'summary': 'Quản lý văn bản đến, văn bản đi và liên kết với nhân sự',
    'description': '''
Module Quản lý văn bản liên kết với module Quản lý nhân sự.
Cho phép chọn đơn vị xử lý, nhân viên xử lý, đơn vị soạn thảo và người ký từ dữ liệu nhân sự.
    ''',
    'author': 'Business Internship',
    'category': 'Document Management',
    'version': '20.0.1.0.0',
    'depends': ['base', 'nhan_su'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'security/rules.xml',
    ],
    'installable': True,
    'application': False,
    'license': 'LGPL-3',
}

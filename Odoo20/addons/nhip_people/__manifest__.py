{
    'name':'Nhịp • Hồ sơ nhân viên',
    'version':'20.0.1.0.0','author':'Nhịp','license':'LGPL-3',
    'depends':['cc_studio','hr_ai_payroll_calendar'],
    'data':['menu.xml'],'post_init_hook':'seed',
    'assets':{'web.assets_backend':['nhip_people/static/src/native.js','nhip_people/static/src/native.css']},
    'installable':True
}

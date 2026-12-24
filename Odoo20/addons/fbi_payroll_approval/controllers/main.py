from odoo import http
from odoo.http import request
from odoo.exceptions import AccessError
from ..models.approval import actor
from .personal import own_employee

class FBIApproval(http.Controller):
    @http.route('/fbi/quy-trinh-luong/access',type='http',auth='user',methods=['GET'])
    def access_role(self,**kw):
        role=actor(request.env.user)
        return request.make_json_response({'allowed':role in ('accountant','director','admin'),'role':role,'personal':bool(own_employee(request.env))},headers=[('Cache-Control','no-store')])

    @http.route('/fbi/quy-trinh-luong',type='http',auth='user',methods=['GET'])
    def approval_page(self,**kw):
        role=actor(request.env.user)
        if role not in ('accountant','director','admin'):
            raise AccessError('Không có quyền truy cập quy trình lương.')
        # Use the employee portal, not the technical Odoo act_window.
        if role=='admin':
            return request.redirect('/cham-cong?fbi_payroll=1')
        return request.redirect('/fbi/quy-trinh-luong/board')

    @http.route('/fbi/quy-trinh-luong/lap',type='http',auth='user',methods=['GET'])
    def prepare_page(self,**kw):
        if actor(request.env.user)!='accountant':
            raise AccessError('Chỉ Kế toán được lập lương.')
        return self.approval_page(**kw)


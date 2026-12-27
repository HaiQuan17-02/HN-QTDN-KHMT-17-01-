"""Keep legacy page bookmarks working, but render every UI inside Odoo.
Only GET pages are overridden; the data and mutation routes stay untouched.
"""
from odoo import http
from odoo.http import request
from odoo.exceptions import AccessError
from odoo.addons.nhip_people.portal import People, allowed
from odoo.addons.cc_studio.accounts_fbi import FbiAccounts, require_admin
from odoo.addons.cc_studio.face_ai import (
    NhipFaceController, FbiFaceHistoryController, _check_access,
)
from odoo.addons.cc_studio.payroll_fbi import FbiPayrollController
from odoo.addons.cc_studio.fbi_accounting import FBIAccounting, require as require_accounting
from odoo.addons.fbi_payroll_approval.controllers.main import FBIApproval
from odoo.addons.fbi_payroll_approval.controllers.workbench import (
    FBIEmployeePayroll, DNUExecutiveInsights, require as require_payroll,
    dnu_director_access,
)
from odoo.addons.fbi_payroll_approval.controllers.personal import FBIEmployeeReceipt, own_domain
from odoo.addons.fbi_payroll_approval.models.approval import actor
from odoo.addons.dnu_attendance_review.controllers.main import DNUReview, require_role
from .main import internal


def native(page, xmlid=None):
    internal()
    action = request.env.ref(xmlid or 'dnu_native_hr.action_' + page)
    return request.redirect('/odoo/action-%s' % action.id, code=303)


def payroll_page():
    internal()
    if actor(request.env.user) in ('accountant', 'director', 'admin'):
        return native('payroll')
    own_domain(request.env)
    return native('personal')


class NativePeople(People):
    @http.route()
    def home(self, **kw):
        internal()
        if kw.get('fbi_my_payroll') == '1':
            own_domain(request.env)
            return native('personal')
        if kw.get('fbi_payroll') == '1':
            return payroll_page()
        if kw.get('dnu_dir_staff') == '1' or kw.get('dnu_dir_queue') == '1':
            dnu_director_access(request.env)
            return native('director')
        return native('overview')

    @http.route()
    def directory(self, **kw):
        if not allowed():
            raise AccessError('Cần quyền quản lý nhân sự.')
        return native('hr', 'nhan_su.action_nhan_vien')


class NativeAccounts(FbiAccounts):
    @http.route()
    def page(self, **kw):
        require_admin()
        return native('accounts')


class NativeFace(NhipFaceController):
    @http.route()
    def face_page(self, **kw):
        _check_access()
        return native('camera')


class NativeFaceHistory(FbiFaceHistoryController):
    @http.route()
    def history(self, **kw):
        self._require_admin()
        return native('history')


class NativeOldPayroll(FbiPayrollController):
    @http.route()
    def page(self, **kw):
        return payroll_page()


class NativeAccounting(FBIAccounting):
    @http.route()
    def page(self, **kw):
        require_accounting(request.env)
        require_payroll(request.env)
        return native('payroll')


class NativeApproval(FBIApproval):
    @http.route()
    def approval_page(self, **kw):
        require_payroll(request.env)
        return native('payroll')

    @http.route()
    def prepare_page(self, **kw):
        if actor(request.env.user) != 'accountant':
            raise AccessError('Chỉ Kế toán được lập lương.')
        return native('payroll')


class NativePayrollBoard(FBIEmployeePayroll):
    @http.route()
    def board(self, embedded='0', **kw):
        require_payroll(request.env)
        return native('payroll')


class NativePersonalBoard(FBIEmployeeReceipt):
    @http.route()
    def board(self, embedded='0', **kw):
        own_domain(request.env)
        return native('personal')


class NativeReview(DNUReview):
    @http.route()
    def board(self, **kw):
        require_role(request.env)
        return native('review')


class NativeInsights(DNUExecutiveInsights):
    @http.route()
    def board(self, **kw):
        dnu_director_access(request.env)
        return native('insights')

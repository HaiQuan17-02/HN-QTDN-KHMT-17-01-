/** @odoo-module **/
import { Component, onWillStart, proxy, useProps } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";

export class PayrollDashboard extends Component {
    static template = "tinh_luong.PayrollDashboard";
    props = useProps(standardActionServiceProps);

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.state = proxy({
            loading: true, isAdmin: false, periods: [], currentPeriod: null, selectedPeriodId: "",
            departmentId: "", status: "all", search: "", departments: [],
            summary: { total: 0, approved: 0, pending: 0, review: 0, total_net: 0, filtered_net: 0, total_ot_pay: 0, total_ot_phu_cap: 0, total_khau_tru: 0, total_penalty: 0 },
            lines: [], payslip: null, reviewModal: null,
        });
        this._searchTimer = null;
        onWillStart(() => this.loadData());
    }

    async loadData() {
        this.state.loading = true;
        try {
            const data = await this.orm.call("tinh_luong.ky_luong", "get_dashboard_data", [], {
                ky_luong_id: this.state.selectedPeriodId ? parseInt(this.state.selectedPeriodId, 10) : null,
                department_id: this.state.departmentId ? parseInt(this.state.departmentId, 10) : null,
                status: this.state.status, search: this.state.search || null,
            });
            this.state.isAdmin = Boolean(data.is_admin);
            this.state.periods = data.periods || [];
            this.state.currentPeriod = data.current_period || null;
            this.state.selectedPeriodId = this.state.currentPeriod ? String(this.state.currentPeriod.id) : "";
            this.state.departments = data.departments || [];
            this.state.summary = data.summary || {};
            this.state.lines = data.lines || [];
        } finally { this.state.loading = false; }
    }

    fmtMoney(val) { return Math.round(Number(val || 0)).toLocaleString("vi-VN") + " ₫"; }
    fmtHours(val) { const n = Number(val || 0); return (Number.isInteger(n) ? n : n.toFixed(1)) + "h"; }
    statusLabel(st) { return { da_duyet: "✓ Đã duyệt", cho_duyet: "• Chờ duyệt", can_ra_soat: "! Cần rà soát", da_khoa: "Đã khóa" }[st] || st; }
    get currentPeriodShort() {
        const p = this.state.currentPeriod;
        if (!p || !p.thang || !p.nam) return "";
        return String(p.thang).padStart(2, "0") + "/" + p.nam;
    }
    get readyStatLabel() {
        if (this.state.isAdmin) {
            return `${this.state.summary.approved || 0} / ${this.state.summary.total || 0} NV`;
        }
        return this.state.lines.length ? this.statusLabel(this.state.lines[0].trang_thai_cong) : "Chưa có";
    }
    printPayslip() { window.print(); }
    onPeriodChange(ev) { this.state.selectedPeriodId = ev.target.value; this.loadData(); }
    onDeptChange(ev) { this.state.departmentId = ev.target.value; this.loadData(); }
    onStatusChange(ev) { this.state.status = ev.target.value; this.loadData(); }
    onSearchInput(ev) { this.state.search = ev.target.value; clearTimeout(this._searchTimer); this._searchTimer = setTimeout(() => this.loadData(), 250); }

    async recalculate() {
        await this.orm.call("tinh_luong.ky_luong", "action_recalculate", [[this.state.currentPeriod.id]]);
        this.notification.add("Đã chạy lại bảng lương từ số liệu công mới nhất.", { type: "success" }); await this.loadData();
    }
    async closePeriod() {
        try {
            await this.orm.call("tinh_luong.ky_luong", "action_close_period", [[this.state.currentPeriod.id]]);
            this.notification.add("Đã chốt kỳ lương, khóa bảng công và sinh Hồ sơ đánh giá!", { type: "success" }); await this.loadData();
        } catch (err) { this.notification.add(err?.data?.message || err?.message || "Chưa thể chốt kỳ lương.", { type: "danger" }); }
    }
    openReview(row) { this.state.reviewModal = { id: row.id, ma_nv: row.ma_nv, ten_nv: row.ten_nv, reason: "" }; }
    async submitReview() {
        const m = this.state.reviewModal;
        try {
            if (this.state.isAdmin) {
                await this.orm.call("tinh_luong.bang_luong", "action_request_review", [[m.id]], { reason: m.reason || "Đề nghị rà soát từ bộ phận Tính lương" });
                this.notification.add(`Đã gửi yêu cầu rà soát công của ${m.ten_nv} về Chấm công.`, { type: "warning" });
            } else {
                await this.orm.call("tinh_luong.bang_luong", "action_submit_complaint", [[m.id]], { reason: m.reason || "" });
                this.notification.add("Đã gửi khiếu nại tới Quản trị viên.", { type: "success" });
            }
            this.state.reviewModal = null; await this.loadData();
        } catch (err) { this.notification.add(err?.data?.message || "Không thể gửi yêu cầu.", { type: "danger" }); }
    }
}

registry.category("actions").add("tinh_luong.payroll_dashboard", PayrollDashboard);

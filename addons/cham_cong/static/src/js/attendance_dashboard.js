/** @odoo-module **/
import { Component, onWillStart, proxy, useProps } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";

export class AttendanceDashboard extends Component {
    static template = "cham_cong.AttendanceDashboard";
    props = useProps(standardActionServiceProps);

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        const initialTab = this.props.action?.context?.default_tab || "monthly";
        this.state = proxy({
            activeTab: initialTab,
            loading: true, isAdmin: false, pendingRequests: 0,
            periods: [], currentPeriod: {}, selectedPeriodId: "",
            departmentId: "", status: "all", search: "", departments: [], shifts: [],
            kpis: { total: 0, approved: 0, review: 0, pending: 0, total_ot: 0, my_days: 0, my_late: 0 },
            lines: [],
            // Tab 2: Daily Logs
            dailyLoading: false, dailyFilter: "all", dailyDate: "", dailyDeptId: "", dailyMethod: "all", dailySearch: "",
            dailyCounts: { all: 0, full: 0, short: 0, pending: 0 }, dailyDepts: [], dailyEmployees: [], dailyRows: [],
            drawer: null, addAttModal: null,
            // Tab 3: Requests
            reqLoading: false, reqFilter: "all", reqCounts: { all: 0, cho_duyet: 0, da_duyet: 0, tu_choi: 0 }, reqItems: [],
            // Modals
            editModal: null, reviewModal: null, sessionModal: null, newReqModal: null,
        });
        this._searchTimer = null;
        this._dailyTimer = null;
        onWillStart(async () => {
            await this.loadData();
            if (this.state.activeTab === "daily") await this.loadDaily();
            if (this.state.activeTab === "requests") await this.loadRequests();
        });
    }

    async switchTab(tab) {
        this.state.activeTab = tab;
        if (tab === "monthly") await this.loadData();
        if (tab === "daily") await this.loadDaily();
        if (tab === "requests") await this.loadRequests();
    }

    async loadData() {
        this.state.loading = true;
        try {
            const data = await this.orm.call("cham_cong.ky_cong", "get_dashboard_data", [], {
                ky_id: this.state.selectedPeriodId ? parseInt(this.state.selectedPeriodId, 10) : null,
                department_id: this.state.departmentId ? parseInt(this.state.departmentId, 10) : null,
                status: this.state.status, search: this.state.search || null,
            });
            this.state.isAdmin = Boolean(data.is_admin);
            this.state.pendingRequests = data.pending_requests || 0;
            this.state.periods = data.periods || [];
            this.state.currentPeriod = data.current_period || {};
            this.state.selectedPeriodId = String(this.state.currentPeriod.id || "");
            this.state.departments = data.departments || [];
            this.state.shifts = data.shifts || [];
            this.state.kpis = data.kpis || { total: 0, approved: 0, review: 0, pending: 0, total_ot: 0, my_days: 0, my_late: 0 };
            this.state.lines = data.lines || [];
        } finally { this.state.loading = false; }
    }

    async loadDaily() {
        this.state.dailyLoading = true;
        try {
            const data = await this.orm.call("cham_cong.ky_cong", "get_daily_logs_data", [], {
                filter_type: this.state.dailyFilter,
                date_str: this.state.dailyDate || null,
                department_id: this.state.dailyDeptId ? parseInt(this.state.dailyDeptId, 10) : null,
                method: this.state.dailyMethod || "all",
                search: this.state.dailySearch || null,
            });
            this.state.isAdmin = Boolean(data.is_admin);
            this.state.dailyCounts = data.counts || { all: 0, full: 0, short: 0, pending: 0 };
            this.state.dailyDepts = data.departments || [];
            this.state.dailyEmployees = data.employees || [];
            this.state.dailyRows = data.rows || [];
        } finally { this.state.dailyLoading = false; }
    }

    async loadRequests() {
        this.state.reqLoading = true;
        try {
            const data = await this.orm.call("cham_cong.don_giai_trinh", "get_requests_data", [], {
                status: this.state.reqFilter,
            });
            this.state.isAdmin = Boolean(data.is_admin);
            this.state.reqCounts = data.counts || { all: 0, cho_duyet: 0, da_duyet: 0, tu_choi: 0 };
            this.state.pendingRequests = this.state.reqCounts.cho_duyet || 0;
            this.state.reqItems = data.items || [];
        } finally { this.state.reqLoading = false; }
    }

    fmtHours(val) { const n = Number(val || 0); return (Number.isInteger(n) ? n : n.toFixed(1)) + "h"; }
    statusLabel(st) { return { cho_duyet: "Chưa chốt", da_duyet: "✓ Đã duyệt", can_ra_soat: "! Cần rà soát", da_khoa: "Đã chốt" }[st] || st; }

    onPeriodChange(ev) { this.state.selectedPeriodId = ev.target.value; this.loadData(); }
    onDeptChange(ev) { this.state.departmentId = ev.target.value; this.loadData(); }
    onStatusChange(ev) { this.state.status = ev.target.value; this.loadData(); }
    onSearchInput(ev) { this.state.search = ev.target.value; clearTimeout(this._searchTimer); this._searchTimer = setTimeout(() => this.loadData(), 250); }

    setDailyFilter(f) { this.state.dailyFilter = f; this.loadDaily(); }
    onDailyDateChange(ev) { this.state.dailyDate = ev.target.value; this.loadDaily(); }
    onDailyDeptChange(ev) { this.state.dailyDeptId = ev.target.value; this.loadDaily(); }
    onDailyMethodChange(ev) { this.state.dailyMethod = ev.target.value; this.loadDaily(); }
    onDailySearchInput(ev) { this.state.dailySearch = ev.target.value; clearTimeout(this._dailyTimer); this._dailyTimer = setTimeout(() => this.loadDaily(), 250); }
    resetDailyFilters() {
        this.state.dailyFilter = "all";
        this.state.dailyDate = "";
        this.state.dailyDeptId = "";
        this.state.dailyMethod = "all";
        this.state.dailySearch = "";
        this.loadDaily();
        this.notification.add("Đã đặt lại toàn bộ bộ lọc.", { type: "info" });
    }

    getInitials(name) {
        const parts = String(name || "").trim().split(/\s+/).filter(Boolean);
        if (parts.length >= 2) return (parts[parts.length - 2][0] + parts[parts.length - 1][0]).toUpperCase();
        return String(name || "NV").slice(0, 2).toUpperCase();
    }
    getAvatarClass(maNv) {
        const palette = ["av-indigo", "av-sky", "av-emerald", "av-amber", "av-purple", "av-rose"];
        const num = parseInt(String(maNv || "0").replace(/\D/g, ""), 10) || 0;
        return palette[num % palette.length];
    }
    hoursPct(hours) {
        return Math.min(100, Math.round((Number(hours || 0) / 8) * 100));
    }
    hoursBarClass(hours) {
        const h = Number(hours || 0);
        if (h >= 7.5) return "bar-green";
        if (h >= 4.0) return "bar-amber";
        return "bar-rose";
    }
    formatLateMain(minutes) {
        const m = Number(minutes || 0);
        if (m <= 0) return "Đúng giờ";
        if (m < 60) return `${m} phút`;
        const h = Math.floor(m / 60);
        const rem = m % 60;
        return `${h}g ${rem}p`;
    }
    formatLateSub(minutes) {
        const m = Number(minutes || 0);
        if (m <= 0) return "";
        return m < 60 ? "Muộn nhẹ" : `${m} phút`;
    }
    dailyStatusLabel(st) {
        return { full: "✓ Đủ công", short: "⏱ Thiếu giờ", pending: "! Cần xử lý" }[st] || st;
    }

    openDrawer(row) {
        this.state.drawer = {
            ...row,
            editCheckIn: row.gio_vao || "",
            editCheckOut: row.gio_ra || "",
            editMethod: row.method_code || "manual",
            editNote: row.status_note || "",
        };
    }
    closeDrawer() { this.state.drawer = null; }
    async saveDrawer() {
        const d = this.state.drawer;
        if (!d) return;
        try {
            await this.orm.call("cham_cong.ky_cong", "update_daily_attendance", [d.id], {
                check_in_hm: d.editCheckIn || null,
                check_out_hm: d.editCheckOut === "" ? "" : d.editCheckOut,
                method: d.editMethod,
                note: d.editNote || "",
            });
            this.state.drawer = null;
            this.notification.add(`Đã cập nhật lượt chấm công của ${d.ten_nv}.`, { type: "success" });
            await this.loadDaily();
        } catch (err) {
            this.notification.add(err?.data?.message || err?.message || "Không thể lưu thay đổi.", { type: "danger" });
        }
    }
    async quickApproveFullDay() {
        const d = this.state.drawer;
        if (!d) return;
        try {
            await this.orm.call("cham_cong.ky_cong", "update_daily_attendance", [d.id], {
                quick_full_day: true,
                note: "Admin duyệt đủ công chuẩn (1.0)",
            });
            this.state.drawer = null;
            this.notification.add(`Đã duyệt đủ 1.0 công chuẩn cho ${d.ten_nv}!`, { type: "success" });
            await this.loadDaily();
        } catch (err) {
            this.notification.add(err?.data?.message || err?.message || "Không thể duyệt nhanh.", { type: "danger" });
        }
    }

    openAddAttendance() {
        const defaultDate = this.state.dailyDate || new Date().toISOString().slice(0, 10);
        const firstEmpId = this.state.dailyEmployees.length ? String(this.state.dailyEmployees[0].id) : "";
        this.state.addAttModal = {
            employee_id: firstEmpId,
            date_str: defaultDate,
            check_in_hm: "08:00",
            check_out_hm: "17:30",
            note: "Chấm công bù (Đi công tác / Quên chấm)",
        };
    }
    async submitAddAttendance() {
        const m = this.state.addAttModal;
        if (!m || !m.employee_id) {
            this.notification.add("Vui lòng chọn nhân viên.", { type: "warning" });
            return;
        }
        try {
            await this.orm.call("cham_cong.ky_cong", "create_manual_attendance", [], {
                employee_id: parseInt(m.employee_id, 10),
                date_str: m.date_str,
                check_in_hm: m.check_in_hm || "08:00",
                check_out_hm: m.check_out_hm || "17:30",
                note: m.note || "Chấm công bù",
            });
            this.state.addAttModal = null;
            this.notification.add("Đã thêm lượt chấm công bù thành công!", { type: "success" });
            await this.loadDaily();
        } catch (err) {
            this.notification.add(err?.data?.message || err?.message || "Không thể thêm lượt chấm công.", { type: "danger" });
        }
    }

    exportDailyCsv() {
        const list = this.state.dailyRows || [];
        const headers = ["Mã NV", "Họ tên", "Phòng ban", "Ngày", "Phương thức", "Giờ vào", "Giờ ra", "Số giờ làm", "Công ngày", "Đi muộn (phút)", "Trạng thái", "Ghi chú"];
        const esc = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
        const lines = [headers.map(esc).join(",")];
        for (const r of list) {
            lines.push([
                r.ma_nv, r.ten_nv, r.department_name, r.ngay, r.phuong_thuc,
                r.gio_vao || "--:--", r.gio_ra || "--:--", r.so_gio_lam, r.cong_ngay,
                r.phut_di_tre, this.dailyStatusLabel(r.status), r.status_note,
            ].map(esc).join(","));
        }
        const blob = new Blob(["\uFEFF" + lines.join("\n")], { type: "text/csv;charset=utf-8;" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = `Nhat_ky_cham_cong_${this.state.dailyDate || "tat_ca"}.csv`;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        URL.revokeObjectURL(url);
        this.notification.add(`Đã xuất file CSV (${list.length} bản ghi).`, { type: "success" });
    }

    setReqFilter(f) { this.state.reqFilter = f; this.loadRequests(); }

    async openMyProfile() {
        this.action.doAction({ type: "ir.actions.client", name: "Hồ sơ của tôi", tag: "cham_cong.my_profile" });
    }
    async approveLine(row) {
        await this.orm.call("cham_cong.bang_cong", "action_approve", [[row.id]]);
        this.notification.add(`Đã duyệt bảng công của ${row.ten_nv}.`, { type: "success" }); await this.loadData();
    }
    async approveAll() {
        await this.orm.call("cham_cong.ky_cong", "action_approve_all_pending", [[this.state.currentPeriod.id]]);
        this.notification.add("Đã duyệt toàn bộ bảng công đang chờ duyệt.", { type: "success" }); await this.loadData();
    }
    async syncAll() {
        await this.orm.call("cham_cong.ky_cong", "action_sync_all", [[this.state.currentPeriod.id]]);
        this.notification.add("Đã đồng bộ dữ liệu từ nhật ký chấm công.", { type: "info" }); await this.loadData();
    }
    openEdit(row) { this.state.editModal = { ...row }; }
    async saveEdit() {
        const m = this.state.editModal;
        await this.orm.call("cham_cong.bang_cong", "action_update_values", [[m.id]], {
            cong_thuc_te: parseFloat(m.cong_thuc_te || 0),
            cong_phep_le: parseFloat(m.cong_phep_le || 0),
            nghi_khong_luong: parseFloat(m.nghi_khong_luong || 0),
            gio_ot_150: parseFloat(m.gio_ot_150 || 0),
            gio_ot_200: parseFloat(m.gio_ot_200 || 0),
            gio_ot_300: parseFloat(m.gio_ot_300 || 0),
            so_lan_di_tre: parseInt(m.so_lan_di_tre || 0, 10),
            ghi_chu: m.ghi_chu || "",
        });
        this.state.editModal = null; this.notification.add("Đã cập nhật bảng công tháng.", { type: "success" }); await this.loadData();
    }
    openReview(row) { this.state.reviewModal = { id: row.id, ma_nv: row.ma_nv, ten_nv: row.ten_nv, reason: row.ly_do_ra_soat || "" }; }
    async saveReview() {
        const m = this.state.reviewModal;
        try {
            if (this.state.isAdmin) {
                await this.orm.call("cham_cong.bang_cong", "action_mark_review", [[m.id]], { reason: m.reason || "", source: "noi_bo" });
                this.notification.add("Đã đánh dấu Cần rà soát.", { type: "warning" });
            } else {
                await this.orm.call("cham_cong.bang_cong", "action_submit_complaint", [[m.id]], { reason: m.reason || "" });
                this.notification.add("Đã gửi khiếu nại tới Quản trị viên.", { type: "success" });
            }
            this.state.reviewModal = null; await this.loadData();
        } catch (err) { this.notification.add(err?.data?.message || "Không thể gửi yêu cầu.", { type: "danger" }); }
    }
    openNewRequest() {
        const today = new Date().toISOString().slice(0, 10);
        this.state.newReqModal = { loai_don: "quen_cham_cong", ngay_phat_sinh: today, gio_ra_bo_sung: "17:35", so_ngay: 1, so_gio_ot: 2, ly_do: "", bang_chung: "" };
    }
    async submitNewRequest() {
        const m = this.state.newReqModal;
        try {
            await this.orm.call("cham_cong.don_giai_trinh", "submit_my_request", [], {
                loai_don: m.loai_don, ngay_phat_sinh: m.ngay_phat_sinh, ly_do: m.ly_do,
                bang_chung: m.bang_chung, so_ngay: parseFloat(m.so_ngay || 1),
                so_gio_ot: parseFloat(m.so_gio_ot || 0), gio_ra_bo_sung: m.gio_ra_bo_sung,
            });
            this.state.newReqModal = null;
            this.notification.add("Đã gửi đơn thành công! Đang chờ Admin duyệt.", { type: "success" });
            await this.loadRequests();
        } catch (err) { this.notification.add(err?.data?.message || "Không gửi được đơn.", { type: "danger" }); }
    }
    async approveRequest(rq) {
        await this.orm.call("cham_cong.don_giai_trinh", "action_approve_request", [[rq.id]]);
        this.notification.add(`Đã duyệt đơn của ${rq.ten_nv} và tự động cập nhật bảng công!`, { type: "success" });
        await this.loadRequests();
    }
    async rejectRequest(rq) {
        await this.orm.call("cham_cong.don_giai_trinh", "action_reject_request", [[rq.id]]);
        this.notification.add(`Đã từ chối đơn của ${rq.ten_nv}.`, { type: "warning" });
        await this.loadRequests();
    }
    async openSessions(row) { this.state.sessionModal = await this.orm.call("cham_cong.bang_cong", "get_sessions", [[row.id]]); }
}

registry.category("actions").add("cham_cong.attendance_dashboard", AttendanceDashboard);

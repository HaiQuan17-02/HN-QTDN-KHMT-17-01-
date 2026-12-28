/** @odoo-module **/
import { Component, onWillStart, proxy, useProps } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";

export class AnalyticsDashboard extends Component {
    static template = "bao_cao_nhan_su.AnalyticsDashboard";
    props = useProps(standardActionServiceProps);

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.state = proxy({
            loading: true,
            isAdmin: false,
            ownEmployee: null,
            periods: [],
            currentPeriod: null,
            selectedPeriodId: "",
            departments: [],
            departmentId: "",
            alertFilter: "all",
            search: "",
            kpis: {
                total_nv: 0, chinh_thuc: 0, thu_viec: 0, thai_san: 0,
                attendance_rate: 0, total_late: 0, total_missing_face: 0,
                total_ot: 0, ot_150: 0, ot_200: 0, ot_300: 0, overload_count: 0,
                total_net: 0, prev_net: 0, delta_pct: 0,
            },
            trend6m: [],
            payrollStructure: [],
            deptComparison: [],
            watchlist: [],
            healthCard: null,
        });
        this._searchTimer = null;
        onWillStart(() => this.loadData());
    }

    async loadData() {
        this.state.loading = true;
        try {
            const data = await this.orm.call("bao_cao_nhan_su.service", "get_analytics_data", [], {
                ky_luong_id: this.state.selectedPeriodId ? parseInt(this.state.selectedPeriodId, 10) : null,
                department_id: this.state.departmentId ? parseInt(this.state.departmentId, 10) : null,
                alert_filter: this.state.alertFilter || "all",
                search: this.state.search || null,
            });
            this.state.isAdmin = Boolean(data.is_admin);
            this.state.ownEmployee = data.own_employee || null;
            this.state.periods = data.periods || [];
            this.state.currentPeriod = data.current_period || null;
            this.state.selectedPeriodId = this.state.currentPeriod ? String(this.state.currentPeriod.id) : "";
            this.state.departments = data.departments || [];
            this.state.kpis = data.kpis || this.state.kpis;
            this.state.trend6m = data.trend_6m || [];
            this.state.payrollStructure = data.payroll_structure || [];
            this.state.deptComparison = data.dept_comparison || [];
            this.state.watchlist = data.watchlist || [];
        } catch (err) {
            this.notification.add(err?.data?.message || err?.message || "Không thể tải dữ liệu báo cáo.", { type: "danger" });
        } finally {
            this.state.loading = false;
        }
    }

    async openHealthCard(employeeId) {
        try {
            const card = await this.orm.call("bao_cao_nhan_su.service", "get_employee_health_card", [employeeId], {
                ky_luong_id: this.state.selectedPeriodId ? parseInt(this.state.selectedPeriodId, 10) : null,
            });
            this.state.healthCard = card;
        } catch (err) {
            this.notification.add(err?.data?.message || "Không thể mở Employee Health Card.", { type: "danger" });
        }
    }

    exportCsv() {
        const params = new URLSearchParams();
        if (this.state.selectedPeriodId) params.set("ky_luong_id", this.state.selectedPeriodId);
        if (this.state.departmentId) params.set("department_id", this.state.departmentId);
        if (this.state.alertFilter && this.state.alertFilter !== "all") params.set("alert_filter", this.state.alertFilter);
        if (this.state.search) params.set("search", this.state.search);
        window.location.href = `/bao-cao-nhan-su/export-csv?${params.toString()}`;
    }

    onPeriodChange(ev) { this.state.selectedPeriodId = ev.target.value; this.loadData(); }
    onDeptChange(ev) { this.state.departmentId = ev.target.value; this.loadData(); }
    onAlertChange(ev) { this.state.alertFilter = ev.target.value; this.loadData(); }
    onSearchInput(ev) {
        this.state.search = ev.target.value;
        clearTimeout(this._searchTimer);
        this._searchTimer = setTimeout(() => this.loadData(), 250);
    }

    fmtMoney(val) {
        const n = Number(val || 0);
        return (Number.isFinite(n) ? Math.round(n) : 0).toLocaleString("vi-VN") + " ₫";
    }

    fmtShortTrieu(val) {
        const n = Number(val || 0);
        if (!Number.isFinite(n) || n <= 0) return "0 tr";
        if (n >= 1_000_000_000) return (n / 1_000_000_000).toFixed(2) + " tỷ";
        return Math.round(n / 1_000_000).toLocaleString("vi-VN") + " tr";
    }

    fmtHours(val) {
        const n = Number(val || 0);
        if (!Number.isFinite(n)) return "0h";
        return (Number.isInteger(n) ? n : n.toFixed(1)) + "h";
    }

    get trendRangeLabel() {
        const arr = this.state.trend6m || [];
        if (!arr.length) return "";
        if (arr.length === 1) return arr[0].label;
        return `${arr[0].label} – ${arr[arr.length - 1].label}`;
    }

    get trendGeom() {
        const arr = this.state.trend6m || [];
        const top = 22, bottom = 210, left = 56, right = 544;
        const chartH = bottom - top;
        const chartW = right - left;
        const maxNet = Math.max(10, ...arr.map((x) => Number(x.net_trieu || 0))) * 1.15;
        const maxOt = Math.max(10, ...arr.map((x) => Number(x.total_ot || 0))) * 1.15;

        const yTicks = [0, 1, 2, 3, 4].map((idx) => {
            const frac = idx / 4;
            const y = bottom - frac * chartH;
            return {
                idx,
                y: Math.round(y),
                leftLabel: Math.round(maxNet * frac),
                rightLabel: Math.round(maxOt * frac),
            };
        });

        const step = arr.length ? chartW / arr.length : chartW;
        const barW = Math.min(54, Math.max(24, step * 0.52));
        const bars = arr.map((item, i) => {
            const cx = left + step * (i + 0.5);
            const h = Math.max(4, (Number(item.net_trieu || 0) / maxNet) * chartH);
            const y = bottom - h;
            const otY = bottom - (Number(item.total_ot || 0) / maxOt) * chartH;
            return {
                ...item,
                cx: Math.round(cx),
                x: Math.round(cx - barW / 2),
                w: Math.round(barW),
                y: Math.round(y),
                h: Math.round(h),
                otY: Math.round(otY),
            };
        });

        const linePoints = bars.map((b) => `${b.cx},${b.otY}`).join(" ");
        return { yTicks, bars, linePoints };
    }

    get donutSlices() {
        const items = this.state.payrollStructure || [];
        const total = items.reduce((acc, it) => acc + Math.max(0, Number(it.value || 0)), 0) || 1;
        const C = 2 * Math.PI * 74;
        let offset = 0;
        return items.map((it) => {
            const frac = Math.max(0, Number(it.value || 0)) / total;
            const seg = Math.max(0, frac * C - 2);
            const slice = {
                ...it,
                dashArray: `${seg.toFixed(1)} ${(C - seg).toFixed(1)}`,
                dashOffset: (-offset).toFixed(1),
            };
            offset += frac * C;
            return slice;
        });
    }

    get deptGeom() {
        const items = this.state.deptComparison || [];
        const top = 18, bottom = 204, left = 48, right = 940;
        const chartH = bottom - top;
        const chartW = right - left;
        const maxVal = Math.max(105, ...items.map((d) => Math.max(d.avg_score || 0, d.avg_ot || 0)));
        const yTicks = [0, 25, 50, 75, 100].map((val) => ({
            val,
            y: Math.round(bottom - (val / maxVal) * chartH),
        }));

        const step = items.length ? chartW / items.length : chartW;
        const barW = Math.min(46, Math.max(12, step * 0.28));
        const gap = Math.min(10, Math.max(4, barW * 0.22));
        const groups = items.map((d, idx) => {
            const cx = left + step * (idx + 0.5);
            const scoreH = Math.max(3, ((d.avg_score || 0) / maxVal) * chartH);
            const otH = Math.max(3, ((d.avg_ot || 0) / maxVal) * chartH);
            const shortName = d.name.length > 14 ? d.name.slice(0, 13) + "…" : d.name;
            return {
                ...d,
                shortName,
                cx: Math.round(cx),
                barW: Math.round(barW),
                scoreX: Math.round(cx - barW - gap / 2),
                scoreY: Math.round(bottom - scoreH),
                scoreH: Math.round(scoreH),
                otX: Math.round(cx + gap / 2),
                otY: Math.round(bottom - otH),
                otH: Math.round(otH),
            };
        });
        return { yTicks, groups };
    }
}

registry.category("actions").add("bao_cao_nhan_su.analytics_dashboard", AnalyticsDashboard);

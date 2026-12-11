odoo.define('hr_ai_payroll_calendar.AttendanceSummaryCalendar', function (require) {
    "use strict";

    /**
     * Calendar view mở rộng cho Lịch cuộc họp (hr.meeting.calendar):
     * panel "Chấm công theo ngày" ở sidebar bên phải.
     *
     * - CLICK MỘT NGÀY trên lưới lịch -> panel hiển thị danh sách chấm công
     *   của đúng ngày đó (tên, phòng ban, giờ vào/ra, trạng thái có màu).
     *   Lưu ý: trên màn hình này, click ngày được dùng để CHỌN NGÀY XEM
     *   thay vì mở dialog tạo cuộc họp (tạo cuộc họp vẫn dùng nút "Tạo").
     * - Mặc định khi mở màn hình: chọn NGÀY HÔM NAY (nếu thuộc tháng đang
     *   xem), ngược lại chọn ngày đang highlight của kỳ.
     * - Chuyển tháng: phần "Tổng quan tháng" cập nhật theo tháng mới,
     *   ngày chọn tự nhảy về mặc định của tháng đó.
     * - HR/Kế toán/Quản trị: click card nhân viên mở form bản ghi chấm công.
     */

    const CalendarRenderer = require('web.CalendarRenderer');
    const CalendarView = require('web.CalendarView');
    const viewRegistry = require('web.view_registry');
    const core = require('web.core');
    const qweb = core.qweb;

    const AttendanceSummaryRenderer = CalendarRenderer.extend({
        events: _.extend({}, CalendarRenderer.prototype.events, {
            'click .o_attsum_card[data-kind]': '_onAttsumCardClick',
            'click .o_attday_record[data-res-id]': '_onAttdayRecordClick',
        }),

        /**
         * @override — chặn hành vi "click/kéo ngày -> mở dialog tạo sự kiện"
         * và thay bằng "chọn ngày cho panel chấm công".
         */
        _getFullCalendarOptions: function () {
            const options = this._super(...arguments);
            const self = this;
            options.select = function (selectionInfo) {
                // Ngày người dùng vừa click/kéo chọn trên lưới lịch
                self.attSelectedDay = moment(selectionInfo.start);
                if (self.calendar) {
                    self.calendar.unselect(); // bỏ highlight vùng chọn của FullCalendar
                }
                self._renderAttendancePanel().catch(function (error) {
                    console.error('[AttendanceDayPanel] Lỗi tải dữ liệu ngày:', error);
                });
            };
            return options;
        },

        /**
         * @override — điểm vào render chính (chạy lại khi đổi kỳ/tháng)
         */
        async _renderView() {
            await this._super(...arguments);
            this._syncSelectedDay();
            // Không chặn render lịch nếu panel lỗi — panel là phần phụ trợ
            this._renderAttendancePanel().catch(function (error) {
                console.error('[AttendanceDayPanel] Không tải được số liệu:', error);
            });
        },

        /**
         * Đảm bảo ngày đang chọn thuộc tháng đang xem; nếu không thì
         * chọn mặc định: HÔM NAY (nếu cùng tháng) hoặc ngày highlight của kỳ.
         */
        _syncSelectedDay: function () {
            const target = this.state.target_date;
            const sameMonth = (m) => m && m.month() === target.month() && m.year() === target.year();
            if (!sameMonth(this.attSelectedDay)) {
                const today = moment();
                this.attSelectedDay = sameMonth(today) ? today.clone() : target.clone();
            }
        },

        /**
         * Lấy dữ liệu (ngày chọn + tổng quan tháng) trong 1 RPC và vẽ panel.
         */
        async _renderAttendancePanel() {
            if (!this.$sidebar || !this.$sidebar.length) {
                return;
            }
            const target = this.state.target_date;
            const dayStr = this.attSelectedDay.format('YYYY-MM-DD');
            const data = await this._rpc({
                model: 'hr.meeting.calendar',
                method: 'get_attendance_panel_full',
                args: [dayStr, target.month() + 1, target.year()],
            });
            // Render lại panel (xóa bản cũ — _renderView chạy nhiều lần)
            this.$sidebar.find('.o_attsum_panel').remove();
            this.$sidebar.append(qweb.render(
                'hr_ai_payroll_calendar.AttendanceSummaryPanel', { data: data }
            ));
        },

        /**
         * Click card nhân viên (HR/Kế toán/Quản trị) -> mở form bản ghi chấm công.
         */
        _onAttdayRecordClick: function (ev) {
            ev.preventDefault();
            const resId = parseInt($(ev.currentTarget).data('res-id'), 10);
            if (!resId) {
                return;
            }
            this.do_action({
                type: 'ir.actions.act_window',
                res_model: 'cham_cong',
                res_id: resId,
                views: [[false, 'form']],
                target: 'current',
            });
        },

        /**
         * Click card tổng quan tháng -> mở danh sách cùng domain với số liệu.
         */
        async _onAttsumCardClick(ev) {
            ev.preventDefault();
            const kind = $(ev.currentTarget).data('kind');
            const target = this.state.target_date;
            const action = await this._rpc({
                model: 'hr.meeting.calendar',
                method: 'get_attendance_panel_action',
                args: [kind, target.month() + 1, target.year()],
            });
            if (action) {
                this.do_action(action);
            }
        },
    });

    const AttendanceSummaryCalendarView = CalendarView.extend({
        config: _.extend({}, CalendarView.prototype.config, {
            Renderer: AttendanceSummaryRenderer,
        }),
    });

    viewRegistry.add('attendance_summary_calendar', AttendanceSummaryCalendarView);

    return AttendanceSummaryCalendarView;
});

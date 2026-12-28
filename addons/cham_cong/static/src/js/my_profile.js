/** @odoo-module **/
import { Component, onWillStart, proxy, useProps } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";

export class MyProfile extends Component {
    static template = "cham_cong.MyProfile";
    props = useProps(standardActionServiceProps);

    setup() {
        this.orm = useService("orm");
        this.state = proxy({ loading: true, error: "", emp: {}, evaluations: [] });
        onWillStart(() => this.load());
    }

    async load() {
        this.state.loading = true;
        try {
            const data = await this.orm.call("hr.employee", "get_my_profile_data", []);
            if (!data.ok) {
                this.state.error = data.message || "Không tìm thấy hồ sơ cá nhân.";
            } else {
                this.state.emp = data.employee || {};
                this.state.evaluations = data.evaluations || [];
            }
        } catch (err) {
            this.state.error = err?.data?.message || "Không tải được hồ sơ cá nhân.";
        } finally {
            this.state.loading = false;
        }
    }

    fmtMoney(val) {
        return Math.round(Number(val || 0)).toLocaleString("vi-VN") + " ₫";
    }
}

registry.category("actions").add("cham_cong.my_profile", MyProfile);

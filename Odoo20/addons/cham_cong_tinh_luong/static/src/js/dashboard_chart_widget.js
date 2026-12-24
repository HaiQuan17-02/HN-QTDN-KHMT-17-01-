import { Component, xml, useProps } from "@odoo/owl";
import { useChart } from "@web/core/utils/chart_hook";
import { registry } from "@web/core/registry";
import { standardFieldProps } from "@web/views/fields/standard_field_props";
class DashboardChart extends Component {
    static template = xml`<div style="height:280px;position:relative"><canvas t-ref="this.chart.ref"/></div>`;
    props = useProps(standardFieldProps);
    setup() {
        this.chart = useChart(() => {
            const cfg = JSON.parse(this.props.record.data[this.props.name] || "{}");
            return {type: cfg.type || "bar", data: { labels: cfg.labels || [], datasets: cfg.datasets || [] },
                    options: {responsive:true, maintainAspectRatio:false, ...cfg.options}};
        });
    }
}
registry.category("fields").add("dashboard_chart_widget", {component:DashboardChart});

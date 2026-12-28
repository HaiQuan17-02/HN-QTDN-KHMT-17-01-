/** @odoo-module **/
import { Component, proxy } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

function parseSafeMarkdown(rawText) {
    const lines = String(rawText || "").replace(/\r/g, "").split("\n");
    const blocks = [];
    let idx = 0;
    for (const rawLine of lines) {
        const trimmed = rawLine.trim();
        if (!trimmed) continue;
        const isHeading = /^#{1,4}\s+/.test(trimmed);
        const isBullet = !isHeading && /^[-*•]\s+/.test(trimmed);
        const cleanLine = isHeading
            ? `**${trimmed.replace(/^#{1,4}\s+/, "").replace(/\*\*/g, "")}**`
            : (isBullet ? trimmed.replace(/^[-*•]\s+/, "") : trimmed);
        const parts = [];
        const chunks = cleanLine.split(/(\*\*[^*]+\*\*)/g);
        let pIdx = 0;
        for (const ch of chunks) {
            if (!ch) continue;
            if (ch.startsWith("**") && ch.endsWith("**") && ch.length > 4) {
                parts.push({ idx: pIdx++, bold: true, text: ch.slice(2, -2) });
            } else {
                parts.push({ idx: pIdx++, bold: false, text: ch });
            }
        }
        blocks.push({ idx: idx++, isBullet, parts });
    }
    return blocks;
}

export class ErpAiAssistant extends Component {
    static template = "bao_cao_nhan_su.ErpAiAssistant";

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this._msgSeq = 1;
        this._initialized = false;
        this.state = proxy({
            open: false,
            wide: false,
            sending: false,
            isAdmin: false,
            roleLabel: "Trợ lý ERP",
            draft: "",
            quickPrompts: [],
            quickActions: [],
            messages: [],
        });
    }

    async _ensureInit() {
        if (this._initialized) return;
        this._initialized = true;
        try {
            const info = await this.orm.call("bao_cao_nhan_su.ai_assistant", "get_init_state", []);
            this.state.isAdmin = Boolean(info.is_admin);
            this.state.roleLabel = info.role_label || "Trợ lý ERP";
            this.state.quickPrompts = info.quick_prompts || [];
            this.state.quickActions = info.quick_actions || [];
            this.state.messages = [this._makeMsg("bot", info.greeting || "Xin chào! Tôi có thể giúp gì cho bạn?")];
        } catch (err) {
            this.state.messages = [this._makeMsg("bot", "Xin chào! Tôi là Trợ lý AI ERP. Hãy nhập câu hỏi của bạn bên dưới.")];
        }
        this._scrollToBottom();
    }

    _makeMsg(role, text, actions = [], isError = false) {
        return {
            id: this._msgSeq++,
            role,
            raw: text,
            blocks: parseSafeMarkdown(text),
            actions: actions || [],
            isError,
        };
    }

    _scrollToBottom() {
        setTimeout(() => {
            const el = document.querySelector(".o_ai_messages");
            if (el) el.scrollTop = el.scrollHeight;
        }, 40);
    }

    async toggleOpen() {
        this.state.open = !this.state.open;
        if (this.state.open) {
            await this._ensureInit();
            this._scrollToBottom();
        }
    }

    toggleWide() {
        this.state.wide = !this.state.wide;
    }

    resetChat() {
        this._initialized = false;
        this.state.messages = [];
        this.state.draft = "";
        this._ensureInit();
    }

    onDraftInput(ev) {
        this.state.draft = ev.target.value;
    }

    onKeyDown(ev) {
        if (ev.key === "Enter" && !ev.shiftKey) {
            ev.preventDefault();
            this.sendMessage();
        }
    }

    sendQuickPrompt(text) {
        this.state.draft = text;
        this.sendMessage();
    }

    async sendMessage() {
        const text = (this.state.draft || "").trim();
        if (!text || this.state.sending) return;

        const history = this.state.messages
            .slice(-8)
            .map((m) => ({ role: m.role === "user" ? "user" : "model", text: m.raw }));

        this.state.messages.push(this._makeMsg("user", text));
        this.state.draft = "";
        this.state.sending = true;
        this._scrollToBottom();

        try {
            const res = await this.orm.call("bao_cao_nhan_su.ai_assistant", "chat", [text], { history });
            if (res && res.ok) {
                this.state.messages.push(this._makeMsg("bot", res.reply, res.actions || []));
            } else {
                this.state.messages.push(this._makeMsg("bot", res?.message || "Không nhận được phản hồi từ AI.", [], true));
            }
        } catch (err) {
            const errMsg = err?.data?.message || err?.message || "Lỗi kết nối máy chủ khi gọi Trợ lý AI.";
            this.state.messages.push(this._makeMsg("bot", errMsg, [], true));
        } finally {
            this.state.sending = false;
            this._scrollToBottom();
        }
    }

    runAction(act) {
        if (!act || !act.tag) return;
        this.action.doAction({
            type: "ir.actions.client",
            name: act.label || "Mở màn hình",
            tag: act.tag,
            context: act.context || {},
        });
    }
}

registry.category("main_components").add("ErpAiAssistant", {
    Component: ErpAiAssistant,
});

/** @odoo-module */

import { Component, onMounted, onWillStart, onWillUnmount, proxy, useProps } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";

const CONFIG_KEY = "fav_sales_dashboard.config_id";

function readStoredConfigIds() {
    const raw = window.localStorage.getItem(CONFIG_KEY);
    if (!raw) {
        return [];
    }
    if (/^\d+$/.test(raw)) {
        return [Number(raw)];
    }
    try {
        const parsed = JSON.parse(raw);
        if (Array.isArray(parsed)) {
            return parsed
                .map((value) => Number(value))
                .filter((value) => Number.isInteger(value) && value > 0);
        }
    } catch {
        return [];
    }
    return [];
}

export class FavSalesDashboard extends Component {
    static template = "fav_sales_dashboard.Dashboard";
    props = useProps({
        ...standardActionServiceProps,
    });

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.onDocClick = () => {
            if (this.state.storesOpen) {
                this.state.storesOpen = false;
            }
        };
        this.state = proxy({
            preset: "today",
            dateFrom: this.todayString(),
            dateTo: this.todayString(),
            configIds: readStoredConfigIds(),
            storesOpen: false,
            data: null,
            loading: false,
        });
        onWillStart(() => this.load());
        onMounted(() => document.addEventListener("click", this.onDocClick));
        onWillUnmount(() => document.removeEventListener("click", this.onDocClick));
    }

    todayString() {
        const now = new Date();
        return this.formatLocalDate(now);
    }

    formatLocalDate(date) {
        const month = String(date.getMonth() + 1).padStart(2, "0");
        const day = String(date.getDate()).padStart(2, "0");
        return `${date.getFullYear()}-${month}-${day}`;
    }

    dateOffsetString(daysFromToday) {
        const today = this.todayString();
        const current = new Date(`${today}T12:00:00`);
        current.setDate(current.getDate() + daysFromToday);
        return this.formatLocalDate(current);
    }

    applyPreset(preset) {
        const today = this.todayString();
        this.state.preset = preset;
        if (preset === "today") {
            this.state.dateFrom = today;
            this.state.dateTo = today;
        } else if (preset === "yesterday") {
            const y = this.dateOffsetString(-1);
            this.state.dateFrom = y;
            this.state.dateTo = y;
        } else if (preset === "7d") {
            this.state.dateFrom = this.dateOffsetString(-6);
            this.state.dateTo = today;
        } else if (preset === "30d") {
            this.state.dateFrom = this.dateOffsetString(-29);
            this.state.dateTo = today;
        }
    }

    async load() {
        if (this.state.preset !== "custom") {
            this.applyPreset(this.state.preset);
        }
        this.state.loading = true;
        try {
            const data = await this.orm.call("pos.order", "get_sales_dashboard", [], {
                date_from: this.state.dateFrom,
                date_to: this.state.dateTo,
                config_ids: this.state.configIds,
            });
            this.state.data = data;
            this.state.dateFrom = data.date_from;
            this.state.dateTo = data.date_to;
            const known = new Set((data.configs || []).map((cfg) => cfg.id));
            const kept = this.state.configIds.filter((id) => known.has(id));
            if (kept.length !== this.state.configIds.length) {
                this.state.configIds = kept;
                this.persistStores();
            }
        } finally {
            this.state.loading = false;
        }
    }

    setPreset(preset) {
        this.applyPreset(preset);
        this.load();
    }

    onDateFrom(event) {
        this.state.preset = "custom";
        this.state.dateFrom = event.target.value;
        this.load();
    }

    onDateTo(event) {
        this.state.preset = "custom";
        this.state.dateTo = event.target.value;
        this.load();
    }

    persistStores() {
        if (this.state.configIds.length) {
            window.localStorage.setItem(CONFIG_KEY, JSON.stringify(this.state.configIds));
        } else {
            window.localStorage.removeItem(CONFIG_KEY);
        }
    }

    keepMenuOpen(event) {
        event.stopPropagation();
    }

    toggleStores(event) {
        event.stopPropagation();
        this.state.storesOpen = !this.state.storesOpen;
    }

    storeNames() {
        const configs = this.state.data?.configs || [];
        const picked = new Set(this.state.configIds);
        return configs.filter((cfg) => picked.has(cfg.id)).map((cfg) => cfg.name);
    }

    storeLabel() {
        const configs = this.state.data?.configs || [];
        const names = this.storeNames();
        if (!names.length || names.length === configs.length) {
            return "All stores";
        }
        if (names.length === 1) {
            return names[0];
        }
        return names.join(" + ");
    }

    isStoreOn(configId) {
        return !this.state.configIds.length || this.state.configIds.includes(configId);
    }

    selectAllStores(event) {
        event.stopPropagation();
        this.state.configIds = [];
        this.persistStores();
        this.load();
    }

    toggleStore(configId, event) {
        event.stopPropagation();
        const configs = this.state.data?.configs || [];
        const allIds = configs.map((cfg) => cfg.id);
        let selected = this.state.configIds.length ? [...this.state.configIds] : [...allIds];
        if (selected.includes(configId)) {
            selected = selected.filter((id) => id !== configId);
        } else {
            selected.push(configId);
        }
        if (!selected.length || (allIds.length && selected.length === allIds.length)) {
            this.state.configIds = [];
        } else {
            this.state.configIds = selected;
        }
        this.persistStores();
        this.load();
    }

    get currency() {
        return this.state.data?.currency || { symbol: "Rp", position: "before" };
    }

    formatMoney(value) {
        const amount = Number(value) || 0;
        const c = this.currency;
        const formatted = new Intl.NumberFormat("id-ID", {
            minimumFractionDigits: 0,
            maximumFractionDigits: 0,
        }).format(amount);
        if (c.position === "after") {
            return `${formatted} ${c.symbol || ""}`.trim();
        }
        return `${c.symbol || "Rp"}${formatted}`;
    }

    formatNumber(value) {
        return new Intl.NumberFormat("id-ID").format(Number(value) || 0);
    }

    maxSeries() {
        const series = this.state.data?.series || [];
        return Math.max(0, ...series.map((row) => Number(row.amount) || 0));
    }

    barHeight(value) {
        const max = this.maxSeries();
        const amount = Number(value) || 0;
        if (amount <= 0 || max <= 0) {
            return "2%";
        }
        const pct = Math.max(2, (amount / max) * 100);
        return `${pct}%`;
    }

    shareBar(share) {
        const pct = Math.max(0, Math.min(100, Number(share) || 0));
        return `${pct}%`;
    }

    seriesLabel(bucket) {
        if (this.state.data?.series_granularity === "hour") {
            return bucket.label;
        }
        return bucket.short_label || bucket.label;
    }

    openReceipt(receipt) {
        this.action.doAction({
            type: "ir.actions.act_window",
            name: receipt.name,
            res_model: "pos.order",
            res_id: receipt.id,
            views: [[false, "form"]],
            target: "current",
        });
    }
}

registry.category("actions").add("fav_sales_dashboard.dashboard", FavSalesDashboard);
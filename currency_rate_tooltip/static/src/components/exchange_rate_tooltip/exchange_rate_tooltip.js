import { Component, onWillStart, useState } from "@odoo/owl";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { formatDate } from "@web/core/l10n/dates";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { formatFloat } from "@web/core/utils/numbers";

const { DateTime } = luxon;

export class ExchangeRateTooltip extends Component {
    static template = "currency_rate_tooltip.ExchangeRateTooltip";
    static components = { Dropdown, DropdownItem };

    setup() {
        this.action = useService("action");
        this.orm = useService("orm");
        this.state = useState({
            rates: [],
            company_currency: null,
            featured: false,
            loading: true,
            rate_precision: 6,
        });
        this.currentDate = formatDate(DateTime.now());
        onWillStart(() => this.getRates());
    }

    openCurrencies() {
        this.action.doAction("base.action_currency_form");
    }

    formatRate(rate) {
        return formatFloat(rate, { digits: [12, this.state.rate_precision] });
    }

    async getRates() {
        this.state.loading = true;
        try {
            const data = await this.orm.call("res.currency", "get_exchange_rates", []);
            this.state.rates = data.rates;
            this.state.company_currency = data.company_currency;
            this.state.featured = data.featured || false;
            this.state.rate_precision = data.rate_precision || 6;
        } catch {
            this.state.rates = [];
            this.state.featured = false;
        } finally {
            this.state.loading = false;
        }
    }
}

export const systrayItem = { Component: ExchangeRateTooltip };

registry.category("systray").add(
    "currency_rate_tooltip.exchange_rate_tooltip",
    systrayItem,
    { sequence: 1 }
);

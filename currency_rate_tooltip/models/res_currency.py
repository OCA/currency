# Part of Odoo. See LICENSE file for full copyright and licensing details.
from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import float_round

RATE_DECIMAL_PRECISION = 6


class ResCurrency(models.Model):
    _inherit = "res.currency"

    show_in_rates_list = fields.Boolean(
        string="Show in Rates List",
        default=True,
        help="Show this currency in the exchange rate tooltip.",
    )
    show_in_systray = fields.Boolean(
        string="Show in Systray",
        default=False,
        help="Show this currency rate directly in the systray.",
    )

    @api.constrains("show_in_systray")
    def _check_single_systray_currency(self):
        if any(rec.show_in_systray for rec in self):
            count = self.search_count([("show_in_systray", "=", True)])
            if count > 1:
                raise ValidationError(
                    self.env._(
                        "Only one currency can be shown in the systray.",
                    )
                )

    @api.model
    def get_exchange_rates(self):
        company_currency = self.env.company.currency_id
        currencies = self.search(
            [
                ("active", "=", True),
                ("id", "!=", company_currency.id),
                "|",
                ("show_in_rates_list", "=", True),
                ("show_in_systray", "=", True),
            ],
            order="name",
        )

        rates_data = []
        featured = False
        for currency in currencies:
            rate_val = float_round(
                currency.inverse_rate,
                precision_digits=RATE_DECIMAL_PRECISION,
            )
            rate_info = {
                "name": currency.name,
                "symbol": currency.symbol,
                "rate": rate_val,
                "company_currency_name": company_currency.name,
                "company_currency_symbol": company_currency.symbol,
            }
            if currency.show_in_rates_list:
                rates_data.append(rate_info)
            if currency.show_in_systray:
                featured = {
                    "name": currency.name,
                    "symbol": currency.symbol,
                    "rate": rate_val,
                    "company_currency_symbol": company_currency.symbol,
                }

        return {
            "company_currency": company_currency.name,
            "rates": rates_data,
            "featured": featured,
            "rate_precision": RATE_DECIMAL_PRECISION,
        }

# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, models
from odoo.tools import float_round


class PurchaseOrderLine(models.Model):
    _inherit = "purchase.order.line"

    def _purchase_unit_price_currency(self):
        self.ensure_one()
        return (
            self.currency_id
            or self.company_id.currency_id
            or self.env.company.currency_id
        )

    def _purchase_unit_price_round(self, value):
        self.ensure_one()
        return float_round(
            value or 0.0,
            precision_digits=self._purchase_unit_price_currency().price_precision,
        )

    def _reset_price_unit(self, price_unit):
        self.ensure_one()
        return super()._reset_price_unit(
            self._purchase_unit_price_round(price_unit)
        )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            price = vals.get("price_unit")
            if price is None:
                continue
            order = self.env["purchase.order"].browse(vals.get("order_id"))
            currency = (
                order.currency_id
                or self.env.company.currency_id
            )
            vals["price_unit"] = float_round(
                price, precision_digits=currency.price_precision
            )
        return super().create(vals_list)

    def write(self, vals):
        price = vals.get("price_unit")
        if price is None:
            return super().write(vals)
        result = True
        lines_by_currency = self.grouped(
            lambda line: line._purchase_unit_price_currency()
        )
        for currency, lines in lines_by_currency.items():
            line_vals = dict(vals)
            line_vals["price_unit"] = float_round(
                price, precision_digits=currency.price_precision
            )
            result = super(PurchaseOrderLine, lines).write(line_vals) and result
        return result

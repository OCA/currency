# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, models
from odoo.tools import float_round


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    def _sale_unit_price_currency(self):
        self.ensure_one()
        return (
            self.currency_id
            or self.company_id.currency_id
            or self.env.company.currency_id
        )

    def _sale_unit_price_round(self, value):
        self.ensure_one()
        return float_round(
            value or 0.0,
            precision_digits=self._sale_unit_price_currency().price_precision,
        )

    def _reset_price_unit(self):
        res = super()._reset_price_unit()
        self.ensure_one()
        price = self._sale_unit_price_round(self.price_unit)
        self.update({"price_unit": price, "technical_price_unit": price})
        return res

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            price = vals.get("price_unit")
            if price is None:
                continue
            order = self.env["sale.order"].browse(vals.get("order_id"))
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
        lines_by_currency = self.grouped(lambda line: line._sale_unit_price_currency())
        for currency, lines in lines_by_currency.items():
            line_vals = dict(vals)
            line_vals["price_unit"] = float_round(
                price, precision_digits=currency.price_precision
            )
            result = super(SaleOrderLine, lines).write(line_vals) and result
        return result

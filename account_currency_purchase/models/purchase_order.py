# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, models


class PurchaseOrder(models.Model):
    _name = "purchase.order"
    _inherit = ["purchase.order", "account.currency.order.mixin"]

    def _account_currency_stub_move_type(self):
        return "in_invoice"

    @api.depends_context("lang")
    @api.depends(
        "order_line.price_subtotal",
        "currency_id",
        "company_id",
        "currency_rate",
    )
    def _compute_tax_totals(self):
        res = super()._compute_tax_totals()
        for order in self:
            if not order.tax_totals:
                continue
            order.tax_totals = order._account_currency_align_tax_totals(
                order.tax_totals
            )
        return res

# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models


class ResCurrency(models.Model):
    _inherit = "res.currency"

    price_precision = fields.Integer(
        string="Unit Price Precision",
        default=lambda self: self._default_price_precision(),
        help="Number of decimals used to round the company unit price on "
        "invoice lines. Defaults to the Product Price precision.",
    )

    def _default_price_precision(self):
        return self.env["decimal.precision"].precision_get("Product Price")

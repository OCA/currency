# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models
from odoo.tools import float_compare


class AccountMove(models.Model):
    _inherit = "account.move"

    inverse_currency_rate = fields.Float(
        compute="_compute_inverse_currency_rate",
        inverse="_inverse_inverse_currency_rate",
        store=True,
        readonly=False,
    )

    @api.depends(
        "currency_id",
        "company_id",
        "company_currency_id",
        "invoice_currency_rate",
    )
    def _compute_inverse_currency_rate(self):
        for move in self:
            if not move.currency_id or not move.company_id:
                move.inverse_currency_rate = 0.0
                continue
            if move.currency_id == move.company_currency_id:
                move.inverse_currency_rate = 1.0
                continue
            rate = move.invoice_currency_rate or 0.0
            move.inverse_currency_rate = (1.0 / rate) if rate else 0.0

    @api.onchange("inverse_currency_rate")
    def _onchange_inverse_currency_rate(self):
        for move in self:
            if (
                move.state == "draft"
                and move.inverse_currency_rate > 0
                and move.currency_id
                and move.currency_id != move.company_currency_id
            ):
                move.invoice_currency_rate = 1.0 / move.inverse_currency_rate

    def _inverse_inverse_currency_rate(self):
        # The document rate is applied in write(), after the invoice line
        # sync. Doing it here is overwritten when that sync restores the
        # previous rate.
        return

    def _account_currency_apply_inverse_rate(self):
        for move in self:
            if (
                not move.currency_id
                or not move.company_currency_id
                or move.currency_id == move.company_currency_id
            ):
                continue
            inverse = move.inverse_currency_rate or 0.0
            if not inverse:
                continue
            rate = 1.0 / inverse
            if not float_compare(move.invoice_currency_rate, rate, precision_digits=12):
                continue
            move.invoice_currency_rate = rate

    def write(self, vals):
        inverse_edit = "inverse_currency_rate" in vals
        res = super().write(vals)
        if inverse_edit:
            self._account_currency_apply_inverse_rate()
        return res

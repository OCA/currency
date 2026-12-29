# Copyright 2026 La Casa del Carpintero
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html).

from odoo import Command, api, fields, models

from ..models.account_move import ASK_KEY


class ResCurrencyRateConfirmWizard(models.TransientModel):
    _name = "res.currency.rate.confirm.wizard"
    _description = "Decide the Exchange Rate of the Day"

    confirmation_id = fields.Many2one(
        comodel_name="res.currency.rate.confirmation",
        required=True,
        readonly=True,
        ondelete="cascade",
    )
    company_id = fields.Many2one(related="confirmation_id.company_id")
    currency_id = fields.Many2one(related="confirmation_id.currency_id")
    company_currency_id = fields.Many2one(related="confirmation_id.company_currency_id")
    date = fields.Date(related="confirmation_id.date")
    provider_id = fields.Many2one(related="confirmation_id.provider_id")
    provider_rate = fields.Float(
        related="confirmation_id.provider_rate", digits=(16, 6)
    )
    provider_rate_date = fields.Date(related="confirmation_id.provider_rate_date")
    decided = fields.Boolean(compute="_compute_decided")
    decided_rate = fields.Float(related="confirmation_id.rate", digits=(16, 6))
    suggested_rate = fields.Float(digits=(16, 6), readonly=True)
    rate = fields.Float(
        string="My Rate",
        digits=(16, 6),
        help="Units of the company currency per unit of the currency.",
    )
    can_set_own = fields.Boolean(compute="_compute_can_set_own")
    origin = fields.Selection(
        selection=lambda self: (
            self.env["res.currency.rate.confirmation"]._fields["origin"].selection
        ),
        default="menu",
        readonly=True,
    )
    move_ids = fields.Many2many(
        comodel_name="account.move",
        relation="res_currency_rate_confirm_wizard_move_rel",
        readonly=True,
    )
    payment_ids = fields.Many2many(
        comodel_name="account.payment",
        relation="res_currency_rate_confirm_wizard_payment_rel",
        readonly=True,
    )
    payment_register_id = fields.Many2one(
        comodel_name="account.payment.register", readonly=True
    )

    @api.depends("confirmation_id.state")
    def _compute_decided(self):
        for wizard in self:
            wizard.decided = wizard.confirmation_id.state == "confirmed"

    @api.depends("decided")
    @api.depends_context("uid")
    def _compute_can_set_own(self):
        user = self.env.user
        can_set = user.has_group("currency_rate_daily_confirm.group_set_rate")
        can_change = user.has_group("currency_rate_daily_confirm.group_change_rate")
        for wizard in self:
            wizard.can_set_own = can_change if wizard.decided else can_set

    @api.model
    def _action_open(
        self,
        company,
        currency,
        date,
        origin="menu",
        moves=None,
        payments=None,
        payment_register=None,
    ):
        """Open the window to decide the rate of ``currency`` on ``date``."""
        confirmation = self.env["res.currency.rate.confirmation"]._get_for(
            company, currency, date
        )
        suggested = confirmation._suggested_rate()
        decided = confirmation.state == "confirmed"
        wizard = self.create(
            {
                "confirmation_id": confirmation.id,
                "suggested_rate": suggested,
                "rate": confirmation.rate if decided else suggested,
                "origin": origin,
                "move_ids": [Command.set(moves.ids)] if moves else False,
                "payment_ids": [Command.set(payments.ids)] if payments else False,
                "payment_register_id": payment_register and payment_register.id,
            }
        )
        return {
            "name": self.env._("Exchange Rate of the Day"),
            "type": "ir.actions.act_window",
            "res_model": self._name,
            "res_id": wizard.id,
            "view_mode": "form",
            "target": "new",
            "context": dict(self.env.context, **{ASK_KEY: True}),
        }

    def action_accept_suggested(self):
        self.ensure_one()
        previous = self.confirmation_id._confirm_rate(
            self.suggested_rate, origin=self.origin
        )
        return self._continue(previous)

    def action_use_own(self):
        self.ensure_one()
        previous = self.confirmation_id._confirm_rate(self.rate, origin=self.origin)
        return self._continue(previous)

    def _continue(self, previous):
        """Post what was waiting for the rate of the day."""
        self.ensure_one()
        close = {"type": "ir.actions.act_window_close"}
        if self.move_ids:
            self._refresh_move_rates(previous)
            return self.move_ids.action_post() or close
        if self.payment_ids:
            return self.payment_ids.action_post() or close
        if self.payment_register_id:
            return self.payment_register_id.action_create_payments() or close
        return close

    def _refresh_move_rates(self, previous):
        """The drafts still at the rate Odoo had take the rate of the day.

        A rate typed on a document by hand stays.
        """
        for move in self.move_ids:
            if (
                move.state != "draft"
                or move.currency_id != self.currency_id
                or move.company_id.root_id != self.company_id
                or move._get_invoice_currency_rate_date() != self.date
                or not previous
                or abs(move.invoice_currency_rate * previous - 1.0) > 1e-6
            ):
                continue
            move.invoice_currency_rate = move._get_expected_currency_rate_at(self.date)

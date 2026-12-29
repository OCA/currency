# Copyright 2026 La Casa del Carpintero
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html).

from odoo import models

from .account_move import ASK_KEY


class AccountPayment(models.Model):
    _inherit = "account.payment"

    def _currency_rate_confirmation_keys(self):
        """(company, currency, date) of the customer payments to post here."""
        keys = []
        for payment in self:
            if (
                payment.state != "draft"
                or payment.partner_type != "customer"
                or payment.currency_id == payment.company_currency_id
            ):
                continue
            key = (payment.company_id.root_id, payment.currency_id, payment.date)
            if key not in keys:
                keys.append(key)
        return keys

    def _currency_rate_pending_key(self):
        Confirmation = self.env["res.currency.rate.confirmation"]
        for key in self._currency_rate_confirmation_keys():
            if Confirmation._get_for(*key, create=False).state != "confirmed":
                return key
        return None

    def action_post(self):
        if self.env.context.get(ASK_KEY):
            key = self._currency_rate_pending_key()
            if key:
                return self.env["res.currency.rate.confirm.wizard"]._action_open(
                    *key, origin="document", payments=self
                )
        Confirmation = self.env["res.currency.rate.confirmation"]
        for key in self._currency_rate_confirmation_keys():
            confirmation = Confirmation._get_for(*key)
            if confirmation.state != "confirmed":
                confirmation._confirm_rate(
                    confirmation._current_rate(), origin="auto", check=False
                )
        return super().action_post()

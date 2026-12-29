# Copyright 2026 La Casa del Carpintero
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html).

from odoo import models

from ..models.account_move import ASK_KEY


class AccountPaymentRegister(models.TransientModel):
    _inherit = "account.payment.register"

    def _currency_rate_pending_key(self):
        self.ensure_one()
        if self.partner_type != "customer":
            return None
        Confirmation = self.env["res.currency.rate.confirmation"]
        company = self.company_id.root_id
        for currency in (self.currency_id | self.source_currency_id) - (
            self.company_currency_id
        ):
            key = (company, currency, self.payment_date)
            if Confirmation._get_for(*key, create=False).state != "confirmed":
                return key
        return None

    def action_create_payments(self):
        if self.env.context.get(ASK_KEY):
            key = self._currency_rate_pending_key()
            if key:
                return self.env["res.currency.rate.confirm.wizard"]._action_open(
                    *key, origin="document", payment_register=self
                )
        return super().action_create_payments()

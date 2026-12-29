# Copyright 2026 La Casa del Carpintero
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html).

from odoo import models

# Set by the buttons that post from the screen: only then the window is shown.
ASK_KEY = "currency_rate_confirmation_ask"


class AccountMove(models.Model):
    _inherit = "account.move"

    def _currency_rate_confirmation_keys(self):
        """(company, currency, date) of the customer documents to post here."""
        keys = []
        for move in self:
            if (
                move.state != "draft"
                or not move.is_sale_document(include_receipts=True)
                or move.currency_id == move.company_currency_id
            ):
                continue
            key = (
                move.company_id.root_id,
                move.currency_id,
                move._get_invoice_currency_rate_date(),
            )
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
                    *key, origin="document", moves=self
                )
        return super().action_post()

    def _post(self, soft=True):
        # Posted without the window (an import, a point of sale, a scheduled
        # action): the rate Odoo has is the rate of the day.
        Confirmation = self.env["res.currency.rate.confirmation"]
        for key in self._currency_rate_confirmation_keys():
            confirmation = Confirmation._get_for(*key)
            if confirmation.state != "confirmed":
                confirmation._confirm_rate(
                    confirmation._current_rate(), origin="auto", check=False
                )
        return super()._post(soft=soft)

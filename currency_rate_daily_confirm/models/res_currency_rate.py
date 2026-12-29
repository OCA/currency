# Copyright 2026 La Casa del Carpintero
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html).

from odoo import api, fields, models

from .res_currency_rate_confirmation import ONE_DAY


class ResCurrencyRate(models.Model):
    _inherit = "res.currency.rate"

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        if not self.env.context.get("currency_rate_daily_confirm"):
            records.filtered("provider_id")._sync_rate_confirmations()
        return records

    def write(self, vals):
        """A provider never replaces the rate of a day that is already decided."""
        if self.env.context.get("currency_rate_daily_confirm") or not vals.get(
            "provider_id"
        ):
            return super().write(vals)
        Confirmation = self.env["res.currency.rate.confirmation"]
        decided = self.browse()
        for record in self:
            confirmation = Confirmation._get_for(
                record._get_confirmation_company(),
                record.currency_id,
                record._get_confirmation_date(),
                create=False,
            )
            if confirmation.state == "confirmed":
                decided |= record
                if "rate" in vals:
                    last_rate = record._get_last_rates_for_companies(
                        confirmation.company_id
                    )[confirmation.company_id]
                    confirmation._record_published_rate(
                        last_rate / vals["rate"] if vals["rate"] else 0.0,
                        self.env["res.currency.rate.provider"].browse(
                            vals["provider_id"]
                        ),
                        confirmation.date,
                    )
        others = self - decided
        if not others:
            return True
        res = super(ResCurrencyRate, others).write(vals)
        others._sync_rate_confirmations()
        return res

    def _get_confirmation_company(self):
        self.ensure_one()
        return (self.company_id or self.env.company).root_id

    def _get_confirmation_date(self):
        """The day this rate is for: Odoo uses it from the day after its date."""
        self.ensure_one()
        return self.name + ONE_DAY

    def _sync_rate_confirmations(self):
        """Keep the published rate on the rate of the day still to decide.

        For today and later, when the company wants it, the rate of the day
        is created and the users who can set it get an activity.
        """
        Confirmation = self.env["res.currency.rate.confirmation"]
        today = fields.Date.context_today(self)
        for record in self:
            company = record._get_confirmation_company()
            date = record._get_confirmation_date()
            notice = date >= today and company.currency_rate_daily_notice
            confirmation = Confirmation._get_for(
                company, record.currency_id, date, create=notice
            )
            if not confirmation or confirmation.state == "confirmed":
                continue
            confirmation.write(
                {
                    "provider_rate": record.inverse_company_rate,
                    "provider_rate_date": date,
                    "provider_id": record.provider_id.id,
                }
            )
            if notice:
                confirmation._schedule_notice()

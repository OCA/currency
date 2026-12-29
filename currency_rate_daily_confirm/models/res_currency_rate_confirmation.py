# Copyright 2026 La Casa del Carpintero
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html).

from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import float_compare

# Rates are compared to 6 decimals: the precision of a typical exchange rate.
RATE_DIGITS = 6
# Odoo uses on a date the last rate dated before it: the rate used on a day is
# the one dated the day before.
ONE_DAY = timedelta(days=1)


class ResCurrencyRateConfirmation(models.Model):
    """The exchange rate of a day, as decided for a company and a currency.

    The rate is expressed as units of the company currency per unit of the
    currency (e.g. 19.25 pesos per dollar), as people read it. It keeps the
    rate the provider published, the rate used, who decided and how.
    """

    _name = "res.currency.rate.confirmation"
    _description = "Exchange Rate of the Day"
    _inherit = ("mail.thread", "mail.activity.mixin")
    _order = "date desc, currency_id, id desc"
    _check_company_auto = True

    company_id = fields.Many2one(
        comodel_name="res.company", required=True, readonly=True, index=True
    )
    currency_id = fields.Many2one(
        comodel_name="res.currency", required=True, readonly=True, index=True
    )
    company_currency_id = fields.Many2one(
        comodel_name="res.currency",
        related="company_id.currency_id",
        string="Company Currency",
    )
    date = fields.Date(required=True, readonly=True, index=True)
    provider_rate = fields.Float(
        string="Published Rate",
        digits=(16, 6),
        readonly=True,
        help="Units of the company currency per unit of the currency, as the "
        "provider published it.",
    )
    provider_rate_date = fields.Date(
        string="Published For",
        readonly=True,
        help="Day the published rate is for. It is an earlier one when "
        "nothing was published for this date, as on a holiday.",
    )
    provider_id = fields.Many2one(
        comodel_name="res.currency.rate.provider", readonly=True
    )
    rate = fields.Float(
        string="Rate of the Day",
        digits=(16, 6),
        readonly=True,
        tracking=True,
        help="Units of the company currency per unit of the currency used on "
        "this date.",
    )
    difference = fields.Float(
        digits=(16, 6),
        compute="_compute_difference",
        store=True,
        help="Rate of the day minus the published rate.",
    )
    state = fields.Selection(
        selection=[("pending", "To Decide"), ("confirmed", "Decided")],
        default="pending",
        required=True,
        readonly=True,
        tracking=True,
    )
    source = fields.Selection(
        selection=[
            ("provider", "Published Rate"),
            ("existing", "Rate Already in Odoo"),
            ("own", "Own Rate"),
        ],
        readonly=True,
        tracking=True,
    )
    origin = fields.Selection(
        selection=[
            ("notice", "Morning Activity"),
            ("document", "Before Posting a Document"),
            ("pos", "Point of Sale"),
            ("menu", "Menu"),
            ("auto", "Posted Without Asking"),
        ],
        string="Decided From",
        readonly=True,
    )
    confirmed_by_id = fields.Many2one(
        comodel_name="res.users", string="Decided By", readonly=True
    )
    confirmed_on = fields.Datetime(string="Decided On", readonly=True)

    _company_currency_date_uniq = models.Constraint(
        "UNIQUE(company_id, currency_id, date)",
        "There is already an exchange rate of the day for this company, "
        "currency and date.",
    )

    @api.depends("currency_id", "date")
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = self.env._(
                "%(currency)s on %(date)s",
                currency=rec.currency_id.name or "",
                date=rec.date or "",
            )

    @api.depends("rate", "provider_rate", "state")
    def _compute_difference(self):
        for rec in self:
            rec.difference = (
                rec.rate - rec.provider_rate
                if rec.state == "confirmed" and rec.provider_rate
                else 0.0
            )

    @api.model
    def _get_for(self, company, currency, date, create=True):
        """The rate of the day of ``company``, ``currency`` and ``date``.

        Rates live on the root company, so the record is that of the root.
        """
        company = company.root_id
        rec = self.sudo().search(
            [
                ("company_id", "=", company.id),
                ("currency_id", "=", currency.id),
                ("date", "=", date),
            ],
            limit=1,
        )
        if not rec and create:
            rec = self.sudo().create(
                {"company_id": company.id, "currency_id": currency.id, "date": date}
            )
            rec._refresh_provider_rate()
        return rec

    @api.model
    def _rate_record_date(self, date):
        """Date of the rate Odoo uses on ``date``."""
        return date - ONE_DAY

    def _refresh_provider_rate(self):
        """Take the last rate a provider published for the date."""
        Rate = self.env["res.currency.rate"].sudo()
        for rec in self:
            published = Rate.search(
                [
                    ("company_id", "=", rec.company_id.id),
                    ("currency_id", "=", rec.currency_id.id),
                    ("provider_id", "!=", False),
                    ("name", "<", rec.date),
                ],
                order="name desc",
                limit=1,
            )
            if published:
                rec.write(
                    {
                        "provider_rate": published.inverse_company_rate,
                        "provider_rate_date": published.name + ONE_DAY,
                        "provider_id": published.provider_id.id,
                    }
                )

    def _current_rate(self):
        """The rate Odoo uses today on that date."""
        self.ensure_one()
        return self.currency_id._get_conversion_rate(
            self.currency_id, self.company_currency_id, self.company_id, self.date
        )

    def _suggested_rate(self):
        self.ensure_one()
        return self.provider_rate or self._current_rate()

    def _same_rate(self, rate_a, rate_b):
        return float_compare(rate_a, rate_b, precision_digits=RATE_DIGITS) == 0

    def _check_can_decide(self, rate):
        """Who may decide: an own rate, or a change of a decided day."""
        self.ensure_one()
        user = self.env.user
        if self.state == "confirmed" and not user.has_group(
            "currency_rate_daily_confirm.group_change_rate"
        ):
            raise AccessError(
                self.env._(
                    "The exchange rate of %(date)s is already decided. Only a "
                    "user who can change a decided exchange rate can change it.",
                    date=self.date,
                )
            )
        if not self._same_rate(rate, self._suggested_rate()) and not user.has_group(
            "currency_rate_daily_confirm.group_set_rate"
        ):
            raise AccessError(
                self.env._(
                    "Only a user who can set the exchange rate of the day can "
                    "use a rate other than the suggested one."
                )
            )

    def _confirm_rate(self, rate=None, origin="menu", check=True):
        """Decide the rate of the day and put it in the rates of Odoo.

        :param rate: units of the company currency per unit of the currency;
            by default, the suggested one (the published one, if any)
        :param origin: where it was decided, see the field ``origin``
        :param check: check that the user may decide it
        :return: the rate Odoo used for that date before
        """
        self.ensure_one()
        if rate is None:
            rate = self._suggested_rate()
        if not rate or rate <= 0:
            raise UserError(self.env._("The exchange rate must be greater than zero."))
        if check:
            self._check_can_decide(rate)
        previous = self._current_rate()
        if self.provider_rate and self._same_rate(rate, self.provider_rate):
            source = "provider"
        elif not self.provider_rate and self._same_rate(rate, previous):
            source = "existing"
        else:
            source = "own"
        rec = self.sudo()
        rec._write_currency_rate(rate, source)
        rec.write(
            {
                "rate": rate,
                "state": "confirmed",
                "source": source,
                "origin": origin,
                "confirmed_by_id": self.env.uid,
                "confirmed_on": fields.Datetime.now(),
            }
        )
        rec.activity_ids.action_feedback(
            feedback=self.env._("Decided by %s.", self.env.user.name)
        )
        return previous

    def _write_currency_rate(self, rate, source):
        """Write ``rate`` as the rate of the date in Odoo."""
        self.ensure_one()
        Rate = (
            self.env["res.currency.rate"]
            .sudo()
            .with_context(currency_rate_daily_confirm=True)
        )
        last_rate = Rate._get_last_rates_for_companies(self.company_id)[self.company_id]
        # inverse_company_rate (company currency per unit) = last_rate / rate
        vals = {"rate": last_rate / rate}
        if source == "own":
            vals["provider_id"] = False
        record = Rate.search(
            [
                ("company_id", "=", self.company_id.id),
                ("currency_id", "=", self.currency_id.id),
                ("name", "=", self._rate_record_date(self.date)),
            ],
            limit=1,
        )
        if record:
            if source == "own" or not self._same_rate(
                record.inverse_company_rate, rate
            ):
                record.write(vals)
        elif source != "existing":
            if source == "provider":
                vals["provider_id"] = self.provider_id.id
            Rate.create(
                dict(
                    vals,
                    company_id=self.company_id.id,
                    currency_id=self.currency_id.id,
                    name=self._rate_record_date(self.date),
                )
            )

    def _record_published_rate(self, published_rate, provider, rate_date):
        """A provider published a rate for a day that is already decided.

        The decided rate stays: the documents of the day already use it.
        """
        for rec in self:
            rec.message_post(
                body=self.env._(
                    "%(provider)s published %(rate)s for %(date)s. The rate of "
                    "the day stays %(decided)s.",
                    provider=provider.name,
                    rate=round(published_rate, RATE_DIGITS),
                    date=rate_date,
                    decided=round(rec.rate, RATE_DIGITS),
                )
            )

    def _schedule_notice(self):
        """Ask the users who can set the rate to decide it."""
        group = self.env.ref("currency_rate_daily_confirm.group_set_rate")
        for rec in self:
            if rec.state != "pending" or not rec.company_id.currency_rate_daily_notice:
                continue
            users = group.all_user_ids.filtered(
                lambda u, company=rec.company_id: (
                    not u.share and company in u.company_ids
                )
            )
            for user in users - rec.activity_ids.user_id:
                rec.activity_schedule(
                    "currency_rate_daily_confirm.mail_activity_type_rate_of_the_day",
                    date_deadline=rec.date,
                    user_id=user.id,
                    summary=self.env._(
                        "Exchange rate of %(currency)s on %(date)s",
                        currency=rec.currency_id.name,
                        date=rec.date,
                    ),
                )

    def action_decide(self):
        """Open the window to decide this rate of the day."""
        self.ensure_one()
        return self.env["res.currency.rate.confirm.wizard"]._action_open(
            self.company_id, self.currency_id, self.date, origin="notice"
        )

    @api.model
    def action_decide_today(self):
        """Open the window to decide the rate of today (the menu)."""
        company = self.env.company.root_id
        currency = self.env["res.currency.rate.provider"].search(
            [("company_id", "=", company.id), ("active", "=", True)], limit=1
        ).currency_ids[:1] or self.env["res.currency"].search(
            [("id", "!=", company.currency_id.id)], limit=1
        )
        if not currency:
            raise UserError(self.env._("There is no other active currency."))
        return self.env["res.currency.rate.confirm.wizard"]._action_open(
            company, currency, fields.Date.context_today(self), origin="menu"
        )

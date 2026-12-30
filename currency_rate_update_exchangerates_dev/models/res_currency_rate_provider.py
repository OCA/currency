# Copyright 2026 Lavrox
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html).

import logging
import re
from datetime import date, timedelta

import requests

from odoo import api, fields, models, tools
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

# The API refuses a date range longer than 366 days, or more than 10 currencies,
# for a time series. One such call counts as one request on the plan.
_MAX_DAYS = 366
_MAX_SYMBOLS = 10
# The first day with rates. An earlier start date is an error from the API.
_FIRST_DAY = date(1980, 1, 1)
# A stuck call is cut off. The list of currencies is read whenever a provider
# form or list is opened, so it gets a shorter limit than a long time series.
_TIMEOUT = 30
_TIMEOUT_ASSETS = 10
# A scheduled update asks again for the last days. The API returns a day as soon
# as one currency has a value for it, and a rate of the current day can still be
# revised, so a later run completes and corrects them (Odoo overwrites the rate
# of a day it already has).
_RECHECK_DAYS = 7
# The most places the API gives (the default is 6, which would leave a rate such
# as 0.000038 with two significant digits).
_DECIMAL_PLACES = 18


class ResCurrencyRateProvider(models.Model):
    _inherit = "res.currency.rate.provider"
    _exchangerates_dev_url = "https://api.exchangerates.dev"
    # Accountants can read providers but not change them. Without this, posting
    # the reason of a failed update in the chatter would fail with a security
    # error for them, and the reason would be lost.
    _mail_post_access = "read"

    service = fields.Selection(
        selection_add=[("exchangerates_dev", "exchangerates.dev")],
        ondelete={"exchangerates_dev": "set default"},
    )
    # Only administrators can read it. Accountants can still run an update:
    # the key is read with sudo() when the request is sent.
    exchangerates_dev_api_key = fields.Char(
        string="exchangerates.dev API Key",
        groups="base.group_system",
        copy=False,
        help="Your exchangerates.dev API key. A free key is enough to try the "
        "module. Every successful call counts as one request on your plan.",
    )

    @api.depends("exchangerates_dev_api_key")
    def _compute_available_currency_ids(self):
        # Entering the key makes the list of currencies available.
        return super()._compute_available_currency_ids()

    def _get_supported_currencies(self):
        self.ensure_one()
        if self.service != "exchangerates_dev":
            return super()._get_supported_currencies()
        return self._get_supported_currencies_exchangerates_dev()

    def _get_supported_currencies_exchangerates_dev(self):
        """Return the codes of the currencies exchangerates.dev has rates for."""
        if not (self.sudo().exchangerates_dev_api_key or "").strip():
            # Nothing to ask yet: the list is filled once the key is entered.
            return []
        try:
            return list(self._fetch_supported_currencies_exchangerates_dev())
        except UserError:
            # Without a valid key the list is empty. It is not cached, so it is
            # asked for again once the key is entered.
            _logger.warning(
                "Couldn't fetch supported currencies from exchangerates.dev"
            )
            return []

    @tools.ormcache()
    def _fetch_supported_currencies_exchangerates_dev(self):
        data = self._request_data_exchangerates_dev(
            "/v1/rates/assets", {"status": "active"}, timeout=_TIMEOUT_ASSETS
        )
        if not data:
            raise UserError(
                self.env._("exchangerates.dev sent an empty currency list.")
            )
        return tuple(sorted(data))

    def _obtain_rates(self, base_currency, currencies, date_from, date_to):
        self.ensure_one()
        if self.service != "exchangerates_dev":
            return super()._obtain_rates(base_currency, currencies, date_from, date_to)
        return self._get_rates_exchangerates_dev(
            base_currency, currencies, date_from, date_to
        )

    def _get_rates_exchangerates_dev(
        self, base_currency, currencies, date_from, date_to
    ):
        """Get exchange rates from exchangerates.dev.

        One value per day on which exchangerates.dev has a daily rate for the
        currency. Days without one (for most currencies the weekends and public
        holidays) are left out, as for the other providers, and the rate of the
        day before stays valid in Odoo.
        """
        codes = sorted({code for code in currencies if code != base_currency})
        today = fields.Date.today()
        start = date_from
        end = date_to
        if self.env.context.get("scheduled"):
            # The window of a scheduled run ends on the next run date, which for
            # a schedule of several days can be a weekend with no rate at all.
            # Ask up to today instead; Odoo keeps only the newest day if the
            # schedule says so.
            end = today
            start = date_from - timedelta(days=_RECHECK_DAYS)
        if start > today:
            # The dates in the wizard follow the user's time zone, the API's
            # days are UTC: a user ahead of UTC can ask for "tomorrow".
            if (start - today).days > 1:
                raise UserError(
                    self.env._(
                        "exchangerates.dev has no rates after today (%(today)s).",
                        today=today,
                    )
                )
            start = today
        start = max(start, _FIRST_DAY)
        end = min(end, today)
        if not codes or start > end:
            return {}
        result = {}
        for chunk_start, chunk_end in self._exchangerates_dev_date_chunks(start, end):
            for index in range(0, len(codes), _MAX_SYMBOLS):
                data = self._request_data_exchangerates_dev(
                    f"/v1/rates/timeseries/{base_currency}",
                    {
                        "symbols": ",".join(codes[index : index + _MAX_SYMBOLS]),
                        "start_date": chunk_start.isoformat(),
                        "end_date": chunk_end.isoformat(),
                        "decimal_places": _DECIMAL_PLACES,
                    },
                )
                for day, rates in (data.get("rates") or {}).items():
                    # A rate that rounds to zero cannot be inverted by Odoo.
                    usable = {
                        code: rate
                        for code, rate in rates.items()
                        if isinstance(rate, int | float) and rate > 0
                    }
                    result.setdefault(date.fromisoformat(day), {}).update(usable)
        if self.env.context.get("scheduled") and not self.daily:
            result = self._exchangerates_dev_keep_complete_days(result, codes)
        return result

    @api.model
    def _exchangerates_dev_keep_complete_days(self, result, codes):
        """Drop the newest days that lack some of the currencies.

        A schedule of several days keeps only the newest day. If that day has a
        value for one currency only (a weekend, or the start of the day), the
        others would be lost for the whole period.
        """
        complete = [day for day, rates in result.items() if set(codes) <= set(rates)]
        if not complete:
            return result
        newest_complete = max(complete)
        return {day: rates for day, rates in result.items() if day <= newest_complete}

    @api.model
    def _exchangerates_dev_date_chunks(self, start, end):
        """Split [start, end] into ranges the API accepts in one call."""
        chunk_start = start
        while chunk_start <= end:
            chunk_end = min(chunk_start + timedelta(days=_MAX_DAYS - 1), end)
            yield chunk_start, chunk_end
            chunk_start = chunk_end + timedelta(days=1)

    def _exchangerates_dev_key(self):
        self.ensure_one()
        key = (self.sudo().exchangerates_dev_api_key or "").strip()
        if not key:
            raise UserError(
                self.env._(
                    "Enter your exchangerates.dev API key on the provider "
                    "'%(name)s' to get rates.",
                    name=self.display_name,
                )
            )
        # A key with a space or a line break would fail in the HTTP layer with a
        # message that could repeat it.
        if not re.fullmatch(r"[\x21-\x7e]+", key):
            raise UserError(
                self.env._(
                    "The exchangerates.dev API key has spaces, line breaks or "
                    "other stray characters. Paste it again."
                )
            )
        return key

    def _request_data_exchangerates_dev(self, path, params, timeout=_TIMEOUT):
        """Return the ``data`` of a successful reply, or raise a UserError."""
        key = self._exchangerates_dev_key()
        try:
            response = requests.get(
                f"{self._exchangerates_dev_url}{path}",
                params=params,
                headers={"X-API-Key": key, "Accept": "application/json"},
                timeout=timeout,
                # The key is a header, which a redirect would forward.
                allow_redirects=False,
            )
        except requests.RequestException as error:
            raise UserError(
                self.env._("Couldn't reach exchangerates.dev. Please try again later.")
            ) from error
        try:
            body = response.json()
        except ValueError:
            body = None
        if response.status_code != 200 or not isinstance(body, dict):
            raise UserError(self._exchangerates_dev_error_message(response, body))
        if body.get("success") is not True or not isinstance(body.get("data"), dict):
            raise UserError(self._exchangerates_dev_error_message(response, body))
        return body["data"]

    def _exchangerates_dev_error_message(self, response, body):
        status = response.status_code
        error = body.get("error") if isinstance(body, dict) else None
        error = error if isinstance(error, dict) else {}
        message = error.get("message")
        if status == 401:
            return self.env._(
                "exchangerates.dev did not accept the API key. Check the key on "
                "the provider."
            )
        if status == 429:
            if "daily" in str(message or "").lower():
                return self.env._(
                    "The daily request quota of the exchangerates.dev plan is used up."
                )
            return self.env._(
                "exchangerates.dev received too many requests. Try again in a minute."
            )
        if message and isinstance(message, str):
            return self.env._("exchangerates.dev: %(message)s", message=message)
        return self.env._(
            "exchangerates.dev answered with HTTP %(status)s.", status=status
        )

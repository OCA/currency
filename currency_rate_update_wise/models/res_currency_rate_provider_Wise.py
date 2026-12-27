# Copyright 2019 Brainbean Apps (https://brainbeanapps.com)
# Copyright 2020 CorporateHub (https://corporatehub.eu)
# Copyright 2026 Altixia (https://altixia.com)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html).

import itertools
from collections import defaultdict
from datetime import timedelta

import dateutil.parser
import requests

from odoo import _, fields, models
from odoo.exceptions import UserError

WISE_API_URL = "https://api.wise.com/v1/rates"
# Network timeout (connect, read) in seconds: a scheduled cron must never hang
# indefinitely on an unresponsive endpoint.
TIMEOUT = (10, 30)


class ResCurrencyRateProviderWise(models.Model):
    _inherit = "res.currency.rate.provider"

    service = fields.Selection(
        selection_add=[("Wise", "Wise.com")],
        ondelete={"Wise": "set default"},
    )

    def _get_supported_currencies(self):
        self.ensure_one()
        if self.service != "Wise":
            return super()._get_supported_currencies()  # pragma: no cover

        data = self._wise_provider_retrieve(WISE_API_URL)
        self._wise_check_error(data)

        return list(
            set(
                itertools.chain.from_iterable(
                    [entry["source"], entry["target"]] for entry in data
                )
            )
        )

    def _obtain_rates(self, base_currency, currencies, date_from, date_to):
        self.ensure_one()
        if self.service != "Wise":
            return super()._obtain_rates(
                base_currency, currencies, date_from, date_to
            )  # pragma: no cover

        content = defaultdict(dict)

        # NOTE: Step in 10 days is selected to reduce memory impact
        step = timedelta(days=10)
        for currency in currencies:
            since = date_from
            until = since + step
            while since <= date_to:
                # Wise answers HTTP 400 when "from" equals "to". That is
                # exactly the shape of a scheduled run once the rates are up
                # to date: the provider then asks for the single missing day.
                # Widening the window by one day is enough — the endpoint only
                # ever returns the days it actually has, so no spurious rate
                # is created.
                window_end = max(min(until, date_to), since + timedelta(days=1))
                params = {
                    "source": base_currency,
                    "target": currency,
                    "from": str(since),
                    "to": str(window_end),
                    "group": "day",
                }
                data = self._wise_provider_retrieve(WISE_API_URL, params)
                self._wise_check_error(data)
                for entry in data:
                    date = dateutil.parser.parse(entry["time"]).date()
                    date_content = content[date.isoformat()]
                    date_content[currency] = entry["rate"]

                since += step
                until += step

        return content

    def _wise_check_error(self, data):
        """Raise a clear error if the API returned an error payload."""
        if isinstance(data, dict) and data.get("error"):
            raise UserError(data.get("error_description") or _("Unknown error"))

    def _wise_provider_retrieve(self, url, params=None):
        self.ensure_one()
        if not self.company_id.wise_api_key:
            raise UserError(_("No Wise.com credentials specified!"))

        try:
            response = requests.get(
                url,
                params=params,
                headers={"Authorization": f"Bearer {self.company_id.wise_api_key}"},
                timeout=TIMEOUT,
            )
            response.raise_for_status()
            return response.json()
        except requests.exceptions.HTTPError:
            raise
        except requests.exceptions.RequestException as e:
            raise UserError(_("Could not reach Wise.com: %s") % e) from e
        except ValueError as e:  # invalid JSON
            raise UserError(_("Unexpected (non-JSON) response from Wise.com")) from e

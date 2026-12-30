# Copyright 2026 Lavrox
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html).

from datetime import date
from unittest import mock

import requests
from freezegun import freeze_time

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.fields import Command
from odoo.tests import new_test_user
from odoo.tools import mute_logger

from odoo.addons.base.tests.common import BaseCommon

_MODULE = "odoo.addons.currency_rate_update_exchangerates_dev.models"
_REQUESTS_GET = f"{_MODULE}.res_currency_rate_provider.requests.get"
_URL = "https://api.exchangerates.dev"
# Not a real key: only used to check where the key goes (and where it never goes).
_KEY = "test-key-0123456789abcdef"

ASSETS_PAYLOAD = {
    "EUR": {"code": "EUR", "type": "fiat", "status": "active"},
    "JOD": {"code": "JOD", "type": "fiat", "status": "active"},
    "USD": {"code": "USD", "type": "fiat", "status": "active"},
}


class FakeResponse:
    """Minimal stand-in for ``requests.Response``."""

    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def json(self):
        if self._payload is None:
            raise ValueError("no JSON")
        return self._payload


def ok(data):
    return FakeResponse({"success": True, "data": data})


def series(rates, base="EUR", start="2026-10-15", end="2026-10-19"):
    return ok({"base": base, "start_date": start, "end_date": end, "rates": rates})


def failure(status, code, message):
    return FakeResponse(
        {"success": False, "error": {"code": code, "message": message}}, status
    )


class TestResCurrencyRateProviderExchangeratesDev(BaseCommon):
    """Only the HTTP call to api.exchangerates.dev is mocked; the rest of the
    flow (provider record, update wizard, rate creation) is the real one."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.eur_currency = cls.env.ref("base.EUR")
        cls.usd_currency = cls.env.ref("base.USD")
        cls.jod_currency = cls.env.ref("base.JOD")
        cls.company = cls.env["res.company"].create(
            {"name": "Test company", "currency_id": cls.eur_currency.id}
        )
        cls.env.user.company_ids += cls.company
        cls.env.company = cls.company
        cls.provider = cls.env["res.currency.rate.provider"].create(
            {
                "service": "exchangerates_dev",
                "exchangerates_dev_api_key": _KEY,
                "currency_ids": [Command.set([cls.usd_currency.id])],
            }
        )

    def setUp(self):
        super().setUp()
        # ``_fetch_supported_currencies_exchangerates_dev`` is ormcached
        self.env.registry.clear_cache()
        self.addCleanup(self.env.registry.clear_cache)

    def _mock_get(self, rates_reply=None, assets_reply=None):
        """Dispatch the mocked HTTP GET. ``rates_reply`` may be a response, a list
        of responses (one per call) or a function of the call parameters."""
        self.requests = []
        replies = list(rates_reply) if isinstance(rates_reply, list) else None

        def _side_effect(url, params=None, headers=None, timeout=None, **kwargs):
            self.requests.append(
                {
                    "url": url,
                    "params": params or {},
                    "headers": headers or {},
                    "timeout": timeout,
                    "kwargs": kwargs,
                }
            )
            if url.endswith("/v1/rates/assets"):
                return assets_reply or ok(ASSETS_PAYLOAD)
            if replies is not None:
                return replies.pop(0)
            if callable(rates_reply):
                return rates_reply(params)
            return rates_reply

        return mock.patch(_REQUESTS_GET, side_effect=_side_effect)

    def _run_wizard(self, vals=None):
        wizard = (
            self.env["res.currency.rate.update.wizard"]
            .with_context(default_provider_ids=[Command.set([self.provider.id])])
            .create(vals or {})
        )
        wizard.action_update()
        return wizard

    # --- supported currencies ----------------------------------------------

    def test_supported_currencies(self):
        with self._mock_get():
            currencies = self.provider._get_supported_currencies()
        self.assertEqual(currencies, ["EUR", "JOD", "USD"])
        # The endpoint is the active currencies one, asked once and then cached
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(self.requests[0]["url"], f"{_URL}/v1/rates/assets")
        self.assertEqual(self.requests[0]["params"], {"status": "active"})
        with self._mock_get():
            self.provider._get_supported_currencies()
        self.assertFalse(self.requests, "the cached value was not reused")

    def test_available_currencies_are_computed_from_the_service(self):
        self.jod_currency.active = True
        with self._mock_get():
            self.provider.invalidate_recordset()
            available = self.provider.available_currency_ids
        self.assertIn(self.usd_currency, available)
        self.assertIn(self.jod_currency, available)

    def test_available_currencies_follow_the_key(self):
        """Without a key the list is empty; once the key is entered it is filled."""
        other = self.env["res.company"].create(
            {"name": "Other company", "currency_id": self.eur_currency.id}
        )
        provider = self.env["res.currency.rate.provider"].create(
            {"service": "exchangerates_dev", "company_id": other.id}
        )
        with self._mock_get():
            self.assertFalse(provider.available_currency_ids)
            self.assertFalse(self.requests, "a request was sent without a key")
            provider.exchangerates_dev_api_key = _KEY
            self.assertIn(self.usd_currency, provider.available_currency_ids)

    def test_supported_currencies_other_service_untouched(self):
        """A provider of another service must not reach exchangerates.dev."""
        ecb_provider = self.env["res.currency.rate.provider"].create(
            {"service": "ECB", "currency_ids": [Command.set([self.usd_currency.id])]}
        )
        with self._mock_get():
            ecb_provider._get_supported_currencies()
        self.assertFalse(self.requests)

    @mute_logger(
        "odoo.addons.currency_rate_update_exchangerates_dev.models"
        ".res_currency_rate_provider"
    )
    def test_supported_currencies_error_is_logged_not_cached(self):
        with self._mock_get(assets_reply=failure(503, "unavailable", "Down")):
            self.assertEqual(self.provider._get_supported_currencies(), [])
        with self._mock_get():
            self.assertEqual(
                self.provider._get_supported_currencies(), ["EUR", "JOD", "USD"]
            )
        self.assertEqual(len(self.requests), 1, "the failure was cached")

    # --- the request --------------------------------------------------------

    @freeze_time("2026-10-19")
    def test_key_goes_in_the_header_only(self):
        reply = series({"2026-10-19": {"USD": 1.0865}})
        with self._mock_get(reply):
            self.provider._obtain_rates(
                "EUR", ["USD"], date(2026, 10, 19), date(2026, 10, 19)
            )
        call = self.requests[-1]
        self.assertEqual(call["headers"]["X-API-Key"], _KEY)
        self.assertNotIn(_KEY, call["url"])
        self.assertNotIn(_KEY, str(call["params"]))
        self.assertIs(call["kwargs"].get("allow_redirects"), False)
        self.assertTrue(call["timeout"])

    @freeze_time("2026-10-19")
    @mute_logger("odoo.models.unlink")
    def test_wizard_single_date(self):
        self.usd_currency.rate_ids.unlink()
        reply = series({"2026-10-19": {"USD": 1.086512345678}}, end="2026-10-19")
        with self._mock_get(reply):
            self._run_wizard()
        self.assertEqual(len(self.usd_currency.rate_ids), 1)
        self.assertEqual(
            self.usd_currency.rate_ids.name, fields.Date.from_string("2026-10-19")
        )
        self.assertAlmostEqual(
            self.usd_currency.rate_ids.rate, 1.086512345678, places=9
        )
        call = self.requests[-1]
        self.assertEqual(call["url"], f"{_URL}/v1/rates/timeseries/EUR")
        self.assertEqual(call["params"]["symbols"], "USD")
        self.assertEqual(call["params"]["start_date"], "2026-10-19")
        self.assertEqual(call["params"]["end_date"], "2026-10-19")
        self.assertEqual(call["params"]["decimal_places"], 18)

    @freeze_time("2026-10-19")
    @mute_logger("odoo.models.unlink")
    def test_wizard_date_range_skips_days_without_a_rate(self):
        """A weekend has no daily rate: nothing is stored for it."""
        self.jod_currency.active = True
        self.jod_currency.rate_ids.unlink()
        self.provider.write({"currency_ids": [Command.set([self.jod_currency.id])]})
        reply = series(
            {"2026-10-15": {"JOD": 0.8213}, "2026-10-16": {"JOD": 0.8230}},
            start="2026-10-15",
            end="2026-10-18",
        )
        with self._mock_get(reply):
            self._run_wizard({"date_from": "2026-10-15", "date_to": "2026-10-18"})
        rate_dates = self.jod_currency.rate_ids.mapped("name")
        self.assertEqual(sorted(rate_dates), [date(2026, 10, 15), date(2026, 10, 16)])
        self.assertEqual(len(self.requests), 1)

    @freeze_time("2026-10-19")
    @mute_logger("odoo.models.unlink")
    def test_wizard_company_currency_as_base(self):
        """The company currency is the base sent to the API, not a fixed EUR."""
        self.company.currency_id = self.usd_currency
        self.jod_currency.active = True
        self.jod_currency.rate_ids.unlink()
        self.provider.write({"currency_ids": [Command.set([self.jod_currency.id])]})
        reply = series({"2026-10-19": {"JOD": 0.7090}}, base="USD")
        with self._mock_get(reply):
            self._run_wizard()
        self.assertTrue(self.requests[-1]["url"].endswith("/v1/rates/timeseries/USD"))
        self.assertEqual(len(self.jod_currency.rate_ids), 1)

    @freeze_time("2026-10-19")
    def test_long_range_is_split_in_calls_of_366_days(self):
        replies = [series({}), series({}), series({})]
        with self._mock_get(replies):
            self.provider._obtain_rates(
                "EUR", ["USD"], date(2024, 1, 1), date(2026, 10, 19)
            )
        ranges = [
            (c["params"]["start_date"], c["params"]["end_date"]) for c in self.requests
        ]
        # Each call covers 366 days (2024 has 366, so the next one starts on 2025-01-01)
        self.assertEqual(
            ranges,
            [
                ("2024-01-01", "2024-12-31"),
                ("2025-01-01", "2026-01-01"),
                ("2026-01-02", "2026-10-19"),
            ],
        )

    @freeze_time("2026-10-19")
    def test_more_than_ten_currencies_are_split_and_merged(self):
        codes = [f"AA{chr(65 + i)}" for i in range(12)]

        def reply(params):
            day = {code: 1.5 for code in params["symbols"].split(",")}
            return series({"2026-10-19": day})

        with self._mock_get(reply):
            result = self.provider._obtain_rates(
                "EUR", codes, date(2026, 10, 19), date(2026, 10, 19)
            )
        self.assertEqual(len(self.requests), 2)
        self.assertEqual(len(self.requests[0]["params"]["symbols"].split(",")), 10)
        self.assertEqual(len(self.requests[1]["params"]["symbols"].split(",")), 2)
        self.assertEqual(sorted(result[date(2026, 10, 19)]), sorted(codes))

    @freeze_time("2026-10-19")
    def test_dates_outside_the_available_period_are_clamped(self):
        with self._mock_get(series({})):
            self.provider._obtain_rates(
                "EUR", ["USD"], date(1970, 1, 1), date(2026, 12, 31)
            )
        # 1980-01-01 to 2026-10-19 is 17,094 days: 47 calls of 366 days at most
        self.assertEqual(self.requests[0]["params"]["start_date"], "1980-01-01")
        self.assertEqual(self.requests[-1]["params"]["end_date"], "2026-10-19")
        self.assertEqual(len(self.requests), 47)

    def test_rates_only_base_currency_requested(self):
        """Nothing is asked to the API when only the base currency is given."""
        with self._mock_get(series({})):
            result = self.provider._obtain_rates(
                "EUR", ["EUR"], date(2026, 10, 19), date(2026, 10, 19)
            )
        self.assertEqual(result, {})
        self.assertFalse(self.requests)

    def _schedule(self, **vals):
        self.company.currency_rates_autoupdate = True
        self.provider.write(vals)

    @freeze_time("2026-10-19 02:00:00")
    @mute_logger("odoo.models.unlink")
    def test_daily_scheduled_update_stores_every_day_and_rechecks_last_week(self):
        self.usd_currency.rate_ids.unlink()
        self._schedule(
            interval_type="days",
            interval_number=1,
            next_run="2026-10-19",
            last_successful_run="2026-10-18",
        )
        reply = series({"2026-10-16": {"USD": 1.0850}, "2026-10-19": {"USD": 1.0865}})
        with self._mock_get(reply):
            self.env["res.currency.rate.provider"]._scheduled_update()
        call = self.requests[-1]["params"]
        # From 19 Oct (the day after the last run) minus 7 days, up to today
        self.assertEqual(call["start_date"], "2026-10-12")
        self.assertEqual(call["end_date"], "2026-10-19")
        self.assertEqual(
            sorted(self.usd_currency.rate_ids.mapped("name")),
            [date(2026, 10, 16), date(2026, 10, 19)],
        )
        self.assertEqual(self.provider.last_successful_run, date(2026, 10, 19))

    @freeze_time("2026-10-19 02:00:00")
    @mute_logger("odoo.models.unlink")
    def test_currency_missing_on_the_newest_day_is_filled_by_the_next_run(self):
        """The API gives a day as soon as one currency has a value for it."""
        self.jod_currency.active = True
        self.jod_currency.rate_ids.unlink()
        self.usd_currency.rate_ids.unlink()
        self.provider.write(
            {
                "currency_ids": [
                    Command.set([self.usd_currency.id, self.jod_currency.id])
                ]
            }
        )
        self._schedule(interval_type="days", interval_number=1, next_run="2026-10-19")
        # First run: only JOD has a value for the 19th
        first = series({"2026-10-19": {"JOD": 0.82}})
        with self._mock_get(first):
            self.env["res.currency.rate.provider"]._scheduled_update()
        self.assertFalse(self.usd_currency.rate_ids)
        self.assertEqual(self.provider.last_successful_run, date(2026, 10, 19))
        # The next day the run goes back over the last week: USD is stored too
        with freeze_time("2026-10-20 02:00:00"):
            second = series(
                {
                    "2026-10-19": {"JOD": 0.8201, "USD": 1.0865},
                    "2026-10-20": {"JOD": 0.8205, "USD": 1.0870},
                }
            )
            with self._mock_get(second):
                self.env["res.currency.rate.provider"]._scheduled_update()
        self.assertEqual(
            sorted(self.usd_currency.rate_ids.mapped("name")),
            [date(2026, 10, 19), date(2026, 10, 20)],
        )
        # The provisional value of the 19th was corrected, not duplicated
        jod_19 = self.jod_currency.rate_ids.filtered(
            lambda r: r.name == date(2026, 10, 19)
        )
        self.assertEqual(len(jod_19), 1)
        self.assertAlmostEqual(jod_19.rate, 0.8201)

    @freeze_time("2026-10-18 02:00:00")
    @mute_logger("odoo.models.unlink")
    def test_schedule_of_several_days_is_not_stuck_on_a_weekend(self):
        """The window of the base module ends on ``next_run``, which can be a Sunday."""
        self.usd_currency.rate_ids.unlink()
        self._schedule(
            interval_type="days",
            interval_number=2,
            next_run="2026-10-18",
            last_successful_run="2026-10-16",
        )
        reply = series({"2026-10-16": {"USD": 1.0850}, "2026-10-17": {}})
        with self._mock_get(reply):
            self.env["res.currency.rate.provider"]._scheduled_update()
        call = self.requests[-1]["params"]
        self.assertEqual(call["end_date"], "2026-10-18")
        self.assertEqual(call["start_date"], "2026-10-10")
        self.assertEqual(self.provider.last_successful_run, date(2026, 10, 16))

    @freeze_time("2026-10-19 02:00:00")
    @mute_logger("odoo.models.unlink")
    def test_weekly_schedule_keeps_the_newest_day_with_all_currencies(self):
        """A Sunday with a value for one currency only must not hide the others."""
        self.jod_currency.active = True
        self.jod_currency.rate_ids.unlink()
        self.usd_currency.rate_ids.unlink()
        self.provider.write(
            {
                "currency_ids": [
                    Command.set([self.usd_currency.id, self.jod_currency.id])
                ]
            }
        )
        self._schedule(
            interval_type="weeks",
            interval_number=1,
            next_run="2026-10-19",
            last_successful_run="2026-10-12",
        )
        reply = series(
            {
                "2026-10-16": {"JOD": 0.82, "USD": 1.08},
                "2026-10-18": {"JOD": 0.83},
            }
        )
        with self._mock_get(reply):
            self.env["res.currency.rate.provider"]._scheduled_update()
        # Only the newest complete day is kept by the base module for a weekly run
        self.assertEqual(self.usd_currency.rate_ids.name, date(2026, 10, 16))
        self.assertEqual(self.jod_currency.rate_ids.name, date(2026, 10, 16))

    @freeze_time("2026-10-19 23:30:00")
    def test_user_ahead_of_utc_asking_for_tomorrow_gets_today(self):
        with self._mock_get(series({"2026-10-19": {"USD": 1.08}})):
            result = self.provider._obtain_rates(
                "EUR", ["USD"], date(2026, 10, 20), date(2026, 10, 20)
            )
        self.assertEqual(result, {date(2026, 10, 19): {"USD": 1.08}})
        self.assertEqual(self.requests[-1]["params"]["start_date"], "2026-10-19")

    @freeze_time("2026-10-19")
    def test_dates_after_tomorrow_are_an_error_not_silence(self):
        with self._mock_get(series({})), self.assertRaises(UserError) as caught:
            self.provider._obtain_rates(
                "EUR", ["USD"], date(2026, 10, 25), date(2026, 10, 26)
            )
        self.assertIn("no rates after today", str(caught.exception))
        self.assertFalse(self.requests)

    @freeze_time("2026-10-19")
    def test_rates_of_different_chunks_are_merged(self):
        # 11 codes (2 symbol chunks) over 366+ days (2 date chunks) -> 4 calls
        codes = ["USD", "JOD"] + [f"AA{chr(65 + i)}" for i in range(9)]
        replies = [
            series({"2025-12-30": {"USD": 1.1}}),
            series({"2025-12-30": {"JOD": 0.7}}),
            series({"2026-10-19": {"USD": 1.2}}),
            series({}),
        ]
        with self._mock_get(replies):
            result = self.provider._obtain_rates(
                "EUR", codes, date(2025, 10, 18), date(2026, 10, 19)
            )
        self.assertEqual(len(self.requests), 4)
        self.assertEqual(result[date(2025, 12, 30)], {"USD": 1.1, "JOD": 0.7})
        self.assertEqual(result[date(2026, 10, 19)], {"USD": 1.2})

    @freeze_time("2026-10-19")
    def test_a_rate_that_rounds_to_zero_is_left_out(self):
        reply = series({"2026-10-19": {"USD": 0, "JOD": 0.8}})
        with self._mock_get(reply):
            result = self.provider._obtain_rates(
                "EUR", ["USD", "JOD"], date(2026, 10, 19), date(2026, 10, 19)
            )
        self.assertEqual(result, {date(2026, 10, 19): {"JOD": 0.8}})

    def test_reply_without_a_data_object_is_an_error(self):
        for data in (None, [], "x"):
            reply = FakeResponse({"success": True, "data": data})
            with self._mock_get(reply), self.assertRaises(UserError):
                self._obtain()

    @mute_logger(
        "odoo.addons.currency_rate_update_exchangerates_dev.models"
        ".res_currency_rate_provider"
    )
    def test_assets_reply_without_data_gives_an_empty_list_not_a_crash(self):
        for reply in (
            FakeResponse({"success": True, "data": None}),
            FakeResponse({"success": True, "data": {}}),
        ):
            self.env.registry.clear_cache()
            with self._mock_get(assets_reply=reply):
                self.assertEqual(self.provider._get_supported_currencies(), [])

    def test_assets_call_has_a_short_timeout(self):
        with self._mock_get():
            self.provider._get_supported_currencies()
        self.assertEqual(self.requests[0]["timeout"], 10)

    # --- an accountant, through the real wizard --------------------------------

    def _accountant(self):
        return new_test_user(
            self.env,
            login="xr_wizard_accountant",
            groups="account.group_account_manager",
            company_ids=[Command.set(self.company.ids)],
            company_id=self.company.id,
        )

    @freeze_time("2026-10-19")
    @mute_logger("odoo.models.unlink")
    def test_accountant_runs_the_wizard(self):
        self.usd_currency.rate_ids.unlink()
        wizard = (
            self.env["res.currency.rate.update.wizard"]
            .with_user(self._accountant())
            .with_context(default_provider_ids=[Command.set([self.provider.id])])
            .create({})
        )
        with self._mock_get(series({"2026-10-19": {"USD": 1.0865}})):
            wizard.action_update()
        self.assertEqual(self.usd_currency.rate_ids.name, date(2026, 10, 19))
        self.assertEqual(self.requests[-1]["headers"]["X-API-Key"], _KEY)

    @freeze_time("2026-10-19")
    def test_accountant_sees_the_reason_when_the_update_fails(self):
        wizard = (
            self.env["res.currency.rate.update.wizard"]
            .with_user(self._accountant())
            .with_context(default_provider_ids=[Command.set([self.provider.id])])
            .create({})
        )
        reply = failure(401, "invalid_api_key", "API key is invalid or revoked")
        with (
            self._mock_get(reply),
            mute_logger(
                "odoo.addons.currency_rate_update.models.res_currency_rate_provider"
            ),
        ):
            wizard.action_update()
        body = " ".join(self.provider.message_ids.mapped("body"))
        self.assertIn("did not accept the API key", body)

    # --- the key -------------------------------------------------------------

    def test_missing_key_is_an_error_without_a_request(self):
        self.provider.exchangerates_dev_api_key = False
        with self._mock_get(series({})), self.assertRaises(UserError) as caught:
            self.provider._obtain_rates(
                "EUR", ["USD"], date(2026, 10, 19), date(2026, 10, 19)
            )
        self.assertIn("API key", str(caught.exception))
        self.assertFalse(self.requests)

    def test_key_with_stray_characters_is_refused_without_repeating_it(self):
        self.provider.exchangerates_dev_api_key = "secret-part\nsecond line"
        with self._mock_get(series({})), self.assertRaises(UserError) as caught:
            self.provider._obtain_rates(
                "EUR", ["USD"], date(2026, 10, 19), date(2026, 10, 19)
            )
        self.assertNotIn("secret-part", str(caught.exception))
        self.assertFalse(self.requests)

    def test_key_is_trimmed(self):
        self.provider.exchangerates_dev_api_key = f"  {_KEY}\n"
        with self._mock_get(series({})):
            self.provider._obtain_rates(
                "EUR", ["USD"], date(2026, 10, 15), date(2026, 10, 15)
            )
        self.assertEqual(self.requests[-1]["headers"]["X-API-Key"], _KEY)

    def test_accountants_can_update_but_not_read_the_key(self):
        accountant = new_test_user(
            self.env,
            login="xr_accountant",
            groups="account.group_account_manager",
            company_ids=[Command.set(self.company.ids)],
            company_id=self.company.id,
        )
        provider = self.provider.with_user(accountant)
        with self.assertRaises(AccessError):
            provider.read(["exchangerates_dev_api_key"])
        with self._mock_get(series({"2026-10-15": {"USD": 1.08}})):
            result = provider._obtain_rates(
                "EUR", ["USD"], date(2026, 10, 15), date(2026, 10, 15)
            )
        self.assertEqual(result, {date(2026, 10, 15): {"USD": 1.08}})
        self.assertEqual(self.requests[-1]["headers"]["X-API-Key"], _KEY)

    # --- errors ----------------------------------------------------------------

    def _obtain(self):
        return self.provider._obtain_rates(
            "EUR", ["USD"], date(2026, 10, 15), date(2026, 10, 15)
        )

    def test_rejected_key_message(self):
        reply = failure(401, "invalid_api_key", "API key is invalid or revoked")
        with self._mock_get(reply), self.assertRaises(UserError) as caught:
            self._obtain()
        self.assertIn("did not accept the API key", str(caught.exception))
        self.assertNotIn(_KEY, str(caught.exception))

    def test_rate_limit_messages(self):
        reply = failure(429, "rate_limit_exceeded", "Burst rate limit exceeded")
        with self._mock_get(reply), self.assertRaises(UserError) as caught:
            self._obtain()
        self.assertIn("Try again in a minute", str(caught.exception))
        reply = failure(429, "rate_limit_exceeded", "Daily request limit exceeded")
        with self._mock_get(reply), self.assertRaises(UserError) as caught:
            self._obtain()
        self.assertIn("daily request quota", str(caught.exception))

    def test_message_of_the_api_is_shown_for_other_errors(self):
        reply = failure(
            400, "invalid_asset", "The requested asset ZZZ is not supported."
        )
        with self._mock_get(reply), self.assertRaises(UserError) as caught:
            self._obtain()
        self.assertIn("ZZZ is not supported", str(caught.exception))

    def test_reply_that_is_not_json_or_has_no_data(self):
        for reply in (
            FakeResponse(None, 502),
            FakeResponse(None, 200),
            FakeResponse({"success": True}, 200),
            FakeResponse(["unexpected"], 200),
        ):
            with self._mock_get(reply), self.assertRaises(UserError):
                self._obtain()

    def test_network_error_is_a_user_error_without_details(self):
        with (
            mock.patch(
                _REQUESTS_GET, side_effect=requests.ConnectionError(f"boom {_KEY}")
            ),
            self.assertRaises(UserError) as caught,
        ):
            self._obtain()
        self.assertIn("Couldn't reach exchangerates.dev", str(caught.exception))
        self.assertNotIn(_KEY, str(caught.exception))

    @freeze_time("2026-10-19")
    def test_failed_update_is_posted_on_the_provider_not_raised(self):
        """A failed ``_update`` posts the reason in the chatter instead of raising."""
        reply = failure(401, "invalid_api_key", "API key is invalid or revoked")
        with (
            self._mock_get(reply),
            mute_logger(
                "odoo.addons.currency_rate_update.models.res_currency_rate_provider"
            ),
        ):
            self.provider._update(date(2026, 10, 19), date(2026, 10, 19))
        body = " ".join(self.provider.message_ids.mapped("body"))
        self.assertIn("did not accept the API key", body)
        self.assertNotIn(_KEY, body)

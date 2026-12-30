This module adds [exchangerates.dev](https://exchangerates.dev) as a source of
currency exchange rates for the *Currency Rate Update* module.

exchangerates.dev is a currency rates API with daily rates for about 160
currencies. The history starts in 1980 for many of them and later for the
others. You need an API key, which you get by creating an account on the
exchangerates.dev website. The pricing page of that site lists the plans and
what each one includes, including the free one.

Every successful call to the API counts as one request on your plan, however
much data it returns. This module asks for one time series per 10 currencies
and 366 days, so the scheduled update of up to 10 currencies is one request
per run.

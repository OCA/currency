1.  Create an exchangerates.dev account and copy your API key.
2.  Go to *Invoicing \> Configuration \> Currency Rates Providers*.
3.  Create a new provider, or edit an existing one, and choose
    'exchangerates.dev' as the *Provider*.
4.  Paste the key into *exchangerates.dev API Key*, then save. Only
    administrators can see or change the key.
5.  Choose the currencies to update and the schedule, as for any other
    provider.
6.  For the scheduled update, tick *Automatic Currency Rates (OCA)* for the
    company in the accounting settings. Without it only manual updates run.

The rates are quoted against the currency of the company. Days without a daily
rate for a currency (for most currencies the weekends and public holidays) are
left out, and Odoo keeps using the last rate before them.

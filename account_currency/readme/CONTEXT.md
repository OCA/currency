Invoices are often issued in a foreign currency, but the company amounts must
also be shown in the company currency, with the exchange rate used. These
features used to live inside a localization module, and the manual subtotal in
company currency lived in `currency_account`. They are now a separate module so
that the amounts and rates are computed in one place, while localizations keep
the fiscal rules of the documents.

Databases that already had `currency_account` keep their stored values: when
this module is installed, it takes ownership of the existing fields and views
instead of creating new ones.

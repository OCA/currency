# Copyright 2026 La Casa del Carpintero
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl.html).

{
    "name": "Currency Rate Daily Confirmation",
    "summary": "Decide the exchange rate of the day before posting a customer "
    "document in a foreign currency: the published one or your own",
    "version": "20.0.1.0.0",
    "category": "Accounting/Accounting",
    "website": "https://github.com/OCA/currency",
    "author": "La Casa del Carpintero, Odoo Community Association (OCA)",
    "license": "AGPL-3",
    "depends": ["account", "currency_rate_update"],
    "data": [
        "security/res_groups.xml",
        "security/ir.access.csv",
        "data/mail_activity_type.xml",
        "wizards/res_currency_rate_confirm_wizard_views.xml",
        "views/res_currency_rate_confirmation_views.xml",
        "views/res_config_settings_views.xml",
    ],
}

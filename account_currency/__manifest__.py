# Part of Odoo. See LICENSE file for full copyright and licensing details.
{
    "name": "Account Currency",
    "summary": "Company currency amounts and exchange rates on invoices",
    "website": "https://github.com/OCA/currency",
    "version": "19.0.1.1.0",
    "author": "Anderson Armeya, Odoo Community Association (OCA)",
    "maintainers": ["andyengit"],
    "category": "Accounting/Accounting",
    "depends": [
        "account",
    ],
    "data": [
        "views/account_move_views.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "account_currency/static/src/components/tax_totals/tax_totals.esm.js",
            "account_currency/static/src/components/tax_totals/tax_totals.xml",
            "account_currency/static/src/components/tax_totals/tax_totals.scss",
        ],
    },
    "license": "AGPL-3",
    "installable": True,
}

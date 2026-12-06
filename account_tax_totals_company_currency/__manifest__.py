# Part of Odoo. See LICENSE file for full copyright and licensing details.
{
    "name": "Account Tax Totals Company Currency",
    "summary": "Company-currency column in the TaxTotals widget",
    "website": "https://github.com/OCA/currency",
    "version": "19.0.1.0.0",
    "author": "andyengit, Odoo Community Association (OCA)",
    "maintainers": ["andyengit"],
    "category": "Accounting/Accounting",
    "depends": ["account_move_line_company_currency"],
    "assets": {
        "web.assets_backend": [
            "account_tax_totals_company_currency/static/src/components/tax_totals/tax_totals.esm.js",
            "account_tax_totals_company_currency/static/src/components/tax_totals/tax_totals.xml",
            "account_tax_totals_company_currency/static/src/components/tax_totals/tax_totals.scss",
        ],
    },
    "license": "AGPL-3",
    "installable": True,
}

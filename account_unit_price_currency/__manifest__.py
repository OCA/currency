# Part of Odoo. See LICENSE file for full copyright and licensing details.
{
    "name": "Account Unit Price Currency",
    "summary": "Configurable price precision per currency",
    "website": "https://github.com/OCA/currency",
    "version": "19.0.1.0.0",
    "author": "andyengit, Odoo Community Association (OCA)",
    "maintainers": ["andyengit"],
    "category": "Accounting/Accounting",
    "depends": ["account"],
    "data": ["views/res_currency_views.xml"],
    "post_init_hook": "post_init_hook",
    "license": "AGPL-3",
    "installable": True,
}

# Part of Odoo. See LICENSE file for full copyright and licensing details.
{
    "name": "Currency Rate Tooltip",
    "summary": "Show active currency rates in a systray tooltip",
    "website": "https://github.com/OCA/currency",
    "version": "19.0.1.0.0",
    "author": "andyengit, Odoo Community Association (OCA)",
    "maintainers": ["andyengit"],
    "category": "Financial Management/Configuration",
    "depends": ["web"],
    "data": [
        "views/res_currency_views.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "currency_rate_tooltip/static/src/**/*",
        ],
    },
    "license": "AGPL-3",
    "installable": True,
}

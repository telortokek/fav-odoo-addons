{
    'name': 'FAV Sales Dashboard',
    'version': '20.0.1.0.0',
    'category': 'Sales/Point of Sale',
    'summary': 'Loyverse-style sales dashboard for POS outlets',
    'author': 'FAV',
    'license': 'LGPL-3',
    'depends': [
        'point_of_sale',
    ],
    'data': [
        'views/fav_sales_dashboard_menus.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'fav_sales_dashboard/static/src/**/*',
        ],
    },
    'installable': True,
    'application': True,
}

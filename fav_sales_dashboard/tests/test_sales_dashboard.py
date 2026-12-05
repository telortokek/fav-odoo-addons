import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

from odoo import Command, fields
from odoo.tests import TransactionCase, tagged

FAV_TZ = ZoneInfo('Asia/Jakarta')


@tagged('post_install', '-at_install')
class TestFavSalesDashboard(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.user.group_ids += cls.env.ref('point_of_sale.group_pos_manager')
        cls.suffix = uuid.uuid4().hex[:6]
        cls.partner = cls.env['res.partner'].create({
            'name': f'FAV Guest {cls.suffix}',
        })
        # A cash payment method cannot be shared by two registers, and two
        # cash methods cannot share one journal. Each register gets its own.
        cls.cash_pm = cls._make_cash_pm('A')
        cls.pm_by_config = {}
        cls.config_a = cls.env['pos.config'].create({
            'name': f'FAV Kasir A {cls.suffix}',
            'payment_method_ids': [Command.set([cls.cash_pm.id])],
        })
        cls.pm_by_config[cls.config_a.id] = cls.cash_pm
        pm_b = cls._make_cash_pm('B')
        cls.config_b = cls.env['pos.config'].create({
            'name': f'FAV Kasir B {cls.suffix}',
            'payment_method_ids': [Command.set([pm_b.id])],
        })
        cls.pm_by_config[cls.config_b.id] = pm_b
        cls.product_main = cls.env['product.product'].create({
            'name': f'FAV Coffee {cls.suffix}',
            'type': 'consu',
            'list_price': 100000,
            'available_in_pos': True,
            'sale_ok': True,
        })
        cls.product_extra = cls.env['product.product'].create({
            'name': f'FAV Snack {cls.suffix}',
            'type': 'consu',
            'list_price': 50000,
            'available_in_pos': True,
            'sale_ok': True,
        })
        if 'pos.category' in cls.env:
            cls.pos_categ = cls.env['pos.category'].create({
                'name': f'FAV Drinks {cls.suffix}',
            })
            cls.product_main.product_tmpl_id.write({
                'pos_categ_ids': [Command.set([cls.pos_categ.id])],
            })
        cls.session_a = cls._open_session(cls.config_a)
        cls.session_b = cls._open_session(cls.config_b)

    @classmethod
    def _make_cash_pm(cls, label):
        journal = cls.env['account.journal'].create({
            'name': f'FAV Cash {label} {cls.suffix}',
            'type': 'cash',
            'code': f'{label}{uuid.uuid4().hex[:4]}'.upper(),
            'company_id': cls.env.company.id,
        })
        return cls.env['pos.payment.method'].create({
            'name': f'FAV Cash {label} {cls.suffix}',
            'type': 'cash',
            'journal_id': journal.id,
        })

    @classmethod
    def _open_session(cls, config):
        session = cls.env['pos.session'].create({
            'config_id': config.id,
            'start_at': fields.Datetime.now(),
        })
        if session.state != 'opened':
            session.state = 'opened'
        return session

    def _utc_naive(self, local_dt):
        aware = local_dt.replace(tzinfo=FAV_TZ)
        return aware.astimezone(ZoneInfo('UTC')).replace(tzinfo=None)

    def _create_paid_order(self, session, products, local_when, partner=None, user=None):
        """products: list of (product, qty, price_subtotal_incl)"""
        amount = sum(price for _product, _qty, price in products)
        lines = []
        for product, qty, price_incl in products:
            unit = price_incl / qty if qty else price_incl
            lines.append(Command.create({
                'product_id': product.id,
                'qty': qty,
                'price_unit': unit,
                'price_subtotal': price_incl,
                'price_subtotal_incl': price_incl,
            }))
        vals = {
            'session_id': session.id,
            'state': 'paid',
            'date_order': fields.Datetime.to_string(self._utc_naive(local_when)),
            'amount_total': amount,
            'amount_paid': amount,
            'amount_tax': 0.0,
            'amount_return': 0.0,
            'lines': lines,
            'payment_ids': [Command.create({
                'amount': amount,
                'payment_method_id': self.pm_by_config[session.config_id.id].id,
            })],
        }
        if partner:
            vals['partner_id'] = partner.id
        if user:
            vals['user_id'] = user.id
        return self.env['pos.order'].create(vals)

    def _day(self, year, month, day, hour=12):
        return datetime(year, month, day, hour, 0, 0)

    def _call_dashboard(self, date_from, date_to, config_id=False):
        return self.env['pos.order'].get_sales_dashboard(
            date_from=date_from,
            date_to=date_to,
            config_id=config_id,
        )

    def test_paid_orders_counted_draft_cancelled_excluded(self):
        day = '2026-03-10'
        local = self._day(2026, 3, 10, 14)
        paid = self._create_paid_order(
            self.session_a,
            [(self.product_main, 1, 100000)],
            local,
            partner=self.partner,
        )
        draft = self.env['pos.order'].create({
            'session_id': self.session_a.id,
            'state': 'draft',
            'date_order': fields.Datetime.to_string(self._utc_naive(local)),
            'amount_total': 50000,
            'amount_paid': 0,
            'amount_tax': 0,
            'amount_return': 0,
            'lines': [Command.create({
                'product_id': self.product_extra.id,
                'qty': 1,
                'price_unit': 50000,
                'price_subtotal': 50000,
                'price_subtotal_incl': 50000,
            })],
        })
        self.assertEqual(draft.state, 'draft')
        cancelled = self.env['pos.order'].create({
            'session_id': self.session_a.id,
            'state': 'cancel',
            'date_order': fields.Datetime.to_string(self._utc_naive(local)),
            'amount_total': 0,
            'amount_paid': 0,
            'amount_tax': 0,
            'amount_return': 0,
        })
        self.assertEqual(cancelled.state, 'cancel')

        data = self._call_dashboard(day, day)
        self.assertEqual(data['kpis']['receipts'], 1)
        self.assertAlmostEqual(data['kpis']['gross_sales'], 100000.0)
        self.assertEqual(data['receipts'][0]['id'], paid.id)

    def test_config_filter_excludes_other_register(self):
        day = '2026-03-11'
        local = self._day(2026, 3, 11, 10)
        self._create_paid_order(
            self.session_a,
            [(self.product_main, 1, 100000)],
            local,
        )
        self._create_paid_order(
            self.session_b,
            [(self.product_extra, 1, 50000)],
            local,
        )

        all_data = self._call_dashboard(day, day)
        self.assertEqual(all_data['kpis']['receipts'], 2)

        only_a = self._call_dashboard(day, day, config_id=self.config_a.id)
        self.assertEqual(only_a['kpis']['receipts'], 1)
        self.assertAlmostEqual(only_a['kpis']['gross_sales'], 100000.0)

    def test_date_range_excludes_order_outside_range(self):
        inside = '2026-04-01'
        self._create_paid_order(
            self.session_a,
            [(self.product_main, 1, 100000)],
            self._day(2026, 4, 1, 9),
        )
        self._create_paid_order(
            self.session_a,
            [(self.product_extra, 1, 50000)],
            self._day(2026, 3, 31, 23),
        )

        data = self._call_dashboard(inside, inside)
        self.assertEqual(data['kpis']['receipts'], 1)
        self.assertAlmostEqual(data['kpis']['gross_sales'], 100000.0)

    def test_aggregations_and_average(self):
        day = '2026-05-15'
        cashier = self.env['res.users'].create({
            'name': f'FAV Cashier {self.suffix}',
            'login': f'fav_cashier_{self.suffix}@example.com',
        })
        self._create_paid_order(
            self.session_a,
            [
                (self.product_main, 2, 200000),
                (self.product_extra, 1, 50000),
            ],
            self._day(2026, 5, 15, 11),
            user=cashier,
        )
        self._create_paid_order(
            self.session_a,
            [(self.product_extra, 1, 50000)],
            self._day(2026, 5, 15, 18),
            user=cashier,
        )

        data = self._call_dashboard(day, day)
        self.assertEqual(data['kpis']['receipts'], 2)
        self.assertAlmostEqual(data['kpis']['gross_sales'], 300000.0)
        self.assertAlmostEqual(data['kpis']['average_sale'], 150000.0)
        self.assertAlmostEqual(data['kpis']['items_sold'], 4.0)

        self.assertTrue(data['by_item'])
        top_item = data['by_item'][0]
        self.assertAlmostEqual(top_item['amount'], 200000.0)

        if 'pos.category' in self.env:
            self.assertTrue(data['by_category'])
            names = [row['name'] for row in data['by_category']]
            self.assertTrue(any('FAV Drinks' in name for name in names))

        self.assertEqual(len(data['by_payment']), 1)
        self.assertAlmostEqual(data['by_payment'][0]['amount'], 300000.0)

        self.assertTrue(data['by_employee'])
        self.assertEqual(data['by_employee'][0]['name'], cashier.name)
        self.assertEqual(data['by_employee'][0]['count'], 2)

    def test_two_stores_combine_and_leave_the_third_out(self):
        pm_c = self._make_cash_pm('C')
        config_c = self.env['pos.config'].create({
            'name': f'FAV Kasir C {self.suffix}',
            'payment_method_ids': [Command.set([pm_c.id])],
        })
        self.pm_by_config[config_c.id] = pm_c
        session_c = self._open_session(config_c)
        day = '2026-06-02'
        self._create_paid_order(
            self.session_a,
            [(self.product_main, 1, 100000)],
            self._day(2026, 6, 2, 10),
        )
        self._create_paid_order(
            self.session_b,
            [(self.product_extra, 1, 50000)],
            self._day(2026, 6, 2, 11),
        )
        self._create_paid_order(
            session_c,
            [(self.product_main, 1, 70000)],
            self._day(2026, 6, 2, 12),
        )
        self._create_paid_order(
            self.session_a,
            [(self.product_main, 1, 90000)],
            self._day(2026, 6, 1, 12),
        )

        both = self.env['pos.order'].get_sales_dashboard(
            date_from=day,
            date_to=day,
            config_ids=[self.config_a.id, self.config_b.id, 999999999],
        )
        self.assertEqual(both['kpis']['receipts'], 2)
        self.assertAlmostEqual(both['kpis']['gross_sales'], 150000.0)
        self.assertAlmostEqual(both['kpis']['average_sale'], 75000.0)
        self.assertAlmostEqual(both['kpis']['items_sold'], 2.0)
        self.assertEqual(
            {row['config_name'] for row in both['receipts']},
            {self.config_a.name, self.config_b.name},
        )
        self.assertAlmostEqual(sum(bucket['amount'] for bucket in both['series']), 150000.0)
        self.assertEqual(sum(bucket['receipts'] for bucket in both['series']), 2)
        self.assertAlmostEqual(sum(row['amount'] for row in both['by_item']), 150000.0)
        self.assertAlmostEqual(sum(row['amount'] for row in both['by_category']), 150000.0)
        self.assertAlmostEqual(sum(row['amount'] for row in both['by_payment']), 150000.0)
        self.assertEqual(sum(row['count'] for row in both['by_employee']), 2)
        self.assertEqual(sorted(both['config_ids']), sorted([self.config_a.id, self.config_b.id]))

        everyone = self.env['pos.order'].get_sales_dashboard(
            date_from=day,
            date_to=day,
            config_ids=[],
        )
        self.assertEqual(everyone['kpis']['receipts'], 3)
        self.assertAlmostEqual(everyone['kpis']['gross_sales'], 220000.0)
        self.assertFalse(everyone['config_ids'])

        only_c = self.env['pos.order'].get_sales_dashboard(
            date_from=day,
            date_to=day,
            config_ids=[config_c.id],
        )
        self.assertEqual(only_c['kpis']['receipts'], 1)
        self.assertAlmostEqual(only_c['kpis']['gross_sales'], 70000.0)
        self.assertEqual(only_c['config_id'], config_c.id)

        from_text = self.env['pos.order'].get_sales_dashboard(
            date_from=day,
            date_to=day,
            config_ids=f'{self.config_a.id},{self.config_b.id}',
        )
        self.assertAlmostEqual(from_text['kpis']['gross_sales'], 150000.0)

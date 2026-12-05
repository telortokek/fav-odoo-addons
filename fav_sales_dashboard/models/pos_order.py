from collections import defaultdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from odoo import api, fields, models

FAV_DEFAULT_TZ = 'Asia/Jakarta'


class PosOrder(models.Model):
    _inherit = 'pos.order'

    @api.model
    def _dashboard_tz(self):
        name = self.env.user.tz or ''
        if not name or name.upper() == 'UTC':
            name = FAV_DEFAULT_TZ
        try:
            return ZoneInfo(name)
        except Exception:
            return ZoneInfo(FAV_DEFAULT_TZ)

    @api.model
    def _local_today(self):
        return datetime.now(self._dashboard_tz()).date()

    @api.model
    def _parse_dashboard_date(self, value, default):
        if not value:
            return default
        if isinstance(value, str):
            return fields.Date.from_string(value)
        return value

    @api.model
    def _utc_naive_range(self, date_from, date_to):
        tz = self._dashboard_tz()
        start_local = datetime.combine(date_from, datetime.min.time()).replace(tzinfo=tz)
        end_local = datetime.combine(date_to + timedelta(days=1), datetime.min.time()).replace(tzinfo=tz)
        start_utc = start_local.astimezone(ZoneInfo('UTC')).replace(tzinfo=None)
        end_utc = end_local.astimezone(ZoneInfo('UTC')).replace(tzinfo=None)
        return start_utc, end_utc

    @api.model
    def _order_local_dt(self, date_order):
        if not date_order:
            return None
        if isinstance(date_order, str):
            date_order = fields.Datetime.to_datetime(date_order)
        utc = date_order.replace(tzinfo=ZoneInfo('UTC'))
        return utc.astimezone(self._dashboard_tz())

    @api.model
    def _product_category_name(self, product):
        template = product.product_tmpl_id
        pos_categ = getattr(template, 'pos_categ_ids', False)
        if pos_categ:
            first = pos_categ[:1]
            if first:
                return first.name
        categ = product.categ_id
        if categ:
            return categ.name
        return 'No category'

    @api.model
    def _seller_name(self, order):
        if 'employee_id' in order._fields and order.employee_id:
            return order.employee_id.name
        if order.user_id:
            return order.user_id.name
        return 'Unknown'

    @api.model
    def _init_series_buckets(self, date_from, date_to, granularity):
        buckets = []
        if granularity == 'hour':
            for hour in range(24):
                buckets.append({
                    'key': hour,
                    'label': f'{hour:02d}:00',
                    'amount': 0.0,
                    'receipts': 0,
                })
        elif granularity == 'day':
            day = date_from
            while day <= date_to:
                buckets.append({
                    'key': day.isoformat(),
                    'label': day.isoformat(),
                    'short_label': day.strftime('%d %b'),
                    'amount': 0.0,
                    'receipts': 0,
                })
                day += timedelta(days=1)
        else:
            year, month = date_from.year, date_from.month
            end_year, end_month = date_to.year, date_to.month
            while (year, month) <= (end_year, end_month):
                key = f'{year:04d}-{month:02d}'
                ref = datetime(year, month, 1)
                buckets.append({
                    'key': key,
                    'label': key,
                    'short_label': ref.strftime('%b %Y'),
                    'amount': 0.0,
                    'receipts': 0,
                })
                if month == 12:
                    year += 1
                    month = 1
                else:
                    month += 1
        return buckets

    @api.model
    def _series_granularity(self, date_from, date_to):
        if date_from == date_to:
            return 'hour'
        span = (date_to - date_from).days + 1
        if span <= 62:
            return 'day'
        return 'month'

    @api.model
    def _bucket_index(self, local_dt, granularity):
        if granularity == 'hour':
            return local_dt.hour
        if granularity == 'day':
            return local_dt.date().isoformat()
        return f'{local_dt.year:04d}-{local_dt.month:02d}'

    @api.model
    def _top_share_rows(self, rows, amount_key='amount', limit=10):
        total = sum(row[amount_key] for row in rows)
        rows.sort(key=lambda row: row[amount_key], reverse=True)
        top = rows[:limit]
        for row in top:
            if total:
                row['share'] = (row[amount_key] / total) * 100.0
            else:
                row['share'] = 0.0
        return top

    @api.model
    def _dashboard_config_ids(self, config_ids=None, config_id=False):
        """Register ids the caller asked for. Empty means every store."""
        raw = []
        if config_ids:
            if isinstance(config_ids, str):
                raw = [part.strip() for part in config_ids.split(',') if part.strip()]
            elif isinstance(config_ids, int):
                raw = [config_ids]
            else:
                raw = list(config_ids)
        elif config_id:
            raw = [config_id]
        ids = []
        for value in raw:
            try:
                number = int(value)
            except (TypeError, ValueError):
                continue
            if number > 0 and number not in ids:
                ids.append(number)
        if not ids:
            return []
        configs = self.env['pos.config'].search([
            ('id', 'in', ids),
            ('company_id', 'in', self.env.companies.ids),
        ])
        return configs.ids

    @api.model
    def get_sales_dashboard(self, date_from=None, date_to=None, config_ids=None, config_id=False):
        today = self._local_today()
        date_from = self._parse_dashboard_date(date_from, today)
        date_to = self._parse_dashboard_date(date_to, today)
        if date_from > date_to:
            date_from, date_to = date_to, date_from

        tz = self._dashboard_tz()
        start_utc, end_utc = self._utc_naive_range(date_from, date_to)

        domain = [
            ('date_order', '>=', fields.Datetime.to_string(start_utc)),
            ('date_order', '<', fields.Datetime.to_string(end_utc)),
            ('state', 'in', ('paid', 'done')),
            ('company_id', 'in', self.env.companies.ids),
        ]
        config_ids = self._dashboard_config_ids(config_ids, config_id)
        if config_ids:
            domain.append(('config_id', 'in', config_ids))

        orders = self.search(domain, order='date_order asc')
        granularity = self._series_granularity(date_from, date_to)
        series = self._init_series_buckets(date_from, date_to, granularity)
        series_by_key = {bucket['key']: bucket for bucket in series}

        gross_sales = 0.0
        total_tax = 0.0
        items_sold = 0.0
        for order in orders:
            amount = float(order.amount_total or 0.0)
            gross_sales += amount
            total_tax += float(order.amount_tax or 0.0)
            items_sold += sum(order.lines.mapped('qty'))
            local_dt = self._order_local_dt(order.date_order)
            if local_dt:
                key = self._bucket_index(local_dt, granularity)
                bucket = series_by_key.get(key)
                if bucket:
                    bucket['amount'] += amount
                    bucket['receipts'] += 1

        receipts_count = len(orders)
        average_sale = gross_sales / receipts_count if receipts_count else 0.0

        item_map = defaultdict(lambda: {'id': 0, 'name': '', 'qty': 0.0, 'amount': 0.0})
        category_map = defaultdict(lambda: {'name': '', 'qty': 0.0, 'amount': 0.0})
        payment_map = defaultdict(lambda: {'id': 0, 'name': '', 'amount': 0.0, 'count': 0})
        employee_map = defaultdict(lambda: {'name': '', 'amount': 0.0, 'count': 0})

        for order in orders:
            seller = self._seller_name(order)
            employee_map[seller]['name'] = seller
            employee_map[seller]['amount'] += float(order.amount_total or 0.0)
            employee_map[seller]['count'] += 1

            for line in order.lines:
                product = line.product_id
                pid = product.id
                item_map[pid]['id'] = pid
                item_map[pid]['name'] = product.display_name
                item_map[pid]['qty'] += float(line.qty or 0.0)
                item_map[pid]['amount'] += float(line.price_subtotal_incl or 0.0)

                cat_name = self._product_category_name(product)
                category_map[cat_name]['name'] = cat_name
                category_map[cat_name]['qty'] += float(line.qty or 0.0)
                category_map[cat_name]['amount'] += float(line.price_subtotal_incl or 0.0)

            for payment in order.payment_ids:
                pm = payment.payment_method_id
                payment_map[pm.id]['id'] = pm.id
                payment_map[pm.id]['name'] = pm.name
                payment_map[pm.id]['amount'] += float(payment.amount or 0.0)
                payment_map[pm.id]['count'] += 1

        by_item = self._top_share_rows(list(item_map.values()))
        by_category = self._top_share_rows(list(category_map.values()))
        by_payment = self._top_share_rows(list(payment_map.values()))
        by_employee = self._top_share_rows(list(employee_map.values()), amount_key='amount')

        receipt_orders = orders.sorted('date_order', reverse=True)[:100]
        receipts = []
        for order in receipt_orders:
            local_dt = self._order_local_dt(order.date_order)
            date_label = local_dt.strftime('%Y-%m-%d %H:%M') if local_dt else ''
            config = order.config_id or order.session_id.config_id
            receipts.append({
                'id': order.id,
                'name': order.pos_reference or order.name,
                'date_label': date_label,
                'config_name': config.name if config else '',
                'partner_name': order.partner_id.name if order.partner_id else '',
                'seller_name': self._seller_name(order),
                'state': order.state,
                'amount_total': float(order.amount_total or 0.0),
            })

        configs = self.env['pos.config'].search(
            [('company_id', 'in', self.env.companies.ids)],
            order='name',
        )
        config_list = [{'id': cfg.id, 'name': cfg.name} for cfg in configs]

        currency = self.env.company.currency_id
        return {
            'date_from': fields.Date.to_string(date_from),
            'date_to': fields.Date.to_string(date_to),
            'tz': getattr(tz, 'key', str(tz)),
            'currency': {
                'name': currency.name,
                'symbol': currency.symbol,
                'position': currency.position,
            },
            'kpis': {
                'gross_sales': gross_sales,
                'receipts': receipts_count,
                'average_sale': average_sale,
                'items_sold': items_sold,
                'total_tax': total_tax,
            },
            'series': series,
            'series_granularity': granularity,
            'by_item': by_item,
            'by_category': by_category,
            'by_payment': by_payment,
            'by_employee': by_employee,
            'receipts': receipts,
            'configs': config_list,
            'config_ids': config_ids,
            'config_id': config_ids[0] if len(config_ids) == 1 else False,
        }

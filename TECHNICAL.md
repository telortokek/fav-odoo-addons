# Technical notes

## Schedule

The booking board is the client action `fav_booking.schedule` (`fav_booking/static/src/schedule/`). It is read-only. Clicking a booked cell opens the booking form, which already has `edit="0"`.

`fav.booking.get_schedule(day, floor_id, days)` builds the grid.

- Rows are fixed 30-minute slots. The label is the range, for example `10:00-10:30`. The last row of the default window is `01:30-02:00`.
- The opening and closing hours are the system parameters `fav_booking.schedule_start_hour` (default `10`) and `fav_booking.schedule_end_hour` (default `26`). A value above 24 is the next morning, so 26 is 02:00. The floor fields `fav_schedule_start`, `fav_schedule_end`, and `fav_schedule_slot` are not read. The floor form no longer shows them.
- The clock is `res.users.tz`, or `Asia/Jakarta` when the user has no timezone or is still on UTC.
- Columns are `fav.room` records for the selected outlet, ordered by `sequence`, then name. The first column header is `JAM`.
- A booking is one cell with `rowspan` equal to the number of slots it covers (`slot_index` and `slot_span` on each block). The cell shows the customer name in bold and `time_label` (`10:00-12:00`) underneath. `cancelled` is omitted. A stay that starts before opening or ends after closing is clipped to the window. A stay that runs past midnight stays on the board that was already open (the window that contains it), not on the next day's 10:00 grid.
- The legend at the top of the board is the state key. Colors live as SCSS variables at the top of `fav_booking/static/src/schedule/schedule.scss`. Espresso `#4E342E`, coffee `#6D4C41`, caramel `#A1887F`, latte `#D7CCC8`, cream `#EFEBE9`, paper `#FAF6F2`. **Confirmed** is caramel `#B07D4F` with cream text. **Checked in** is coffee `#6D4C41` with cream text. **Done** is taupe `#BCAAA4` with espresso text. Each block is a rounded button inset in the cell.
- Room headers and column bodies are cream and beige tints in that same brown family. `VIP`, `VVIP`, `Deluxe`, and `Suite` each have three neighboring shades so columns in one group are not identical. The type is matched on `room_type` and the room name. The script only adds the family class; it does not pick hex colors.
- Rows alternate a cream wash per hour. The line on the hour is caramel and thicker than the latte half-hour line. Each slot includes `start_minute` counted from midnight of that board's date, so 01:30 the next morning is `1530`.
- `today` and `now_minute` are the schedule clock. When that instant falls inside a visible board, that row gets a terracotta line (`#C0392B`), and a booking that covers it gets the same ring. Day headers alternate espresso and coffee with cream text. The header whose date is `today` is gold `#C8962E` with espresso text.
- `days` defaults to 1. The **7 days** toggle calls `get_schedule` with `days=7`. Each day is its own table: an Indonesian header such as `Sabtu, 07 November 2026` (`Senin` through `Minggu`, `Januari` through `Desember`), then `JAM` and the room columns. The board scrolls horizontally. The first day's time column sticks to the left, and the date and room headers stick to the top.
- There is no "Not Available" row. Blocking stays on the website until a later change.

Set the hours under **Settings → Technical → System Parameters** (developer mode), or:

```python
params = env['ir.config_parameter'].sudo()
params.set_float('fav_booking.schedule_start_hour', 10)
params.set_float('fav_booking.schedule_end_hour', 26)
```

The parameter records are created with `noupdate`, so a later module upgrade does not put the defaults back over a value you changed. Reload the browser after `-u fav_booking` so the board assets refresh.

## Sales dashboard

The Loyverse-style sales dashboard is the module `fav_sales_dashboard`.
It is separate from the booking board above and does not change it.
Open it from the **FAV Sales** app, menu **Sales Dashboard**
(client action `fav_sales_dashboard.dashboard`,
`fav_sales_dashboard/static/src/dashboard/`).
It depends only on `point_of_sale` (Community), so it installs without
`fav_booking` and without `fav_pos_analytic`.

All numbers come from `pos.order.get_sales_dashboard(date_from, date_to, config_ids)`
in `fav_sales_dashboard/models/pos_order.py`. Nothing is hardcoded.
`config_id` is still accepted for one register. `config_ids` wins when both are sent.

- A sale is a POS order (`pos.order`) in state `paid` or `done`.
  That is the full state list in Odoo 20 besides `draft` and `cancel`.
  Open bills are `draft`, so they are not sales yet and are left out.
  Refund orders are paid orders with a negative total, so they lower the totals.
- Dates are local days in the user timezone, or `Asia/Jakarta` when the user
  has no timezone or is still on UTC, same rule as the booking board.
  The server turns the local day range into a UTC range on `date_order`.
- The store filter is the POS register (`pos.config`).
  FAV Kasir Setiabudi, FAV Kasir Tenun, and FAV Kasir Citraland are three
  registers, so each one is a store on this list.
  The toolbar button opens checkboxes. Every store starts ticked, which is
  all stores. Untick Citraland to keep Setiabudi and Tenun. Tick a store
  back on to add it. **All stores** ticks every register again.
  An empty `config_ids` list means every register in the current companies.
  A non-empty list limits the domain to `config_id in` those ids, and only
  ids the user can read in those companies are kept.
  KPIs, the chart, every breakdown, and the receipts list all read that
  same order set, so the combined total is the sum of the ticked stores.
  The date range is applied on the same search, so both filters stay on
  together. The ticked ids are kept in the browser
  (`fav_sales_dashboard.config_id`, a JSON list). A value saved by the
  older single-store dropdown is still read as one store.
  When `fav_pos_analytic` is installed, its outlet analytic account still
  tags journal lines as before. This dashboard does not need it, because
  the register already names the store.
- Top cards: sales total (sum of `amount_total`), receipts (order count),
  average sale (total divided by receipts), items sold (sum of line `qty`).
  `total_tax` is also returned for later use and is not shown.
- Chart buckets: one day gives 24 hourly buckets, up to 62 days gives daily
  buckets, longer ranges give monthly buckets. Buckets are filled with
  zeroes so an empty day still shows. The chart is plain bars in the page,
  no chart library and no Enterprise dashboard app.
- By item and by category sum `price_subtotal_incl` and `qty` per product.
  Category is the first POS category (`pos_categ_ids`) on the product
  template when set, else the product category (`categ_id`), else
  "No category". Only the top 10 rows by amount are returned.
- By payment method sums `pos.payment.amount` per `pos.payment.method`.
- By employee sums per seller. The seller is `employee_id` when that field
  exists (it comes from the POS HR add-on, not Community POS) and is set,
  else `user_id`. In Community POS, `user_id` is labelled Employee, so the
  breakdown works without that add-on.
- Receipts are the newest 100 orders in the range. Clicking a row opens
  that `pos.order` form.
- Money is shown with the company currency (`res.company.currency_id`,
  Indonesian Rupiah on FAV databases) formatted for `id-ID`.
  Amounts stay floats on the server. The page formats them.
- Colors reuse the booking board palette at the top of
  `fav_booking/static/src/schedule/schedule.scss`: espresso `#4E342E`,
  coffee `#6D4C41`, caramel `#B07D4F` for chart bars, latte `#D7CCC8`,
  cream `#EFEBE9`, paper `#FAF6F2`. The variables are copied into
  `dashboard.scss`, so recoloring one screen does not recolor the other.
- Access: the menu is limited to Point of Sale users
  (`point_of_sale.group_pos_user`). The data method runs on `pos.order`,
  which those users can already read.

Reload the browser after `-u fav_sales_dashboard` so the assets refresh.

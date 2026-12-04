# Notes on this database

This is TPC-DS sample data: synthetic figures for a retailer that sells through
stores, a catalog and a website. Amounts have no stated currency; treat them as US dollars.
Every figure in these notes was checked against this database.

## What one row means
- `store_sales`, `catalog_sales`, `web_sales`: one item on one order or ticket.
- `store_returns`, `catalog_returns`, `web_returns`: one returned item from one order.
- `inventory`: stock of one item in one warehouse on one date.
- `customer`: one customer. `customer_address`: one address.
- `customer_demographics` and `household_demographics`: every possible combination of
  demographic values (a profile, not a person). Never count their rows as people.
- `item`: one **version** of a product (see Products).
- `date_dim`: one calendar day, 1900 to 2100. `time_dim`: one second of the day.
- `catalog_page`: one page of one catalog. `promotion`, `reason`, `ship_mode`,
  `income_band`: one of each.
- `store`, `call_center` and `warehouse` have **only one row each**, so stores, call
  centers and warehouses can't be compared. Say so if asked.
- `web_site` has 3 rows for 2 sites and `web_page` has 6 rows for 3 pages, because they
  keep old versions. Group by `web_site_id` or `wp_web_page_id`. Every site is named
  `site_0`, so use the ID to tell them apart.

## How tables join
Each `*_sk` column is a key that joins to one table, listed below. Keys in the table
being joined to are unique, so these joins don't repeat rows. **Many keys are empty in
some rows** (about 4.5% of store sales and 0.5% of catalog sales). Inner joins drop
those rows, so use LEFT JOIN and show them as "Unknown" when results should add up to
the total. No other joins exist. Never join two sales tables to each other.

- `date_dim.d_date_sk`: `ss_sold_date_sk`, `cs_sold_date_sk`, `ws_sold_date_sk`,
  `cs_ship_date_sk`, `ws_ship_date_sk`, `sr_returned_date_sk`, `cr_returned_date_sk`,
  `wr_returned_date_sk`, `inv_date_sk`, `c_first_sales_date_sk`,
  `c_first_shipto_date_sk`, `c_last_review_date_sk`, `p_start_date_sk`,
  `p_end_date_sk`, `cp_start_date_sk`, `cp_end_date_sk`, `s_closed_date_sk`,
  `cc_open_date_sk`, `cc_closed_date_sk`, `web_open_date_sk`, `web_close_date_sk`,
  `wp_creation_date_sk`, `wp_access_date_sk`. To use two dates from one row (such as
  sold and shipped), join `date_dim` twice with different aliases.
- `time_dim.t_time_sk`: `ss_sold_time_sk`, `cs_sold_time_sk`, `ws_sold_time_sk`,
  `sr_return_time_sk`, `cr_returned_time_sk`, `wr_returned_time_sk`.
- `item.i_item_sk`: `ss_item_sk`, `cs_item_sk`, `ws_item_sk`, `sr_item_sk`,
  `cr_item_sk`, `wr_item_sk`, `inv_item_sk`, `p_item_sk`.
- `customer.c_customer_sk`: `ss_customer_sk`, `cs_bill_customer_sk`,
  `cs_ship_customer_sk`, `ws_bill_customer_sk`, `ws_ship_customer_sk`,
  `sr_customer_sk`, `cr_returning_customer_sk`, `cr_refunded_customer_sk`,
  `wr_returning_customer_sk`, `wr_refunded_customer_sk`, `wp_customer_sk`.
- `customer_address.ca_address_sk`: `c_current_addr_sk`, `ss_addr_sk`,
  `cs_bill_addr_sk`, `cs_ship_addr_sk`, `ws_bill_addr_sk`, `ws_ship_addr_sk`,
  `sr_addr_sk`, `cr_returning_addr_sk`, `cr_refunded_addr_sk`, `wr_returning_addr_sk`,
  `wr_refunded_addr_sk`.
- `customer_demographics.cd_demo_sk`: `c_current_cdemo_sk`, `ss_cdemo_sk`,
  `cs_bill_cdemo_sk`, `cs_ship_cdemo_sk`, `ws_bill_cdemo_sk`, `ws_ship_cdemo_sk`,
  `sr_cdemo_sk`, `cr_returning_cdemo_sk`, `cr_refunded_cdemo_sk`,
  `wr_returning_cdemo_sk`, `wr_refunded_cdemo_sk`.
- `household_demographics.hd_demo_sk`: `c_current_hdemo_sk`, `ss_hdemo_sk`,
  `cs_bill_hdemo_sk`, `cs_ship_hdemo_sk`, `ws_bill_hdemo_sk`, `ws_ship_hdemo_sk`,
  `sr_hdemo_sk`, `cr_returning_hdemo_sk`, `cr_refunded_hdemo_sk`,
  `wr_returning_hdemo_sk`, `wr_refunded_hdemo_sk`.
- `income_band.ib_income_band_sk`: `hd_income_band_sk` only. To get income for a sale
  or customer, go through `household_demographics`.
- `store.s_store_sk`: `ss_store_sk`, `sr_store_sk`.
- `promotion.p_promo_sk`: `ss_promo_sk`, `cs_promo_sk`, `ws_promo_sk`. Returns have no
  promotion key.
- `reason.r_reason_sk`: `sr_reason_sk`, `cr_reason_sk`, `wr_reason_sk`.
- `warehouse.w_warehouse_sk`: `cs_warehouse_sk`, `ws_warehouse_sk`, `cr_warehouse_sk`,
  `inv_warehouse_sk`.
- `ship_mode.sm_ship_mode_sk`: `cs_ship_mode_sk`, `ws_ship_mode_sk`, `cr_ship_mode_sk`.
  Store sales have no shipping.
- `call_center.cc_call_center_sk`: `cs_call_center_sk`, `cr_call_center_sk`.
- `catalog_page.cp_catalog_page_sk`: `cs_catalog_page_sk`, `cr_catalog_page_sk`.
- `web_page.wp_web_page_sk`: `ws_web_page_sk`, `wr_web_page_sk`.
- `web_site.web_site_sk`: `ws_web_site_sk`.
- Returns to their sales need **two** columns (see Returns).

## Dates
- Never treat `*_date_sk` keys as dates. Join them to `date_dim`.
- Sales cover January 1998 to early January 2003. **2003 has only a few days** (store
  and web to Jan 2, catalog to Jan 12). Don't compare it with a full year. 2002 is the
  latest full year. Don't use today's date for "this year" or "latest"; use the data's
  dates and say which period you used.
- Some sales have no sold date (12,926 store, 755 catalog and 20 web lines). All-time
  totals include them; totals by period can't. Say so when it affects the answer.
- `date_dim` covers far more dates than the sales do. Don't use it to find the data's range.
- `d_year`, `d_moy` (month) and `d_dom` (day) are correct. `d_fy_year` is the same as `d_year`.
- **Quarters: don't use `d_qoy` or `d_quarter_name`.** They put April 1, July 1 and
  October 1 in the previous quarter. Use `(d_moy + 2) // 3` for the calendar quarter.
- **Don't use** `d_last_dom` or `d_same_day_lq`; they point to wrong dates. Use date
  functions on `d_date` instead. `d_first_dom` and `d_same_day_ly` are correct.
- `d_weekend` marks Friday and Saturday, not Saturday and Sunday. Use `d_day_name` or
  `d_dow` (0 = Sunday) for weekdays and weekends.
- The `d_current_*` flags mark 2003. Never use them for "current" or "latest".
- Shipping: catalog items ship 2 to 90 days after the sale, web items 1 to 120 days.
- `time_dim`: `t_hour` is 0 to 23. Store sales happen from 8:00 to 20:59. `t_meal_time`
  is breakfast, lunch, dinner or empty.

## Sales
| Channel | Table | Prefix | Order ID | Customer | Address |
|---|---|---|---|---|---|
| Store | store_sales | ss_ | ss_ticket_number | ss_customer_sk | ss_addr_sk |
| Catalog | catalog_sales | cs_ | cs_order_number | cs_bill_customer_sk | cs_bill_addr_sk |
| Web | web_sales | ws_ | ws_order_number | ws_bill_customer_sk | ws_bill_addr_sk |

**Every sales and returns column starts with its table's prefix** (`ss_`, `cs_`, `ws_`,
`sr_`, `cr_`, `wr_`). There is no column called `ext_sales_price`; write
`ss_ext_sales_price`, `cs_ext_sales_price` or `ws_ext_sales_price`.

Don't count rows as orders. Use these definitions:

| Measure | Store | Catalog | Web |
|---|---|---|---|
| **Revenue / sales** (default) | `SUM(ss_ext_sales_price)` | `SUM(cs_ext_sales_price)` | `SUM(ws_ext_sales_price)` |
| **Net paid** | `SUM(ss_net_paid)` | `SUM(cs_net_paid)` | `SUM(ws_net_paid)` |
| **Profit** | `SUM(ss_net_profit)` | `SUM(cs_net_profit)` | `SUM(ws_net_profit)` |
| **Units** | `SUM(ss_quantity)` | `SUM(cs_quantity)` | `SUM(ws_quantity)` |
| **Orders** | `COUNT(DISTINCT ss_ticket_number)` | `COUNT(DISTINCT cs_order_number)` | `COUNT(DISTINCT ws_order_number)` |

- **Revenue** is quantity x sales price, before coupons, tax, shipping and returns.
- **Net paid** is revenue minus coupons. **Profit** is net paid minus wholesale cost,
  before returns. All three channels lose money overall. This is how the sample data was
  generated, so losses alone don't mean a query is wrong.
- **Average order value**: revenue / orders.
- **Profit margin**: profit / `NULLIF(net paid, 0)`, for example
  `SUM(ss_net_profit) / NULLIF(SUM(ss_net_paid), 0)`. Calculate ratios from totals;
  don't average the ratio of each row.

Other amount columns, each for the whole line (store names shown; catalog and web use
`cs_` and `ws_`):
- `ss_ext_list_price`: quantity x list price. **Discount from list price**:
  `ss_ext_list_price - ss_ext_sales_price`. Don't use `ss_ext_discount_amt` for this; in
  store sales it holds the coupon amount instead.
- `ss_ext_wholesale_cost`: the cost of the goods. `ss_ext_tax`: tax.
- `ss_net_paid_inc_tax` = net paid + tax. Catalog and web also have `cs_ext_ship_cost`,
  `cs_net_paid_inc_ship` and `cs_net_paid_inc_ship_tax` (and the same with `ws_`).
- `ss_sales_price`, `ss_list_price` and `ss_wholesale_cost` (without `ext_`) are **per unit**.

"Sales" or "revenue" with no channel named means all three channels. Aggregate each
channel separately, then combine them with `UNION ALL`.

In DuckDB, `/` between whole numbers gives a decimal. Use `//` for whole-number division,
such as `(d_moy + 2) // 3`.

## Which customer
- Catalog and web sales have a **billing** customer (`cs_bill_customer_sk`,
  `ws_bill_customer_sk`) and a customer who **receives** the items
  (`cs_ship_customer_sk`, `ws_ship_customer_sk`). They differ on 15,505 catalog lines and 66,199 of
  71,632 web lines. "Customers" means the billing customer unless the question is about
  delivery. Say which you used.
- Catalog returns have a **returning** and a **refunded** customer; they differ on most
  rows. Web returns have the same customer in both. Store returns have one customer.
- The customer, address and demographics keys on a sale or return describe the buyer
  **at that time**. The customer's `c_current_*` keys describe them **now**, and they
  often differ. To describe the buyers of sales, use the keys on the sale. To describe
  customers as they are now, or where they live, use `c_current_*`. Say which you used.

## Returns
- Amounts: `sr_return_amt`, `cr_return_amount` (note the different name) and
  `wr_return_amt`. Quantities: `*_return_quantity`.
- Store names are shown below; catalog and web use `cr_` and `wr_`. `sr_return_amt_inc_tax`
  = return amount + `sr_return_tax`. `sr_fee` is a return fee. `sr_net_loss` is what the
  business loses on the return. `sr_refunded_cash`, `sr_reversed_charge` and
  `sr_store_credit` (web: `wr_account_credit`) show how the customer was paid back;
  don't expect them to add up to the return amount.
- To match returns to sales lines, join on both the item and the order. Every return
  matches a sale:
  - Store: `sr_item_sk = ss_item_sk AND sr_ticket_number = ss_ticket_number`
  - Catalog: `cr_item_sk = cs_item_sk AND cr_order_number = cs_order_number`
  - Web: `wr_item_sk = ws_item_sk AND wr_order_number = ws_order_number`
- To calculate a return rate, start from sales and LEFT JOIN returns, so both figures
  cover the same sales. State whether it's based on amount or units.
- Return dates run later than sales dates. State whether a period is based on sold date
  or returned date.
- Some returns have no return date (1,005 store and 356 web returns; every catalog
  return has one). Only join returns to `date_dim` when filtering or grouping by return
  date. An inner join drops the undated returns, so "returned at any time" figures would
  be too low.

## Products
- `i_item_id` is the product's ID. A product can have several versions (1,800 rows, 900
  products), so group by `i_item_id` to report on products. Names and categories can
  differ between versions. `i_rec_end_date` is empty for the current version.
- Categories: Books, Children, Electronics, Home, Jewelry, Men, Music, Shoes, Sports,
  Women. Four items have no category. Each category has classes (`i_class`) and brands
  (`i_brand`).
- `i_current_price` is the price now, not what customers paid. Use the sales tables for
  prices paid.

## Values in other tables
- `customer_demographics`: `cd_gender` is F or M. `cd_marital_status` is D (divorced),
  M (married), S (single), U (unknown) or W (widowed). `cd_education_status`: Primary,
  Secondary, College, 2 yr Degree, 4 yr Degree, Advanced Degree, Unknown.
  `cd_credit_rating`: Good, High Risk, Low Risk, Unknown. `cd_purchase_estimate` is an
  estimated spending amount.
- `household_demographics`: `hd_buy_potential` is 0-500, 501-1000, 1001-5000,
  5001-10000, >10000 or Unknown. `hd_vehicle_count` of -1 means unknown.
- `income_band`: 20 bands of $10,000 each, from $0 to $200,000
  (`ib_lower_bound`, `ib_upper_bound`).
- `customer_address`: every address is in the United States or has no country.
  `ca_state` is a two-letter code. `ca_location_type`: apartment, condo, single family.
- `customer`: `c_preferred_cust_flag` is Y, N or empty. Names and email addresses are
  personal details; only fetch them if the question needs them.
- Customer names aren't unique: 222 first-and-last-name pairs belong to more than one
  customer, and 477 customers have no first or last name. To rank or count customers,
  group by `c_customer_sk` and add the name afterwards; never group by name.
- `ship_mode`: `sm_type` is REGULAR, EXPRESS, NEXT DAY, OVERNIGHT, TWO DAY or LIBRARY.
- `promotion`: most sales have a promotion key, so a key alone doesn't show that a
  promotion caused the sale. The key is empty on 4.5% of store lines, 0.5% of catalog
  lines and under 0.1% of web lines. The `p_channel_*` flags are all N or empty, so they can't
  show how a promotion was advertised.
- `inventory`: weekly stock levels, recorded on Thursdays from January 1998 to December
  2002, all in one warehouse. You can add stock across items on one date, but **never
  across dates**. Use one date or an average.

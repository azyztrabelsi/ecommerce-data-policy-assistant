# KPI dictionary

Data is historical Olist data (not a live store). Amounts are in Brazilian reais.
Dataset period: 4 September 2016 to 17 October 2018 (order purchase dates).

## Global rules
- Valid orders: every status except `canceled` and `unavailable`.
- Plain order counts include all statuses. Sales amounts and rankings of sellers or categories use valid orders only.
- The views v_item_sales and v_seller_performance contain valid orders only (not canceled, not unavailable). Ranking questions without a stated number return the top 10.
- Averages and rates by group (for example average review score by category) are computed on the rows that enter the average: only orders with a review count. A group needs at least 30 of them, and groups are ranked by the exact average, not a rounded one.
- Customers are counted with `customer_unique_id`, never `customer_id`
  (customer_id is created per order).
- Item price, freight value and payment value are different amounts and are never added together.
- Child tables (items, payments, reviews) are aggregated per order BEFORE joining.
- Review score: average per order first, then average across orders.
- Category: English name, else Portuguese name, else 'unknown' (LEFT JOIN on the translation table).

## KPIs and verified values
| KPI | Definition | Source | Verified value |
|---|---|---|---|
| Total orders | COUNT of rows in orders (all statuses) | orders | 99,441 |
| Valid orders | Orders not canceled or unavailable | orders | 98,207 (99,441 - 625 - 609) |
| Cancellation rate | Canceled orders / all orders | orders | 0.63% |
| Unique customers | COUNT(DISTINCT customer_unique_id) | customers | 96,096 |
| Repeat customers | customer_unique_id with more than 1 order | customers | 2,997 |
| Item sales, all statuses | SUM(price), excludes freight | order_items | 13,591,643.70 |
| Item sales, valid orders | SUM(price) of valid orders, excludes freight | v_item_sales | see Q3 and Q7 in docs/reference_results.md |
| Payment total | SUM(payment_value), all payment types | order_payments | about 16,008,872 (all statuses) |
| Late delivery rate | Delivered orders with delivery date after estimated date / delivered orders that have a delivery date | v_order_summary | 8.11% |
| Delivery time | Delivered date minus purchase date, in days, delivered orders only | v_order_summary | 12.5 days |
| Avg items per order | Items per valid order that has items | v_order_summary | 1.14 |
| Avg credit card installments | AVG(payment_installments), credit_card | order_payments | 3.51 |
| Seller order volume | COUNT(DISTINCT order_id) per seller, valid orders | v_seller_performance | see Q4 (top seller: 1,847 orders) |
| Average review score by category | One score per order, only reviewed orders, groups with at least 30 orders, ranked by the exact average | v_item_sales + v_order_summary | see Q6 (top category: books_general_interest, 4.50 over 501 orders) |

## Known data quirks
- No orders in November 2016, and only one tiny sale in December 2016. Early months are almost empty.
- About 775 orders have no items, one order has no payment row, and about 770 orders have no review.
- 547 orders have more than one review, and review_id is not unique.
- Reviews of canceled and unavailable orders are very low: including them lowers category averages (for example books_general_interest goes from 4.50 to 4.46).
- `payment_type = 'not_defined'` appears for 3 orders with payment value 0. These rows are kept as they are.
- One category is misspelled in the source data (`costruction_tools_tools`) and is kept unchanged.
- Payment total is higher than item sales plus freight because of installment interest and vouchers.
- Geolocation has duplicate rows per zip prefix, so `geolocation_clean` keeps one row per prefix.
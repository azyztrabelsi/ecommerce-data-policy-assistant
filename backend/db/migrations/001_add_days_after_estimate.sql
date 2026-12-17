BEGIN;

CREATE OR REPLACE VIEW public.v_order_summary AS
SELECT o.order_id,
       c.customer_unique_id,
       c.customer_state,
       o.order_status,
       o.order_purchase_timestamp,
       o.order_delivered_customer_date,
       o.order_estimated_delivery_date,
       (o.order_delivered_customer_date::date - o.order_purchase_timestamp::date) AS delivery_days,
       CASE WHEN o.order_delivered_customer_date IS NULL THEN NULL
            ELSE o.order_delivered_customer_date > o.order_estimated_delivery_date
       END AS is_late,
       i.item_count,
       i.items_total,
       i.freight_total,
       p.payment_total,
       r.review_score,
       (o.order_delivered_customer_date::date - o.order_estimated_delivery_date::date)
           AS days_after_estimate
FROM public.orders o
JOIN public.customers c ON c.customer_id = o.customer_id
LEFT JOIN (
    SELECT order_id, COUNT(*) AS item_count,
           SUM(price) AS items_total, SUM(freight_value) AS freight_total
    FROM public.order_items
    GROUP BY order_id
) i ON i.order_id = o.order_id
LEFT JOIN (
    SELECT order_id, SUM(payment_value) AS payment_total
    FROM public.order_payments
    GROUP BY order_id
) p ON p.order_id = o.order_id
LEFT JOIN (
    SELECT order_id, ROUND(AVG(review_score), 2) AS review_score
    FROM public.order_reviews
    GROUP BY order_id
) r ON r.order_id = o.order_id;

COMMIT;

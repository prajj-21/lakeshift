-- object_type: VIEW
-- Latest order per customer plus lifetime value. Window functions + QUALIFY + CASE.
CREATE OR REPLACE VIEW `acme-analytics.retail.v_customer_ltv` AS
SELECT
  c.customer_id,
  c.country,
  o.order_ts AS last_order_ts,
  SUM(o.total_amount) OVER (PARTITION BY c.customer_id) AS lifetime_value,
  CASE
    WHEN SUM(o.total_amount) OVER (PARTITION BY c.customer_id) > 5000 THEN 'platinum'
    WHEN SUM(o.total_amount) OVER (PARTITION BY c.customer_id) > 1000 THEN 'gold'
    ELSE 'standard'
  END AS value_band,
  DATE_DIFF(CURRENT_DATE(), DATE(o.order_ts), DAY) AS days_since_order
FROM `acme-analytics.retail.customers` AS c
JOIN `acme-analytics.retail.orders` AS o ON o.customer_id = c.customer_id
QUALIFY ROW_NUMBER() OVER (PARTITION BY c.customer_id ORDER BY o.order_ts DESC) = 1;

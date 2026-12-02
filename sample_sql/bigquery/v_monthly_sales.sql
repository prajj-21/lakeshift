-- object_type: VIEW
-- Monthly revenue by status. Converts cleanly apart from date-format review.
CREATE OR REPLACE VIEW `acme-analytics.retail.v_monthly_sales` AS
SELECT
  FORMAT_DATE('%Y-%m', DATE(o.order_ts)) AS sales_month,
  o.status,
  COUNT(DISTINCT o.order_id) AS orders,
  SUM(o.total_amount) AS revenue,
  SAFE_DIVIDE(SUM(o.total_amount), COUNT(DISTINCT o.customer_id)) AS revenue_per_customer
FROM `acme-analytics.retail.orders` AS o
WHERE o.status <> 'CANCELLED'
GROUP BY 1, 2;

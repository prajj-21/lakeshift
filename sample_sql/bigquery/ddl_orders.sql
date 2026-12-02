-- object_type: DDL
CREATE TABLE `acme-analytics.retail.orders` (
  order_id INT64 NOT NULL,
  customer_id INT64 NOT NULL,
  order_ts TIMESTAMP NOT NULL,
  status STRING NOT NULL,
  total_amount NUMERIC(12, 2) NOT NULL,
  store_location GEOGRAPHY
)
PARTITION BY DATE(order_ts)
CLUSTER BY customer_id;

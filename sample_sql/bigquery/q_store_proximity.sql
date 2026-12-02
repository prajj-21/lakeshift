-- object_type: QUERY
-- Geography functions and a BigQuery ML call: intentional blockers.
SELECT
  o.order_id,
  ST_DISTANCE(ST_GEOGFROMTEXT(o.store_location), ST_GEOGPOINT(-73.9857, 40.7484)) AS metres_from_hq,
  APPROX_TOP_COUNT(o.status, 3) AS top_statuses
FROM `acme-analytics.retail.orders` AS o
WHERE o.store_location IS NOT NULL
GROUP BY o.order_id, o.store_location;

SELECT * FROM ML.PREDICT(MODEL `acme-analytics.retail.churn_model`,
  (SELECT customer_id, country FROM `acme-analytics.retail.customers`));

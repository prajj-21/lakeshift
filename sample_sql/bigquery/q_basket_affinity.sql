-- object_type: QUERY
-- Product pairs bought together, by customer tag. UNNEST + STRUCT + nested subqueries + 4 joins.
SELECT tag, pair.a AS product_a, pair.b AS product_b, COUNT(*) AS together
FROM (
  SELECT c.customer_id, STRUCT(i1.product_id AS a, i2.product_id AS b) AS pair
  FROM `acme-analytics.retail.order_items` AS i1
  JOIN `acme-analytics.retail.order_items` AS i2
    ON i1.order_id = i2.order_id AND i1.product_id < i2.product_id
  JOIN `acme-analytics.retail.orders` AS o ON o.order_id = i1.order_id
  JOIN `acme-analytics.retail.customers` AS c ON c.customer_id = o.customer_id
  WHERE o.order_id IN (SELECT order_id FROM `acme-analytics.retail.orders` WHERE status = 'COMPLETE')
) AS pairs
CROSS JOIN UNNEST(
  (SELECT tags FROM `acme-analytics.retail.customers` AS cc WHERE cc.customer_id = pairs.customer_id)
) AS tag
GROUP BY 1, 2, 3
ORDER BY together DESC
LIMIT 100;

-- object_type: QUERY
-- Recursive CTE and generate_series.
WITH RECURSIVE months AS (
  SELECT date_trunc('month', min(close_date))::date AS m FROM public.opportunities
  UNION ALL
  SELECT (m + interval '1 month')::date FROM months WHERE m < date '2025-06-01'
)
SELECT months.m,
       count(o.opp_id) AS closed,
       sum(o.amount) AS amount,
       rank() OVER (ORDER BY sum(o.amount) DESC NULLS LAST) AS rank_by_amount
FROM months
LEFT JOIN public.opportunities o ON date_trunc('month', o.close_date) = months.m
GROUP BY months.m
ORDER BY months.m;

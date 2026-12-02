-- object_type: VIEW
CREATE OR REPLACE VIEW public.v_pipeline_summary AS
SELECT
  a.industry,
  date_trunc('quarter', o.close_date)::date AS close_quarter,
  count(*) FILTER (WHERE o.stage = 'won') AS won_deals,
  count(*) FILTER (WHERE o.stage NOT IN ('won', 'lost')) AS open_deals,
  COALESCE(sum(o.amount) FILTER (WHERE o.stage = 'won'), 0)::numeric(14,2) AS won_amount,
  a.settings ->> 'tier' AS account_tier
FROM public.opportunities o
JOIN public.accounts a ON a.account_id = o.account_id
GROUP BY 1, 2, 6;

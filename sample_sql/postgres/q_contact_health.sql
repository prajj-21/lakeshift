-- object_type: QUERY
SELECT
  a.name,
  count(DISTINCT c.contact_id) AS contacts,
  count(DISTINCT c.contact_id) FILTER (WHERE c.is_active) AS active_contacts,
  max(act.occurred_at) AS last_touch,
  CASE WHEN max(act.occurred_at) < now() - interval '60 days' THEN 'at risk' ELSE 'healthy' END AS health,
  crm_score(a.account_id) AS score
FROM public.accounts a
LEFT JOIN public.contacts c ON c.account_id = a.account_id
LEFT JOIN public.activities act ON act.contact_id = c.contact_id
GROUP BY a.account_id, a.name;

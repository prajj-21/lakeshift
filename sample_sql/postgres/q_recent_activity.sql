-- object_type: QUERY
-- DISTINCT ON + JSONB operators + ILIKE + interval arithmetic.
SELECT DISTINCT ON (c.contact_id)
  c.contact_id,
  c.email,
  act.activity_type,
  act.occurred_at,
  act.duration
FROM public.contacts c
JOIN public.activities act ON act.contact_id = c.contact_id
JOIN public.accounts a ON a.account_id = c.account_id
WHERE act.occurred_at > now() - interval '90 days'
  AND c.email ILIKE '%@client1%'
  AND a.settings @> '{"tier": "enterprise"}'
ORDER BY c.contact_id, act.occurred_at DESC;

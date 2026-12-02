-- object_type: PROCEDURE
CREATE OR REPLACE FUNCTION public.fn_close_opportunity(p_opp_id BIGINT, p_won BOOLEAN)
RETURNS VOID
LANGUAGE plpgsql
AS $$
BEGIN
  UPDATE public.opportunities
     SET stage = CASE WHEN p_won THEN 'won'::opp_stage ELSE 'lost'::opp_stage END,
         close_date = current_date
   WHERE opp_id = p_opp_id;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'Opportunity % not found', p_opp_id;
  END IF;
END;
$$;

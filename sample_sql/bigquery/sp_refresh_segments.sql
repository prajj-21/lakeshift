-- object_type: PROCEDURE
-- BigQuery scripting procedure. Requires redesign.
CREATE OR REPLACE PROCEDURE `acme-analytics.retail.sp_refresh_segments`(run_date DATE)
BEGIN
  DECLARE batch INT64 DEFAULT 0;
  LOOP
    SET batch = batch + 1;
    IF batch > 10 THEN LEAVE; END IF;
    INSERT INTO `acme-analytics.retail.customer_segments`
    SELECT customer_id, run_date, 'active' FROM `acme-analytics.retail.orders`
    WHERE MOD(customer_id, 10) = batch - 1;
  END LOOP;
END;

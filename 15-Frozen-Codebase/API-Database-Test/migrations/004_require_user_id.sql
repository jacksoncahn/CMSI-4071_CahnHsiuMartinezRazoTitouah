-- Make a missing user identity fail loudly on reads.
--
-- Observed on Neon (2026-11-02): the first Data API request after the compute
-- wakes from scale-to-zero can see auth.user_id() as NULL even with a valid
-- token. The write functions already refuse with "Sign-in required", but the
-- read policies compared owner_user_id to NULL and silently returned no rows,
-- so a user's simulations looked missing. The policies now call
-- api.current_user_id(), which raises instead, letting the client detect the
-- failure and retry.
--
-- api.current_user_id() is also callable as GET /rpc/current_user_id, so the
-- client can confirm its identity is visible to the database.
--
-- SECURITY DEFINER because `authenticated` has no USAGE on Neon's `auth`
-- schema, which a plpgsql call to auth.user_id() needs at run time. It takes
-- no input and only returns the caller's own ID.

CREATE FUNCTION api.current_user_id()
RETURNS text
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_user text := (SELECT auth.user_id());
BEGIN
  IF v_user IS NULL THEN
    RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'Sign-in required';
  END IF;
  RETURN v_user;
END;
$$;

REVOKE EXECUTE ON FUNCTION api.current_user_id() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION api.current_user_id() TO authenticated;

ALTER POLICY simulations_read_own
  ON public.simulations
  USING (owner_user_id = (SELECT api.current_user_id()));

ALTER POLICY simulation_versions_read_own
  ON public.simulation_versions
  USING (
    EXISTS (
      SELECT 1
      FROM public.simulations
      WHERE simulations.id = simulation_versions.simulation_id
        AND simulations.owner_user_id = (SELECT api.current_user_id())
    )
  );

-- After applying: refresh the Data API schema cache so /rpc/current_user_id
-- appears.

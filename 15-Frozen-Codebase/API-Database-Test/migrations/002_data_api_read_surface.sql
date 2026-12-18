-- Read-only Data API surface for simulations.
--
-- The Data API exposes only the `api` schema. Base tables stay in `public`,
-- which is not exposed; RLS on the base tables limits each signed-in user to
-- their own rows, and the security_invoker views below inherit that filter.
--
-- Not granted here: `auth` schema USAGE or EXECUTE on auth.user_id(). Neon owns
-- both, PUBLIC already has EXECUTE on the function, and policy evaluation does
-- not need schema USAGE.

CREATE SCHEMA api;

ALTER TABLE public.simulations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.simulation_versions ENABLE ROW LEVEL SECURITY;

CREATE POLICY simulations_read_own
  ON public.simulations
  FOR SELECT
  TO authenticated
  USING (owner_user_id = (SELECT auth.user_id()));

CREATE POLICY simulation_versions_read_own
  ON public.simulation_versions
  FOR SELECT
  TO authenticated
  USING (
    EXISTS (
      SELECT 1
      FROM public.simulations
      WHERE simulations.id = simulation_versions.simulation_id
        AND simulations.owner_user_id = (SELECT auth.user_id())
    )
  );

CREATE VIEW api.simulations
WITH (security_invoker = true)
AS
SELECT
  id,
  sim_name,
  status,
  current_version,
  gromacs_version,
  protein_id,
  protein_metadata_entry_id,
  protein_metadata_title,
  protein_metadata_deposited_atom_count,
  protein_metadata_experimental_method,
  protein_metadata_molecular_weight,
  protein_metadata_pdbx_database_id_doi,
  protein_metadata_citation_title,
  protein_metadata_pdbx_keywords,
  protein_metadata_initial_release_date,
  protein_metadata_revision_date,
  clean_protein,
  force_field,
  water_model,
  box_type,
  box_distance,
  positive_ion,
  negative_ion,
  solvent_group,
  ion_concentration,
  neutralize_system,
  use_gpu,
  equilibration_options,
  verification_temperature,
  verification_pressure,
  verification_system_volume,
  enable_max_ions_warning,
  max_ion_warnings,
  enable_max_minimization_warning,
  max_minimization_warnings,
  enable_max_equilibration_warning,
  max_equilibration_warnings,
  enable_run_simulation_warning,
  max_run_simulation_warnings,
  created_at,
  updated_at
FROM public.simulations;

CREATE VIEW api.simulation_versions
WITH (security_invoker = true)
AS
SELECT
  id,
  simulation_id,
  version_number,
  sim_name,
  gromacs_version,
  protein_id,
  protein_metadata_entry_id,
  protein_metadata_title,
  protein_metadata_deposited_atom_count,
  protein_metadata_experimental_method,
  protein_metadata_molecular_weight,
  protein_metadata_pdbx_database_id_doi,
  protein_metadata_citation_title,
  protein_metadata_pdbx_keywords,
  protein_metadata_initial_release_date,
  protein_metadata_revision_date,
  clean_protein,
  force_field,
  water_model,
  box_type,
  box_distance,
  positive_ion,
  negative_ion,
  solvent_group,
  ion_concentration,
  neutralize_system,
  use_gpu,
  equilibration_options,
  verification_temperature,
  verification_pressure,
  verification_system_volume,
  enable_max_ions_warning,
  max_ion_warnings,
  enable_max_minimization_warning,
  max_minimization_warnings,
  enable_max_equilibration_warning,
  max_equilibration_warnings,
  enable_run_simulation_warning,
  max_run_simulation_warnings,
  generated_script,
  script_generator_version,
  changed_step,
  change_summary,
  created_at
FROM public.simulation_versions;

-- security_invoker views check base-table privileges as the caller, so
-- `authenticated` needs SELECT on the tables; RLS still filters the rows.
GRANT SELECT ON public.simulations, public.simulation_versions TO authenticated;

GRANT USAGE ON SCHEMA api TO authenticated;
GRANT SELECT ON api.simulations, api.simulation_versions TO authenticated;

-- After applying: set the Data API's exposed schemas to ["api"] only
-- (remove "public"), which also refreshes the schema cache.

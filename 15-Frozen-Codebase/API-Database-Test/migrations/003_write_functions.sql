-- Write path for simulations through the Data API, with draft support.
--
-- Clients write only by calling api.create_simulation and api.update_simulation
-- (POST /rpc/<name>). `authenticated` gets no INSERT/UPDATE on any table, so
-- these SECURITY DEFINER functions are the only write path. They run as the
-- table owner, which bypasses RLS, so each one checks ownership itself using
-- auth.user_id(); ownership is never taken from the request.
--
-- Drafts: every setting except sim_name may be NULL. CHECK constraints still
-- validate every value that is present. is_complete is computed by the
-- database and is true only when all required settings are filled in.
--
-- status is reserved for a future job runner; nothing here sets it.
--
-- Settings are the source of truth. generated_script is an optional copy made
-- by the client for the owner's own download. It is untrusted: never execute
-- it on shared hardware. A future job runner must regenerate the script from
-- the stored settings with trusted code, and only for is_complete rows.

-- New functions are no longer executable by PUBLIC by default; each function
-- must be granted explicitly.
ALTER DEFAULT PRIVILEGES FOR ROLE neondb_owner
  REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;

-- Helpers live here; this schema is not exposed by the Data API.
CREATE SCHEMA private;

-- Recreated below without changed_step.
DROP VIEW api.simulation_versions;

-- Drafts: settings become optional on both tables.
ALTER TABLE public.simulations
  ALTER COLUMN gromacs_version DROP NOT NULL,
  ALTER COLUMN protein_id DROP NOT NULL,
  ALTER COLUMN clean_protein DROP NOT NULL,
  ALTER COLUMN force_field DROP NOT NULL,
  ALTER COLUMN water_model DROP NOT NULL,
  ALTER COLUMN box_type DROP NOT NULL,
  ALTER COLUMN box_distance DROP NOT NULL,
  ALTER COLUMN positive_ion DROP NOT NULL,
  ALTER COLUMN negative_ion DROP NOT NULL,
  ALTER COLUMN solvent_group DROP NOT NULL,
  ALTER COLUMN neutralize_system DROP NOT NULL,
  ALTER COLUMN use_gpu DROP NOT NULL,
  ALTER COLUMN equilibration_options DROP NOT NULL,
  ALTER COLUMN verification_temperature DROP NOT NULL,
  ALTER COLUMN verification_pressure DROP NOT NULL,
  ALTER COLUMN verification_system_volume DROP NOT NULL,
  ALTER COLUMN enable_max_ions_warning DROP NOT NULL,
  ALTER COLUMN enable_max_minimization_warning DROP NOT NULL,
  ALTER COLUMN enable_max_equilibration_warning DROP NOT NULL,
  ALTER COLUMN enable_run_simulation_warning DROP NOT NULL;

ALTER TABLE public.simulation_versions
  ALTER COLUMN gromacs_version DROP NOT NULL,
  ALTER COLUMN protein_id DROP NOT NULL,
  ALTER COLUMN clean_protein DROP NOT NULL,
  ALTER COLUMN force_field DROP NOT NULL,
  ALTER COLUMN water_model DROP NOT NULL,
  ALTER COLUMN box_type DROP NOT NULL,
  ALTER COLUMN box_distance DROP NOT NULL,
  ALTER COLUMN positive_ion DROP NOT NULL,
  ALTER COLUMN negative_ion DROP NOT NULL,
  ALTER COLUMN solvent_group DROP NOT NULL,
  ALTER COLUMN neutralize_system DROP NOT NULL,
  ALTER COLUMN use_gpu DROP NOT NULL,
  ALTER COLUMN equilibration_options DROP NOT NULL,
  ALTER COLUMN verification_temperature DROP NOT NULL,
  ALTER COLUMN verification_pressure DROP NOT NULL,
  ALTER COLUMN verification_system_volume DROP NOT NULL,
  ALTER COLUMN enable_max_ions_warning DROP NOT NULL,
  ALTER COLUMN enable_max_minimization_warning DROP NOT NULL,
  ALTER COLUMN enable_max_equilibration_warning DROP NOT NULL,
  ALTER COLUMN enable_run_simulation_warning DROP NOT NULL;

-- Allowed values and new formats, on both tables. The force-field and
-- water-model lists mirror the MD Gooey frontend, which offers amber03 with
-- every water model. Every value stored must be safe for a future job runner
-- to read: protein_id and sim_name are restricted to characters that cannot
-- break out of a shell command.
ALTER TABLE public.simulations
  DROP CONSTRAINT simulations_force_field_check,
  DROP CONSTRAINT simulations_check,
  ADD CONSTRAINT simulations_force_field_check
    CHECK (force_field IN (
      'amber03', 'amber94', 'amber96', 'amber99', 'amber99sb',
      'amber99sb-ildn', 'ambergs', 'charmm27', 'gromos43a1', 'gromos43a2',
      'gromos45a3', 'gromos53a5', 'gromos53a6', 'gromos54a7', 'oplsaa'
    )),
  ADD CONSTRAINT simulations_force_field_water_model_check
    CHECK (
      force_field = 'amber03'
      OR (
        force_field IN (
          'amber94', 'amber96', 'amber99', 'amber99sb', 'amber99sb-ildn',
          'ambergs'
        )
        AND water_model IN (
          'None', 'spc', 'spce', 'tip3p', 'tip4p', 'tip4pew', 'tip5p'
        )
      )
      OR (
        force_field = 'charmm27'
        AND water_model IN (
          'None', 'tip3p', 'tip4p', 'TIPS3P', 'tip5p', 'spc', 'spce'
        )
      )
      OR (
        force_field IN (
          'gromos43a1', 'gromos43a2', 'gromos45a3',
          'gromos53a5', 'gromos53a6', 'gromos54a7'
        )
        AND water_model IN ('None', 'spc', 'spce')
      )
      OR (
        force_field = 'oplsaa'
        AND water_model IN (
          'None', 'tip4p', 'tip4pew', 'tip3p', 'tip5p',
          'tip5pe', 'spc', 'spce'
        )
      )
    ),
  ADD CONSTRAINT simulations_protein_id_format_check
    CHECK (protein_id ~ '^[1-9][A-Za-z0-9]{3}$'),
  ADD CONSTRAINT simulations_sim_name_check
    CHECK (sim_name ~ '^[A-Za-z0-9 _.-]{1,100}$'),
  ADD CONSTRAINT simulations_box_distance_check
    CHECK (box_distance > 0),
  ADD CONSTRAINT simulations_protein_metadata_length_check
    CHECK (
      char_length(protein_metadata_entry_id) <= 200
      AND char_length(protein_metadata_title) <= 1000
      AND char_length(protein_metadata_experimental_method) <= 200
      AND char_length(protein_metadata_pdbx_database_id_doi) <= 200
      AND char_length(protein_metadata_citation_title) <= 1000
      AND char_length(protein_metadata_initial_release_date) <= 50
      AND char_length(protein_metadata_revision_date) <= 50
      AND cardinality(protein_metadata_pdbx_keywords) <= 100
      AND char_length(array_to_string(protein_metadata_pdbx_keywords, ',')) <= 10000
    ),
  ADD COLUMN is_complete boolean GENERATED ALWAYS AS (
    gromacs_version IS NOT NULL
    AND protein_id IS NOT NULL
    AND clean_protein IS NOT NULL
    AND force_field IS NOT NULL
    AND water_model IS NOT NULL
    AND box_type IS NOT NULL
    AND box_distance IS NOT NULL
    AND positive_ion IS NOT NULL
    AND negative_ion IS NOT NULL
    AND solvent_group IS NOT NULL
    AND neutralize_system IS NOT NULL
    AND use_gpu IS NOT NULL
    AND equilibration_options IS NOT NULL
    AND verification_temperature IS NOT NULL
    AND verification_pressure IS NOT NULL
    AND verification_system_volume IS NOT NULL
    AND enable_max_ions_warning IS NOT NULL
    AND enable_max_minimization_warning IS NOT NULL
    AND enable_max_equilibration_warning IS NOT NULL
    AND enable_run_simulation_warning IS NOT NULL
  ) STORED;

ALTER TABLE public.simulation_versions
  DROP CONSTRAINT simulation_versions_force_field_check,
  DROP CONSTRAINT simulation_versions_check,
  DROP COLUMN changed_step,
  ADD COLUMN changed_fields text[],
  ALTER COLUMN generated_script DROP NOT NULL,
  ALTER COLUMN script_generator_version DROP NOT NULL,
  ADD CONSTRAINT simulation_versions_force_field_check
    CHECK (force_field IN (
      'amber03', 'amber94', 'amber96', 'amber99', 'amber99sb',
      'amber99sb-ildn', 'ambergs', 'charmm27', 'gromos43a1', 'gromos43a2',
      'gromos45a3', 'gromos53a5', 'gromos53a6', 'gromos54a7', 'oplsaa'
    )),
  ADD CONSTRAINT simulation_versions_force_field_water_model_check
    CHECK (
      force_field = 'amber03'
      OR (
        force_field IN (
          'amber94', 'amber96', 'amber99', 'amber99sb', 'amber99sb-ildn',
          'ambergs'
        )
        AND water_model IN (
          'None', 'spc', 'spce', 'tip3p', 'tip4p', 'tip4pew', 'tip5p'
        )
      )
      OR (
        force_field = 'charmm27'
        AND water_model IN (
          'None', 'tip3p', 'tip4p', 'TIPS3P', 'tip5p', 'spc', 'spce'
        )
      )
      OR (
        force_field IN (
          'gromos43a1', 'gromos43a2', 'gromos45a3',
          'gromos53a5', 'gromos53a6', 'gromos54a7'
        )
        AND water_model IN ('None', 'spc', 'spce')
      )
      OR (
        force_field = 'oplsaa'
        AND water_model IN (
          'None', 'tip4p', 'tip4pew', 'tip3p', 'tip5p',
          'tip5pe', 'spc', 'spce'
        )
      )
    ),
  ADD CONSTRAINT simulation_versions_protein_id_format_check
    CHECK (protein_id ~ '^[1-9][A-Za-z0-9]{3}$'),
  ADD CONSTRAINT simulation_versions_sim_name_check
    CHECK (sim_name ~ '^[A-Za-z0-9 _.-]{1,100}$'),
  ADD CONSTRAINT simulation_versions_box_distance_check
    CHECK (box_distance > 0),
  ADD CONSTRAINT simulation_versions_protein_metadata_length_check
    CHECK (
      char_length(protein_metadata_entry_id) <= 200
      AND char_length(protein_metadata_title) <= 1000
      AND char_length(protein_metadata_experimental_method) <= 200
      AND char_length(protein_metadata_pdbx_database_id_doi) <= 200
      AND char_length(protein_metadata_citation_title) <= 1000
      AND char_length(protein_metadata_initial_release_date) <= 50
      AND char_length(protein_metadata_revision_date) <= 50
      AND cardinality(protein_metadata_pdbx_keywords) <= 100
      AND char_length(array_to_string(protein_metadata_pdbx_keywords, ',')) <= 10000
    ),
  ADD CONSTRAINT simulation_versions_script_pair_check
    CHECK ((generated_script IS NULL) = (script_generator_version IS NULL)),
  ADD CONSTRAINT simulation_versions_script_length_check
    CHECK (char_length(generated_script) <= 200000
      AND char_length(script_generator_version) <= 50),
  ADD CONSTRAINT simulation_versions_change_summary_length_check
    CHECK (char_length(change_summary) <= 500),
  ADD COLUMN is_complete boolean GENERATED ALWAYS AS (
    gromacs_version IS NOT NULL
    AND protein_id IS NOT NULL
    AND clean_protein IS NOT NULL
    AND force_field IS NOT NULL
    AND water_model IS NOT NULL
    AND box_type IS NOT NULL
    AND box_distance IS NOT NULL
    AND positive_ion IS NOT NULL
    AND negative_ion IS NOT NULL
    AND solvent_group IS NOT NULL
    AND neutralize_system IS NOT NULL
    AND use_gpu IS NOT NULL
    AND equilibration_options IS NOT NULL
    AND verification_temperature IS NOT NULL
    AND verification_pressure IS NOT NULL
    AND verification_system_volume IS NOT NULL
    AND enable_max_ions_warning IS NOT NULL
    AND enable_max_minimization_warning IS NOT NULL
    AND enable_max_equilibration_warning IS NOT NULL
    AND enable_run_simulation_warning IS NOT NULL
  ) STORED;

COMMENT ON COLUMN public.simulation_versions.generated_script IS
  'Client-generated copy for the owner''s download only. Untrusted: never '
  'execute on shared hardware; regenerate from settings with trusted code.';

COMMENT ON COLUMN public.simulations.status IS
  'Reserved for a future job runner. Not set by client-callable functions.';

-- Read views gain is_complete; versions swap changed_step for changed_fields.
CREATE OR REPLACE VIEW api.simulations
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
  updated_at,
  is_complete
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
  changed_fields,
  change_summary,
  is_complete,
  created_at
FROM public.simulation_versions;

GRANT SELECT ON api.simulation_versions TO authenticated;

-- Applies settings to a simulation row. A key that is present sets its
-- column (JSON null or "" clears it); a key that is absent leaves the column
-- unchanged. proteinMetadata and verificationParams replace all of their
-- columns together. Keys use the camelCase shape of
-- simulationParamsDraftSchema in src/schemas/simulation.ts, plus simName.
-- Callers must check ownership first.
CREATE FUNCTION private.apply_settings(
  p_simulation_id uuid,
  p_settings jsonb
)
RETURNS void
LANGUAGE plpgsql
SET search_path = ''
AS $$
DECLARE
  v_allowed text[] := ARRAY[
    'simName', 'gromacsVersion', 'proteinId', 'proteinMetadata',
    'cleanProtein', 'forceField', 'waterModel', 'boxType', 'boxDistance',
    'positiveIon', 'negativeIon', 'solventGroup', 'ionConcentration',
    'neutralizeSystem', 'useGpu', 'equilibrationOptions', 'verificationParams',
    'enableMaxIonsWarning', 'maxIonWarnings', 'enableMaxMinimizationWarning',
    'maxMinimizationWarnings', 'enableMaxEquilibrationWarning',
    'maxEquilibrationWarnings', 'enableRunSimulationWarning',
    'maxRunSimulationWarnings'
  ];
  v_unknown text;
  v_metadata jsonb;
  v_verification jsonb;
BEGIN
  IF jsonb_typeof(p_settings) IS DISTINCT FROM 'object' THEN
    RAISE EXCEPTION USING ERRCODE = '22023', MESSAGE = 'settings must be an object';
  END IF;

  SELECT string_agg(k, ', ' ORDER BY k) INTO v_unknown
  FROM jsonb_object_keys(p_settings) AS k
  WHERE k <> ALL (v_allowed);

  IF v_unknown IS NOT NULL THEN
    RAISE EXCEPTION USING ERRCODE = '22023',
      MESSAGE = format('Unknown settings: %s', v_unknown);
  END IF;

  v_metadata := CASE WHEN jsonb_typeof(p_settings -> 'proteinMetadata') = 'object'
    THEN p_settings -> 'proteinMetadata' END;
  v_verification := CASE WHEN jsonb_typeof(p_settings -> 'verificationParams') = 'object'
    THEN p_settings -> 'verificationParams' END;

  UPDATE public.simulations AS s
  SET
    sim_name = CASE WHEN p_settings ? 'simName'
      THEN p_settings ->> 'simName' ELSE s.sim_name END,
    gromacs_version = CASE WHEN p_settings ? 'gromacsVersion'
      THEN NULLIF(p_settings ->> 'gromacsVersion', '') ELSE s.gromacs_version END,
    protein_id = CASE WHEN p_settings ? 'proteinId'
      THEN NULLIF(p_settings ->> 'proteinId', '') ELSE s.protein_id END,
    protein_metadata_entry_id = CASE WHEN p_settings ? 'proteinMetadata'
      THEN v_metadata ->> 'entryId' ELSE s.protein_metadata_entry_id END,
    protein_metadata_title = CASE WHEN p_settings ? 'proteinMetadata'
      THEN v_metadata ->> 'title' ELSE s.protein_metadata_title END,
    protein_metadata_deposited_atom_count = CASE WHEN p_settings ? 'proteinMetadata'
      THEN (v_metadata ->> 'deposited_atom_count')::integer
      ELSE s.protein_metadata_deposited_atom_count END,
    protein_metadata_experimental_method = CASE WHEN p_settings ? 'proteinMetadata'
      THEN v_metadata ->> 'experimental_method'
      ELSE s.protein_metadata_experimental_method END,
    protein_metadata_molecular_weight = CASE WHEN p_settings ? 'proteinMetadata'
      THEN (v_metadata ->> 'molecular_weight')::double precision
      ELSE s.protein_metadata_molecular_weight END,
    protein_metadata_pdbx_database_id_doi = CASE WHEN p_settings ? 'proteinMetadata'
      THEN v_metadata ->> 'pdbx_database_id_DOI'
      ELSE s.protein_metadata_pdbx_database_id_doi END,
    protein_metadata_citation_title = CASE WHEN p_settings ? 'proteinMetadata'
      THEN v_metadata ->> 'citation_title' ELSE s.protein_metadata_citation_title END,
    protein_metadata_pdbx_keywords = CASE WHEN p_settings ? 'proteinMetadata'
      THEN CASE WHEN jsonb_typeof(v_metadata -> 'pdbx_keywords') = 'array'
        THEN ARRAY(SELECT jsonb_array_elements_text(v_metadata -> 'pdbx_keywords'))
      END
      ELSE s.protein_metadata_pdbx_keywords END,
    protein_metadata_initial_release_date = CASE WHEN p_settings ? 'proteinMetadata'
      THEN v_metadata ->> 'initial_release_date'
      ELSE s.protein_metadata_initial_release_date END,
    protein_metadata_revision_date = CASE WHEN p_settings ? 'proteinMetadata'
      THEN v_metadata ->> 'revision_date' ELSE s.protein_metadata_revision_date END,
    clean_protein = CASE WHEN p_settings ? 'cleanProtein'
      THEN (p_settings ->> 'cleanProtein')::boolean ELSE s.clean_protein END,
    force_field = CASE WHEN p_settings ? 'forceField'
      THEN NULLIF(p_settings ->> 'forceField', '') ELSE s.force_field END,
    water_model = CASE WHEN p_settings ? 'waterModel'
      THEN NULLIF(p_settings ->> 'waterModel', '') ELSE s.water_model END,
    box_type = CASE WHEN p_settings ? 'boxType'
      THEN NULLIF(p_settings ->> 'boxType', '') ELSE s.box_type END,
    box_distance = CASE WHEN p_settings ? 'boxDistance'
      THEN (p_settings ->> 'boxDistance')::double precision ELSE s.box_distance END,
    positive_ion = CASE WHEN p_settings ? 'positiveIon'
      THEN NULLIF(p_settings ->> 'positiveIon', '') ELSE s.positive_ion END,
    negative_ion = CASE WHEN p_settings ? 'negativeIon'
      THEN NULLIF(p_settings ->> 'negativeIon', '') ELSE s.negative_ion END,
    solvent_group = CASE WHEN p_settings ? 'solventGroup'
      THEN NULLIF(p_settings ->> 'solventGroup', '') ELSE s.solvent_group END,
    ion_concentration = CASE WHEN p_settings ? 'ionConcentration'
      THEN (p_settings ->> 'ionConcentration')::double precision
      ELSE s.ion_concentration END,
    neutralize_system = CASE WHEN p_settings ? 'neutralizeSystem'
      THEN (p_settings ->> 'neutralizeSystem')::boolean ELSE s.neutralize_system END,
    use_gpu = CASE WHEN p_settings ? 'useGpu'
      THEN (p_settings ->> 'useGpu')::boolean ELSE s.use_gpu END,
    equilibration_options = CASE WHEN p_settings ? 'equilibrationOptions'
      THEN NULLIF(p_settings ->> 'equilibrationOptions', '')
      ELSE s.equilibration_options END,
    verification_temperature = CASE WHEN p_settings ? 'verificationParams'
      THEN (v_verification ->> 'temperature')::boolean
      ELSE s.verification_temperature END,
    verification_pressure = CASE WHEN p_settings ? 'verificationParams'
      THEN (v_verification ->> 'pressure')::boolean ELSE s.verification_pressure END,
    verification_system_volume = CASE WHEN p_settings ? 'verificationParams'
      THEN (v_verification ->> 'system_volume')::boolean
      ELSE s.verification_system_volume END,
    enable_max_ions_warning = CASE WHEN p_settings ? 'enableMaxIonsWarning'
      THEN (p_settings ->> 'enableMaxIonsWarning')::boolean
      ELSE s.enable_max_ions_warning END,
    max_ion_warnings = CASE WHEN p_settings ? 'maxIonWarnings'
      THEN (p_settings ->> 'maxIonWarnings')::integer ELSE s.max_ion_warnings END,
    enable_max_minimization_warning = CASE WHEN p_settings ? 'enableMaxMinimizationWarning'
      THEN (p_settings ->> 'enableMaxMinimizationWarning')::boolean
      ELSE s.enable_max_minimization_warning END,
    max_minimization_warnings = CASE WHEN p_settings ? 'maxMinimizationWarnings'
      THEN (p_settings ->> 'maxMinimizationWarnings')::integer
      ELSE s.max_minimization_warnings END,
    enable_max_equilibration_warning = CASE WHEN p_settings ? 'enableMaxEquilibrationWarning'
      THEN (p_settings ->> 'enableMaxEquilibrationWarning')::boolean
      ELSE s.enable_max_equilibration_warning END,
    max_equilibration_warnings = CASE WHEN p_settings ? 'maxEquilibrationWarnings'
      THEN (p_settings ->> 'maxEquilibrationWarnings')::integer
      ELSE s.max_equilibration_warnings END,
    enable_run_simulation_warning = CASE WHEN p_settings ? 'enableRunSimulationWarning'
      THEN (p_settings ->> 'enableRunSimulationWarning')::boolean
      ELSE s.enable_run_simulation_warning END,
    max_run_simulation_warnings = CASE WHEN p_settings ? 'maxRunSimulationWarnings'
      THEN (p_settings ->> 'maxRunSimulationWarnings')::integer
      ELSE s.max_run_simulation_warnings END
  WHERE s.id = p_simulation_id;
END;
$$;

-- Copies a simulation's current settings into a new immutable version row
-- numbered current_version.
CREATE FUNCTION private.snapshot_version(
  p_simulation_id uuid,
  p_generated_script text,
  p_script_generator_version text,
  p_changed_fields text[],
  p_change_summary text
)
RETURNS void
LANGUAGE sql
SET search_path = ''
AS $$
  INSERT INTO public.simulation_versions (
    simulation_id, version_number,
    sim_name, gromacs_version, protein_id,
    protein_metadata_entry_id, protein_metadata_title,
    protein_metadata_deposited_atom_count, protein_metadata_experimental_method,
    protein_metadata_molecular_weight, protein_metadata_pdbx_database_id_doi,
    protein_metadata_citation_title, protein_metadata_pdbx_keywords,
    protein_metadata_initial_release_date, protein_metadata_revision_date,
    clean_protein, force_field, water_model, box_type, box_distance,
    positive_ion, negative_ion, solvent_group, ion_concentration,
    neutralize_system, use_gpu, equilibration_options,
    verification_temperature, verification_pressure, verification_system_volume,
    enable_max_ions_warning, max_ion_warnings,
    enable_max_minimization_warning, max_minimization_warnings,
    enable_max_equilibration_warning, max_equilibration_warnings,
    enable_run_simulation_warning, max_run_simulation_warnings,
    generated_script, script_generator_version, changed_fields, change_summary
  )
  SELECT
    id, current_version,
    sim_name, gromacs_version, protein_id,
    protein_metadata_entry_id, protein_metadata_title,
    protein_metadata_deposited_atom_count, protein_metadata_experimental_method,
    protein_metadata_molecular_weight, protein_metadata_pdbx_database_id_doi,
    protein_metadata_citation_title, protein_metadata_pdbx_keywords,
    protein_metadata_initial_release_date, protein_metadata_revision_date,
    clean_protein, force_field, water_model, box_type, box_distance,
    positive_ion, negative_ion, solvent_group, ion_concentration,
    neutralize_system, use_gpu, equilibration_options,
    verification_temperature, verification_pressure, verification_system_volume,
    enable_max_ions_warning, max_ion_warnings,
    enable_max_minimization_warning, max_minimization_warnings,
    enable_max_equilibration_warning, max_equilibration_warnings,
    enable_run_simulation_warning, max_run_simulation_warnings,
    p_generated_script, p_script_generator_version, p_changed_fields, p_change_summary
  FROM public.simulations
  WHERE id = p_simulation_id;
$$;

-- Creates a simulation owned by the caller plus its immutable version 1.
-- settings may be partial (a draft) and must not contain simName.
-- Returns {"id": ..., "version": 1, "is_complete": ...}.
CREATE FUNCTION api.create_simulation(
  sim_name text,
  settings jsonb DEFAULT '{}'::jsonb,
  generated_script text DEFAULT NULL,
  script_generator_version text DEFAULT NULL
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_user text := (SELECT auth.user_id());
  v_id uuid;
  v_is_complete boolean;
BEGIN
  IF v_user IS NULL THEN
    RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'Sign-in required';
  END IF;

  IF create_simulation.settings ? 'simName' THEN
    RAISE EXCEPTION USING ERRCODE = '22023',
      MESSAGE = 'Pass the name as sim_name, not inside settings';
  END IF;

  INSERT INTO public.simulations (owner_user_id, sim_name)
  VALUES (v_user, create_simulation.sim_name)
  RETURNING id INTO v_id;

  PERFORM private.apply_settings(v_id, create_simulation.settings);

  PERFORM private.snapshot_version(
    v_id,
    create_simulation.generated_script,
    create_simulation.script_generator_version,
    NULL,
    NULL
  );

  SELECT s.is_complete INTO v_is_complete
  FROM public.simulations AS s
  WHERE s.id = v_id;

  RETURN jsonb_build_object('id', v_id, 'version', 1, 'is_complete', v_is_complete);
END;
$$;

-- Applies changes to the caller's simulation and records a new immutable
-- version. changes may include simName and any setting; absent keys are left
-- unchanged and null clears a setting. Fails with 409 if expected_version is
-- stale and 404 if the simulation is missing or not the caller's.
-- Returns {"id": ..., "version": <new version>, "is_complete": ...}.
CREATE FUNCTION api.update_simulation(
  simulation_id uuid,
  expected_version integer,
  changes jsonb,
  generated_script text DEFAULT NULL,
  script_generator_version text DEFAULT NULL
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
  v_user text := (SELECT auth.user_id());
  v_changed text[];
  v_new_version integer;
  v_is_complete boolean;
BEGIN
  IF v_user IS NULL THEN
    RAISE EXCEPTION USING ERRCODE = '42501', MESSAGE = 'Sign-in required';
  END IF;

  IF jsonb_typeof(update_simulation.changes) IS DISTINCT FROM 'object'
    OR update_simulation.changes = '{}'::jsonb THEN
    RAISE EXCEPTION USING ERRCODE = '22023',
      MESSAGE = 'changes must be a non-empty object';
  END IF;

  -- Claims the next version number; a concurrent edit with the same
  -- expected_version waits on the row lock and then matches no row.
  UPDATE public.simulations AS s
  SET current_version = s.current_version + 1, updated_at = now()
  WHERE s.id = update_simulation.simulation_id
    AND s.owner_user_id = v_user
    AND s.current_version = update_simulation.expected_version
  RETURNING s.current_version INTO v_new_version;

  IF v_new_version IS NULL THEN
    IF EXISTS (
      SELECT 1 FROM public.simulations AS s
      WHERE s.id = update_simulation.simulation_id
        AND s.owner_user_id = v_user
    ) THEN
      RAISE EXCEPTION USING ERRCODE = 'PT409',
        MESSAGE = 'Simulation has a newer version; reload and try again';
    END IF;
    RAISE EXCEPTION USING ERRCODE = 'PT404', MESSAGE = 'Simulation not found';
  END IF;

  PERFORM private.apply_settings(update_simulation.simulation_id, update_simulation.changes);

  SELECT array_agg(k ORDER BY k) INTO v_changed
  FROM jsonb_object_keys(update_simulation.changes) AS k;

  PERFORM private.snapshot_version(
    update_simulation.simulation_id,
    update_simulation.generated_script,
    update_simulation.script_generator_version,
    v_changed,
    left('Changed ' || array_to_string(v_changed, ', '), 500)
  );

  SELECT s.is_complete INTO v_is_complete
  FROM public.simulations AS s
  WHERE s.id = update_simulation.simulation_id;

  RETURN jsonb_build_object(
    'id', update_simulation.simulation_id,
    'version', v_new_version,
    'is_complete', v_is_complete
  );
END;
$$;

REVOKE EXECUTE ON FUNCTION private.apply_settings(uuid, jsonb) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION private.snapshot_version(uuid, text, text, text[], text) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION api.create_simulation(text, jsonb, text, text) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION api.update_simulation(uuid, integer, jsonb, text, text) FROM PUBLIC;

GRANT EXECUTE ON FUNCTION api.create_simulation(text, jsonb, text, text) TO authenticated;
GRANT EXECUTE ON FUNCTION api.update_simulation(uuid, integer, jsonb, text, text) TO authenticated;

-- After applying: refresh the Data API schema cache so the functions and view
-- changes appear.

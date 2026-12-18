-- Run settings for generating .mdp files, and a density check.
--
-- Decision (2026-12-02, docs/mdp-proposal.md): MD Gooey generates the five
-- .mdp files (ions, minim, nvt, npt, md) from saved settings with trusted
-- code; .mdp text is never stored or accepted from the client. These columns
-- are the settings the generator reads. Values the generator derives
-- (velocity generation and continuation, file names, coupling groups) are not
-- settings.
--
-- Defaults and allowed ranges are assumptions for the proof of concept, to be
-- reviewed with Dr. Alavi after a demo. They follow the 2018 GROMACS lysozyme
-- tutorial. Keep them in sync with mdpDefaults and the Zod rules in
-- src/schemas/simulation.ts.
--
-- simulations: the new columns have DEFAULTs, so existing rows and rows
-- created without these keys get the defaults and stay complete. A client may
-- still clear one with null, which makes the simulation incomplete.
-- cutoff_nm is the exception: NULL means "use the force field's cutoff", and
-- it does not count toward is_complete.
--
-- simulation_versions: no DEFAULTs. Versions saved before this migration keep
-- NULL, because those settings did not exist then; snapshot_version copies
-- the values into new versions.
--
-- verification_density joins the verification group (verificationParams
-- .density). It is optional and does not count toward is_complete.
--
-- Shared-hardware limit: production runs are capped at 50 million steps
-- (production_length_ns * 1e6 / time_step_fs).
--
-- is_complete is a generated column, so it is dropped and re-added with the
-- new settings; the read views depend on it and are recreated.

DROP VIEW api.simulations;
DROP VIEW api.simulation_versions;

ALTER TABLE public.simulations
  ADD COLUMN temperature_k double precision DEFAULT 300
    CHECK (temperature_k BETWEEN 200 AND 500),
  ADD COLUMN pressure_bar double precision DEFAULT 1
    CHECK (pressure_bar > 0 AND pressure_bar <= 1000),
  ADD COLUMN nvt_length_ps double precision DEFAULT 100
    CHECK (nvt_length_ps > 0 AND nvt_length_ps <= 10000),
  ADD COLUMN npt_length_ps double precision DEFAULT 100
    CHECK (npt_length_ps > 0 AND npt_length_ps <= 10000),
  ADD COLUMN production_length_ns double precision DEFAULT 1
    CHECK (production_length_ns > 0 AND production_length_ns <= 100),
  ADD COLUMN frame_interval_ps double precision DEFAULT 10
    CHECK (frame_interval_ps BETWEEN 1 AND 1000),
  ADD COLUMN time_step_fs double precision DEFAULT 2
    CHECK (time_step_fs BETWEEN 0.5 AND 2),
  ADD COLUMN bond_constraints text DEFAULT 'h-bonds'
    CHECK (bond_constraints IN ('h-bonds', 'all-bonds', 'none')),
  ADD COLUMN minimization_algorithm text DEFAULT 'steep'
    CHECK (minimization_algorithm IN ('steep', 'cg')),
  ADD COLUMN minimization_force_tolerance double precision DEFAULT 1000
    CHECK (minimization_force_tolerance BETWEEN 1 AND 100000),
  ADD COLUMN minimization_max_steps integer DEFAULT 50000
    CHECK (minimization_max_steps BETWEEN 1 AND 1000000),
  ADD COLUMN thermostat text DEFAULT 'V-rescale'
    CHECK (thermostat IN ('V-rescale', 'nose-hoover')),
  ADD COLUMN thermostat_tau_ps double precision DEFAULT 0.1
    CHECK (thermostat_tau_ps BETWEEN 0.01 AND 10),
  ADD COLUMN barostat text DEFAULT 'C-rescale'
    CHECK (barostat IN ('C-rescale', 'Parrinello-Rahman')),
  ADD COLUMN barostat_tau_ps double precision DEFAULT 2
    CHECK (barostat_tau_ps BETWEEN 0.1 AND 20),
  ADD COLUMN compressibility double precision DEFAULT 4.5e-5
    CHECK (compressibility > 0 AND compressibility <= 1e-3),
  ADD COLUMN restrain_protein boolean DEFAULT true,
  ADD COLUMN energy_interval_ps double precision DEFAULT 10
    CHECK (energy_interval_ps BETWEEN 1 AND 1000),
  ADD COLUMN cutoff_nm double precision
    CHECK (cutoff_nm BETWEEN 0.8 AND 1.6),
  ADD COLUMN verification_density boolean,
  ADD CONSTRAINT simulations_production_steps_check
    CHECK (production_length_ns * 1000000 / time_step_fs <= 50000000),
  DROP COLUMN is_complete;

ALTER TABLE public.simulation_versions
  ADD COLUMN temperature_k double precision
    CHECK (temperature_k BETWEEN 200 AND 500),
  ADD COLUMN pressure_bar double precision
    CHECK (pressure_bar > 0 AND pressure_bar <= 1000),
  ADD COLUMN nvt_length_ps double precision
    CHECK (nvt_length_ps > 0 AND nvt_length_ps <= 10000),
  ADD COLUMN npt_length_ps double precision
    CHECK (npt_length_ps > 0 AND npt_length_ps <= 10000),
  ADD COLUMN production_length_ns double precision
    CHECK (production_length_ns > 0 AND production_length_ns <= 100),
  ADD COLUMN frame_interval_ps double precision
    CHECK (frame_interval_ps BETWEEN 1 AND 1000),
  ADD COLUMN time_step_fs double precision
    CHECK (time_step_fs BETWEEN 0.5 AND 2),
  ADD COLUMN bond_constraints text
    CHECK (bond_constraints IN ('h-bonds', 'all-bonds', 'none')),
  ADD COLUMN minimization_algorithm text
    CHECK (minimization_algorithm IN ('steep', 'cg')),
  ADD COLUMN minimization_force_tolerance double precision
    CHECK (minimization_force_tolerance BETWEEN 1 AND 100000),
  ADD COLUMN minimization_max_steps integer
    CHECK (minimization_max_steps BETWEEN 1 AND 1000000),
  ADD COLUMN thermostat text
    CHECK (thermostat IN ('V-rescale', 'nose-hoover')),
  ADD COLUMN thermostat_tau_ps double precision
    CHECK (thermostat_tau_ps BETWEEN 0.01 AND 10),
  ADD COLUMN barostat text
    CHECK (barostat IN ('C-rescale', 'Parrinello-Rahman')),
  ADD COLUMN barostat_tau_ps double precision
    CHECK (barostat_tau_ps BETWEEN 0.1 AND 20),
  ADD COLUMN compressibility double precision
    CHECK (compressibility > 0 AND compressibility <= 1e-3),
  ADD COLUMN restrain_protein boolean,
  ADD COLUMN energy_interval_ps double precision
    CHECK (energy_interval_ps BETWEEN 1 AND 1000),
  ADD COLUMN cutoff_nm double precision
    CHECK (cutoff_nm BETWEEN 0.8 AND 1.6),
  ADD COLUMN verification_density boolean,
  ADD CONSTRAINT simulation_versions_production_steps_check
    CHECK (production_length_ns * 1000000 / time_step_fs <= 50000000),
  DROP COLUMN is_complete;

-- Rows that already chose verification checks did not check density.
UPDATE public.simulations
SET verification_density = false
WHERE verification_temperature IS NOT NULL
   OR verification_pressure IS NOT NULL
   OR verification_system_volume IS NOT NULL;

UPDATE public.simulation_versions
SET verification_density = false
WHERE verification_temperature IS NOT NULL
   OR verification_pressure IS NOT NULL
   OR verification_system_volume IS NOT NULL;

ALTER TABLE public.simulations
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
    AND temperature_k IS NOT NULL
    AND pressure_bar IS NOT NULL
    AND nvt_length_ps IS NOT NULL
    AND npt_length_ps IS NOT NULL
    AND production_length_ns IS NOT NULL
    AND frame_interval_ps IS NOT NULL
    AND time_step_fs IS NOT NULL
    AND bond_constraints IS NOT NULL
    AND minimization_algorithm IS NOT NULL
    AND minimization_force_tolerance IS NOT NULL
    AND minimization_max_steps IS NOT NULL
    AND thermostat IS NOT NULL
    AND thermostat_tau_ps IS NOT NULL
    AND barostat IS NOT NULL
    AND barostat_tau_ps IS NOT NULL
    AND compressibility IS NOT NULL
    AND restrain_protein IS NOT NULL
    AND energy_interval_ps IS NOT NULL
  ) STORED;

ALTER TABLE public.simulation_versions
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
    AND temperature_k IS NOT NULL
    AND pressure_bar IS NOT NULL
    AND nvt_length_ps IS NOT NULL
    AND npt_length_ps IS NOT NULL
    AND production_length_ns IS NOT NULL
    AND frame_interval_ps IS NOT NULL
    AND time_step_fs IS NOT NULL
    AND bond_constraints IS NOT NULL
    AND minimization_algorithm IS NOT NULL
    AND minimization_force_tolerance IS NOT NULL
    AND minimization_max_steps IS NOT NULL
    AND thermostat IS NOT NULL
    AND thermostat_tau_ps IS NOT NULL
    AND barostat IS NOT NULL
    AND barostat_tau_ps IS NOT NULL
    AND compressibility IS NOT NULL
    AND restrain_protein IS NOT NULL
    AND energy_interval_ps IS NOT NULL
  ) STORED;

COMMENT ON COLUMN public.simulations.cutoff_nm IS
  'Optional override for the nonbonded cutoffs. NULL means the .mdp generator '
  'uses the force field''s own cutoff.';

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
  verification_density,
  enable_max_ions_warning,
  max_ion_warnings,
  enable_max_minimization_warning,
  max_minimization_warnings,
  enable_max_equilibration_warning,
  max_equilibration_warnings,
  enable_run_simulation_warning,
  max_run_simulation_warnings,
  temperature_k,
  pressure_bar,
  nvt_length_ps,
  npt_length_ps,
  production_length_ns,
  frame_interval_ps,
  time_step_fs,
  bond_constraints,
  minimization_algorithm,
  minimization_force_tolerance,
  minimization_max_steps,
  thermostat,
  thermostat_tau_ps,
  barostat,
  barostat_tau_ps,
  compressibility,
  restrain_protein,
  energy_interval_ps,
  cutoff_nm,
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
  verification_density,
  enable_max_ions_warning,
  max_ion_warnings,
  enable_max_minimization_warning,
  max_minimization_warnings,
  enable_max_equilibration_warning,
  max_equilibration_warnings,
  enable_run_simulation_warning,
  max_run_simulation_warnings,
  temperature_k,
  pressure_bar,
  nvt_length_ps,
  npt_length_ps,
  production_length_ns,
  frame_interval_ps,
  time_step_fs,
  bond_constraints,
  minimization_algorithm,
  minimization_force_tolerance,
  minimization_max_steps,
  thermostat,
  thermostat_tau_ps,
  barostat,
  barostat_tau_ps,
  compressibility,
  restrain_protein,
  energy_interval_ps,
  cutoff_nm,
  script_generator_version,
  changed_fields,
  change_summary,
  is_complete,
  created_at
FROM public.simulation_versions;

GRANT SELECT ON api.simulations, api.simulation_versions TO authenticated;

-- Same signature and behavior as before, with the new keys. A key that is
-- present sets its column (JSON null or "" clears it); a key that is absent
-- leaves the column unchanged. proteinMetadata and verificationParams replace
-- all of their columns together; verificationParams.density defaults to
-- false when the object is given without it. Callers must check ownership
-- first.
CREATE OR REPLACE FUNCTION private.apply_settings(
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
    'maxRunSimulationWarnings',
    'temperatureK', 'pressureBar', 'nvtLengthPs', 'nptLengthPs',
    'productionLengthNs', 'frameIntervalPs', 'timeStepFs', 'bondConstraints',
    'minimizationAlgorithm', 'minimizationForceTolerance',
    'minimizationMaxSteps', 'thermostat', 'thermostatTauPs', 'barostat',
    'barostatTauPs', 'compressibility', 'restrainProtein', 'energyIntervalPs',
    'cutoffNm'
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
    verification_density = CASE WHEN p_settings ? 'verificationParams'
      THEN CASE WHEN v_verification IS NOT NULL
        THEN COALESCE((v_verification ->> 'density')::boolean, false)
      END
      ELSE s.verification_density END,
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
      ELSE s.max_run_simulation_warnings END,
    temperature_k = CASE WHEN p_settings ? 'temperatureK'
      THEN (p_settings ->> 'temperatureK')::double precision ELSE s.temperature_k END,
    pressure_bar = CASE WHEN p_settings ? 'pressureBar'
      THEN (p_settings ->> 'pressureBar')::double precision ELSE s.pressure_bar END,
    nvt_length_ps = CASE WHEN p_settings ? 'nvtLengthPs'
      THEN (p_settings ->> 'nvtLengthPs')::double precision ELSE s.nvt_length_ps END,
    npt_length_ps = CASE WHEN p_settings ? 'nptLengthPs'
      THEN (p_settings ->> 'nptLengthPs')::double precision ELSE s.npt_length_ps END,
    production_length_ns = CASE WHEN p_settings ? 'productionLengthNs'
      THEN (p_settings ->> 'productionLengthNs')::double precision
      ELSE s.production_length_ns END,
    frame_interval_ps = CASE WHEN p_settings ? 'frameIntervalPs'
      THEN (p_settings ->> 'frameIntervalPs')::double precision
      ELSE s.frame_interval_ps END,
    time_step_fs = CASE WHEN p_settings ? 'timeStepFs'
      THEN (p_settings ->> 'timeStepFs')::double precision ELSE s.time_step_fs END,
    bond_constraints = CASE WHEN p_settings ? 'bondConstraints'
      THEN NULLIF(p_settings ->> 'bondConstraints', '') ELSE s.bond_constraints END,
    minimization_algorithm = CASE WHEN p_settings ? 'minimizationAlgorithm'
      THEN NULLIF(p_settings ->> 'minimizationAlgorithm', '')
      ELSE s.minimization_algorithm END,
    minimization_force_tolerance = CASE WHEN p_settings ? 'minimizationForceTolerance'
      THEN (p_settings ->> 'minimizationForceTolerance')::double precision
      ELSE s.minimization_force_tolerance END,
    minimization_max_steps = CASE WHEN p_settings ? 'minimizationMaxSteps'
      THEN (p_settings ->> 'minimizationMaxSteps')::integer
      ELSE s.minimization_max_steps END,
    thermostat = CASE WHEN p_settings ? 'thermostat'
      THEN NULLIF(p_settings ->> 'thermostat', '') ELSE s.thermostat END,
    thermostat_tau_ps = CASE WHEN p_settings ? 'thermostatTauPs'
      THEN (p_settings ->> 'thermostatTauPs')::double precision
      ELSE s.thermostat_tau_ps END,
    barostat = CASE WHEN p_settings ? 'barostat'
      THEN NULLIF(p_settings ->> 'barostat', '') ELSE s.barostat END,
    barostat_tau_ps = CASE WHEN p_settings ? 'barostatTauPs'
      THEN (p_settings ->> 'barostatTauPs')::double precision
      ELSE s.barostat_tau_ps END,
    compressibility = CASE WHEN p_settings ? 'compressibility'
      THEN (p_settings ->> 'compressibility')::double precision
      ELSE s.compressibility END,
    restrain_protein = CASE WHEN p_settings ? 'restrainProtein'
      THEN (p_settings ->> 'restrainProtein')::boolean ELSE s.restrain_protein END,
    energy_interval_ps = CASE WHEN p_settings ? 'energyIntervalPs'
      THEN (p_settings ->> 'energyIntervalPs')::double precision
      ELSE s.energy_interval_ps END,
    cutoff_nm = CASE WHEN p_settings ? 'cutoffNm'
      THEN (p_settings ->> 'cutoffNm')::double precision ELSE s.cutoff_nm END
  WHERE s.id = p_simulation_id;
END;
$$;

-- Same signature and behavior as before, copying the new columns too.
CREATE OR REPLACE FUNCTION private.snapshot_version(
  p_simulation_id uuid,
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
    verification_density,
    enable_max_ions_warning, max_ion_warnings,
    enable_max_minimization_warning, max_minimization_warnings,
    enable_max_equilibration_warning, max_equilibration_warnings,
    enable_run_simulation_warning, max_run_simulation_warnings,
    temperature_k, pressure_bar, nvt_length_ps, npt_length_ps,
    production_length_ns, frame_interval_ps, time_step_fs, bond_constraints,
    minimization_algorithm, minimization_force_tolerance, minimization_max_steps,
    thermostat, thermostat_tau_ps, barostat, barostat_tau_ps, compressibility,
    restrain_protein, energy_interval_ps, cutoff_nm,
    script_generator_version, changed_fields, change_summary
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
    verification_density,
    enable_max_ions_warning, max_ion_warnings,
    enable_max_minimization_warning, max_minimization_warnings,
    enable_max_equilibration_warning, max_equilibration_warnings,
    enable_run_simulation_warning, max_run_simulation_warnings,
    temperature_k, pressure_bar, nvt_length_ps, npt_length_ps,
    production_length_ns, frame_interval_ps, time_step_fs, bond_constraints,
    minimization_algorithm, minimization_force_tolerance, minimization_max_steps,
    thermostat, thermostat_tau_ps, barostat, barostat_tau_ps, compressibility,
    restrain_protein, energy_interval_ps, cutoff_nm,
    p_script_generator_version, p_changed_fields, p_change_summary
  FROM public.simulations
  WHERE id = p_simulation_id;
$$;

-- CREATE OR REPLACE keeps the existing privileges (no PUBLIC execute; the
-- private schema is not exposed). Restated for clarity.
REVOKE EXECUTE ON FUNCTION private.apply_settings(uuid, jsonb) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION private.snapshot_version(uuid, text, text[], text) FROM PUBLIC;

-- After applying: refresh the Data API schema cache so the new view columns
-- appear.

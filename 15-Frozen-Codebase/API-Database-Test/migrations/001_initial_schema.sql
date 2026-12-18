CREATE TABLE simulations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_user_id text NOT NULL,
  sim_name text NOT NULL,
  status text NOT NULL DEFAULT 'unknown'
    CHECK (status IN ('paused', 'running', 'complete', 'unknown')),
  current_version integer NOT NULL DEFAULT 1
    CHECK (current_version > 0),

  gromacs_version text NOT NULL
    CHECK (gromacs_version IN ('gmx', 'gmx_mpi')),
  protein_id text NOT NULL,
  protein_metadata_entry_id text,
  protein_metadata_title text,
  protein_metadata_deposited_atom_count integer,
  protein_metadata_experimental_method text,
  protein_metadata_molecular_weight double precision,
  protein_metadata_pdbx_database_id_doi text,
  protein_metadata_citation_title text,
  protein_metadata_pdbx_keywords text[],
  protein_metadata_initial_release_date text,
  protein_metadata_revision_date text,
  clean_protein boolean NOT NULL,
  force_field text NOT NULL
    CHECK (force_field IN (
      'amber94', 'amber96', 'amber99', 'amber99sb', 'amber99sb-ildn',
      'ambergs', 'charmm27', 'gromos43a1', 'gromos43a2', 'gromos45a3',
      'gromos53a5', 'gromos53a6', 'gromos54a7', 'oplsaa'
    )),
  water_model text NOT NULL
    CHECK (water_model IN (
      'SPC216', 'tip3p', 'TIPS3P', 'tip4p', 'tip4pew',
      'tip5p', 'tip5pe', 'spc', 'spce', 'None'
    )),
  box_type text NOT NULL
    CHECK (box_type IN ('cubic', 'triclinic', 'octahedron', 'dodecahedron')),
  box_distance double precision NOT NULL,
  positive_ion text NOT NULL CHECK (positive_ion = 'NA'),
  negative_ion text NOT NULL CHECK (negative_ion = 'CL'),
  solvent_group text NOT NULL CHECK (solvent_group = 'SOL'),
  ion_concentration double precision,
  neutralize_system boolean NOT NULL,
  use_gpu boolean NOT NULL,
  equilibration_options text NOT NULL
    CHECK (equilibration_options IN ('none', 'nvt', 'npt', 'both')),
  verification_temperature boolean NOT NULL,
  verification_pressure boolean NOT NULL,
  verification_system_volume boolean NOT NULL,
  enable_max_ions_warning boolean NOT NULL,
  max_ion_warnings integer,
  enable_max_minimization_warning boolean NOT NULL,
  max_minimization_warnings integer,
  enable_max_equilibration_warning boolean NOT NULL,
  max_equilibration_warnings integer,
  enable_run_simulation_warning boolean NOT NULL,
  max_run_simulation_warnings integer,

  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),

  CHECK (
    (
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
  )
);

CREATE TABLE simulation_versions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  simulation_id uuid NOT NULL REFERENCES simulations(id) ON DELETE CASCADE,
  version_number integer NOT NULL CHECK (version_number > 0),

  sim_name text NOT NULL,
  gromacs_version text NOT NULL
    CHECK (gromacs_version IN ('gmx', 'gmx_mpi')),
  protein_id text NOT NULL,
  protein_metadata_entry_id text,
  protein_metadata_title text,
  protein_metadata_deposited_atom_count integer,
  protein_metadata_experimental_method text,
  protein_metadata_molecular_weight double precision,
  protein_metadata_pdbx_database_id_doi text,
  protein_metadata_citation_title text,
  protein_metadata_pdbx_keywords text[],
  protein_metadata_initial_release_date text,
  protein_metadata_revision_date text,
  clean_protein boolean NOT NULL,
  force_field text NOT NULL
    CHECK (force_field IN (
      'amber94', 'amber96', 'amber99', 'amber99sb', 'amber99sb-ildn',
      'ambergs', 'charmm27', 'gromos43a1', 'gromos43a2', 'gromos45a3',
      'gromos53a5', 'gromos53a6', 'gromos54a7', 'oplsaa'
    )),
  water_model text NOT NULL
    CHECK (water_model IN (
      'SPC216', 'tip3p', 'TIPS3P', 'tip4p', 'tip4pew',
      'tip5p', 'tip5pe', 'spc', 'spce', 'None'
    )),
  box_type text NOT NULL
    CHECK (box_type IN ('cubic', 'triclinic', 'octahedron', 'dodecahedron')),
  box_distance double precision NOT NULL,
  positive_ion text NOT NULL CHECK (positive_ion = 'NA'),
  negative_ion text NOT NULL CHECK (negative_ion = 'CL'),
  solvent_group text NOT NULL CHECK (solvent_group = 'SOL'),
  ion_concentration double precision,
  neutralize_system boolean NOT NULL,
  use_gpu boolean NOT NULL,
  equilibration_options text NOT NULL
    CHECK (equilibration_options IN ('none', 'nvt', 'npt', 'both')),
  verification_temperature boolean NOT NULL,
  verification_pressure boolean NOT NULL,
  verification_system_volume boolean NOT NULL,
  enable_max_ions_warning boolean NOT NULL,
  max_ion_warnings integer,
  enable_max_minimization_warning boolean NOT NULL,
  max_minimization_warnings integer,
  enable_max_equilibration_warning boolean NOT NULL,
  max_equilibration_warnings integer,
  enable_run_simulation_warning boolean NOT NULL,
  max_run_simulation_warnings integer,

  generated_script text NOT NULL,
  script_generator_version text NOT NULL,
  changed_step text CHECK (changed_step IS NULL OR changed_step = 'box'),
  change_summary text,
  created_at timestamptz NOT NULL DEFAULT now(),

  UNIQUE (simulation_id, version_number),

  CHECK (
    (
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
  )
);

CREATE INDEX simulations_owner_updated_at_idx
  ON simulations (owner_user_id, updated_at DESC);

CREATE INDEX simulation_versions_simulation_created_at_idx
  ON simulation_versions (simulation_id, created_at DESC);

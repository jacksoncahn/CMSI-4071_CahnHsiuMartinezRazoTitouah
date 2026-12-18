// End-to-end checks against the development Neon Auth + Data API.
//
// Run with `npm run test:e2e`. Each run signs up two new test users through
// Neon Auth and exercises the Data API as they would from a browser: reads
// through the api views, writes through the RPC functions. Shared helpers and
// the target URLs are in helpers.ts.

import { rowToSettings } from "../../src/client/mapping.ts";
import { mdpDefaults } from "../../src/schemas/simulation.ts";
import {
  API_URL,
  AUTH_URL,
  api,
  check,
  completeSettings,
  finish,
  refused,
  signUp,
  summary,
} from "./helpers.ts";

async function main(): Promise<void> {
  console.log(`Auth: ${AUTH_URL}\nAPI:  ${API_URL}\n`);
  const userA = await signUp("a");
  const userB = await signUp("b");
  console.log("Signed up two test users.\n");

  // Warm-up: the first request after the compute wakes from scale-to-zero can
  // see no user identity. Retry once, as the frontend should, and report it.
  for (const [label, token] of [["A", userA], ["B", userB]] as const) {
    let warmUp = await api(token, "GET", "/rpc/current_user_id");
    if (warmUp.status !== 200) {
      console.log(`NOTE  ${label}'s first request needed a retry (${summary(warmUp)})`);
      warmUp = await api(token, "GET", "/rpc/current_user_id");
    }
    check(
      `current_user_id returns ${label}'s user ID`,
      warmUp.status === 200 && typeof warmUp.body === "string" && warmUp.body.length > 0,
      `HTTP ${warmUp.status}`,
    );
  }

  // Create
  let response = await api(userA, "POST", "/rpc/create_simulation", {
    sim_name: "E2E draft",
    settings: { gromacsVersion: "gmx", proteinId: "1ABC" },
  });
  const draftId: string | undefined = response.body?.id;
  check(
    "A creates a draft",
    response.status === 200 &&
      response.body?.version === 1 &&
      response.body?.is_complete === false,
    summary(response),
  );

  response = await api(userA, "POST", "/rpc/create_simulation", {
    sim_name: "E2E complete",
    settings: completeSettings,
    script_generator_version: "1.0.0",
  });
  const completeId: string | undefined = response.body?.id;
  check(
    "A creates a complete simulation",
    response.status === 200 && response.body?.is_complete === true,
    summary(response),
  );

  // Scripts are never stored: the function has no script argument, and
  // versions keep only the generator version.
  response = await api(userA, "POST", "/rpc/create_simulation", {
    sim_name: "E2E with script",
    settings: completeSettings,
    generated_script: "#!/bin/bash\necho test",
    script_generator_version: "1.0.0",
  });
  check("A cannot save a script", refused(response), summary(response));

  response = await api(
    userA,
    "GET",
    `/simulation_versions?simulation_id=eq.${completeId}&select=*`,
  );
  const completeVersion = Array.isArray(response.body) ? response.body[0] : undefined;
  check(
    "Versions keep the generator version and no script",
    response.status === 200 &&
      completeVersion?.script_generator_version === "1.0.0" &&
      !("generated_script" in completeVersion),
    summary(response),
  );

  // Run settings for .mdp generation (migration 006). completeSettings has
  // none of them, so the database fills in the defaults.
  response = await api(userA, "GET", `/simulations?id=eq.${completeId}&select=*`);
  const completeRow = Array.isArray(response.body) ? response.body[0] : undefined;
  const completeRunSettings = completeRow ? rowToSettings(completeRow) : undefined;
  const differentFromDefaults = Object.entries(mdpDefaults)
    .filter(([key, value]) => completeRunSettings?.[key as keyof typeof mdpDefaults] !== value)
    .map(([key]) => key);
  check(
    "A simulation created without run settings gets the defaults",
    response.status === 200 &&
      differentFromDefaults.length === 0 &&
      completeRow?.cutoff_nm === null &&
      completeRow?.verification_density === false,
    `${summary(response)}${differentFromDefaults.length ? `, differ: ${differentFromDefaults.join(", ")}` : ""}`,
  );
  check(
    "Version 1 records the default run settings",
    completeVersion?.temperature_k === mdpDefaults.temperatureK &&
      completeVersion?.bond_constraints === mdpDefaults.bondConstraints &&
      completeVersion?.is_complete === true,
    `temperature_k=${completeVersion?.temperature_k}`,
  );

  response = await api(userA, "POST", "/rpc/update_simulation", {
    simulation_id: completeId,
    expected_version: 1,
    changes: {
      temperatureK: 310,
      thermostat: "nose-hoover",
      cutoffNm: 1.2,
      verificationParams: { temperature: true, pressure: true, system_volume: false, density: true },
    },
  });
  check(
    "A edits run settings and the density check",
    response.status === 200 && response.body?.version === 2 && response.body?.is_complete === true,
    summary(response),
  );

  response = await api(
    userA,
    "GET",
    `/simulation_versions?simulation_id=eq.${completeId}&version_number=eq.2&select=temperature_k,thermostat,cutoff_nm,verification_density`,
  );
  const editedVersion = Array.isArray(response.body) ? response.body[0] : undefined;
  check(
    "Version 2 records the edited run settings",
    editedVersion?.temperature_k === 310 &&
      editedVersion?.thermostat === "nose-hoover" &&
      editedVersion?.cutoff_nm === 1.2 &&
      editedVersion?.verification_density === true,
    `${summary(response)}, ${JSON.stringify(editedVersion)}`,
  );

  response = await api(userA, "POST", "/rpc/update_simulation", {
    simulation_id: completeId,
    expected_version: 2,
    changes: { cutoffNm: null },
  });
  check(
    "Clearing the cutoff override keeps it complete",
    response.status === 200 && response.body?.is_complete === true,
    summary(response),
  );

  response = await api(userA, "POST", "/rpc/update_simulation", {
    simulation_id: completeId,
    expected_version: 3,
    changes: { temperatureK: null },
  });
  check(
    "Clearing a run setting makes it incomplete",
    response.status === 200 && response.body?.is_complete === false,
    summary(response),
  );

  for (const [name, settings] of [
    ["a temperature out of range", { temperatureK: 600 }],
    ["more than 50 million production steps", { productionLengthNs: 100, timeStepFs: 1 }],
    ["an unknown thermostat", { thermostat: "berendsen" }],
    ["an unknown run setting", { nsteps: 1000000000 }],
  ] as const) {
    response = await api(userA, "POST", "/rpc/create_simulation", { sim_name: "Bad run", settings });
    check(`Refuses ${name}`, refused(response), summary(response));
  }

  if (!draftId) throw new Error("Draft creation failed; cannot continue.");

  // Reads and isolation
  response = await api(userA, "GET", "/simulations?select=id,sim_name,is_complete");
  check(
    "A lists exactly their 2 simulations",
    response.status === 200 && Array.isArray(response.body) && response.body.length === 2,
    `${summary(response)}, ${Array.isArray(response.body) ? response.body.length : "?"} rows`,
  );

  response = await api(userB, "GET", "/simulations?select=id");
  check(
    "B sees none of A's simulations",
    response.status === 200 && Array.isArray(response.body) && response.body.length === 0,
    `${summary(response)}, ${Array.isArray(response.body) ? response.body.length : "?"} rows`,
  );

  response = await api(userB, "GET", `/simulations?id=eq.${draftId}`);
  const byIdEmpty = response.status === 200 && Array.isArray(response.body) && response.body.length === 0;
  response = await api(userB, "GET", `/simulation_versions?simulation_id=eq.${draftId}`);
  check(
    "B fetching A's simulation and versions by ID gets nothing",
    byIdEmpty && response.status === 200 && Array.isArray(response.body) && response.body.length === 0,
    summary(response),
  );

  response = await api(userB, "POST", "/rpc/update_simulation", {
    simulation_id: draftId,
    expected_version: 1,
    changes: { boxType: "triclinic" },
  });
  check(
    "B editing A's simulation is refused as not found",
    response.status === 404,
    summary(response),
  );

  // Edits and versions
  response = await api(userA, "POST", "/rpc/update_simulation", {
    simulation_id: draftId,
    expected_version: 1,
    changes: { boxType: "cubic", boxDistance: 1.2 },
  });
  check(
    "A edits their draft with the current version",
    response.status === 200 && response.body?.version === 2,
    summary(response),
  );

  response = await api(
    userA,
    "GET",
    `/simulation_versions?simulation_id=eq.${draftId}&version_number=eq.2&select=changed_fields,change_summary,box_distance`,
  );
  check(
    "Version 2 records the changed fields",
    response.status === 200 &&
      JSON.stringify(response.body?.[0]?.changed_fields) === JSON.stringify(["boxDistance", "boxType"]) &&
      response.body?.[0]?.box_distance === 1.2,
    `${summary(response)}, changed_fields=${JSON.stringify(response.body?.[0]?.changed_fields)}`,
  );

  response = await api(userA, "POST", "/rpc/update_simulation", {
    simulation_id: draftId,
    expected_version: 1,
    changes: { boxDistance: 2 },
  });
  check("A editing with a stale version is refused as a conflict", response.status === 409, summary(response));

  const { gromacsVersion, proteinId, boxType, boxDistance, ...remaining } = completeSettings;
  response = await api(userA, "POST", "/rpc/update_simulation", {
    simulation_id: draftId,
    expected_version: 2,
    changes: remaining,
  });
  check(
    "Filling in the rest of the draft makes it complete",
    response.status === 200 && response.body?.version === 3 && response.body?.is_complete === true,
    summary(response),
  );

  response = await api(userA, "POST", "/rpc/update_simulation", {
    simulation_id: draftId,
    expected_version: 3,
    changes: { waterModel: null },
  });
  check(
    "Clearing a setting with null makes it incomplete again",
    response.status === 200 && response.body?.version === 4 && response.body?.is_complete === false,
    summary(response),
  );

  response = await api(userA, "POST", "/rpc/update_simulation", {
    simulation_id: draftId,
    expected_version: 4,
    changes: { simName: "E2E renamed" },
  });
  check("A renames their simulation", response.status === 200 && response.body?.version === 5, summary(response));

  // Rejected input
  for (const [name, changes] of [
    ["owner_user_id in changes", { owner_user_id: "someone-else" }],
    ["status in changes", { status: "running" }],
  ] as const) {
    response = await api(userA, "POST", "/rpc/update_simulation", {
      simulation_id: draftId,
      expected_version: 5,
      changes,
    });
    check(`Refuses ${name}`, refused(response), summary(response));
  }

  for (const [name, body] of [
    ["a bad PDB ID", { sim_name: "Bad PDB", settings: { proteinId: "1ABC; ls" } }],
    ["a shell-injection name", { sim_name: "$(rm -rf ~)", settings: {} }],
    ["box distance 0", { sim_name: "Zero box", settings: { boxDistance: 0 } }],
    ["an incompatible force field and water model", { sim_name: "Bad pair", settings: { forceField: "gromos43a1", waterModel: "tip3p" } }],
    ["simName inside settings", { sim_name: "Dup", settings: { simName: "Other" } }],
  ] as const) {
    response = await api(userA, "POST", "/rpc/create_simulation", body);
    check(`Refuses ${name}`, refused(response), summary(response));
  }

  response = await api(userA, "POST", "/simulations", { sim_name: "Direct write" });
  check("Refuses writing to a view directly", refused(response), summary(response));

  const tamperedToken = userA.slice(0, -4) + (userA.endsWith("AAAA") ? "BBBB" : "AAAA");
  const tampered = await api(tamperedToken, "GET", "/simulations?select=id");
  check("Refuses a tampered token", refused(tampered), summary(tampered));

  // Isolation after B writes
  response = await api(userB, "POST", "/rpc/create_simulation", {
    sim_name: "E2E B own",
    settings: { proteinId: "4HHB" },
  });
  check("B creates their own simulation", response.status === 200, summary(response));

  response = await api(userA, "GET", "/simulations?select=id");
  const aCount = Array.isArray(response.body) ? response.body.length : -1;
  response = await api(userB, "GET", "/simulations?select=id");
  const bCount = Array.isArray(response.body) ? response.body.length : -1;
  check("Each user still sees only their own", aCount === 2 && bCount === 1, `A=${aCount}, B=${bCount}`);

  response = await api(null, "GET", "/simulations?select=id");
  check("Refuses requests without a token", refused(response), summary(response));

  finish();
}

main().catch((error: unknown) => {
  console.error(error instanceof Error ? error.message : error);
  process.exitCode = 1;
});

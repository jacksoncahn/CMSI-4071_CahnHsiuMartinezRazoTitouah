// Shared pieces of the end-to-end checks (data-api.e2e.ts, runs.e2e.ts).
//
// They sign up throwaway test users through Neon Auth and call the Data API as
// a browser would. Only public endpoints are used; nothing here has database
// or admin access. Tokens and passwords stay in memory and are never printed.
//
// Override the targets with NEON_AUTH_BASE_URL and NEON_DATA_API_URL. Defaults
// point at MD-Database / data-api-dev. Never point this at production.

export const AUTH_URL =
  process.env.NEON_AUTH_BASE_URL ??
  "https://ep-shy-night-b5nx1ym4.neonauth.c-7.us-east-2.aws.neon.tech/neondb/auth";
export const API_URL =
  process.env.NEON_DATA_API_URL ??
  "https://ep-shy-night-b5nx1ym4.apirest.c-7.us-east-2.aws.neon.tech/neondb/rest/v1";
// Neon Auth only accepts sign-ups from trusted origins; the dev branch allows
// localhost.
const ORIGIN = "http://localhost:3000";

export const completeSettings = {
  gromacsVersion: "gmx",
  proteinId: "1ABC",
  proteinMetadata: null,
  cleanProtein: true,
  forceField: "amber94",
  waterModel: "tip3p",
  boxType: "cubic",
  boxDistance: 1,
  positiveIon: "NA",
  negativeIon: "CL",
  solventGroup: "SOL",
  ionConcentration: null,
  neutralizeSystem: true,
  useGpu: false,
  equilibrationOptions: "none",
  verificationParams: { temperature: true, pressure: true, system_volume: false },
  enableMaxIonsWarning: false,
  maxIonWarnings: null,
  enableMaxMinimizationWarning: false,
  maxMinimizationWarnings: null,
  enableMaxEquilibrationWarning: false,
  maxEquilibrationWarnings: null,
  enableRunSimulationWarning: false,
  maxRunSimulationWarnings: null,
};

export type Response = { status: number; body: any };

const results: { name: string; ok: boolean; detail: string }[] = [];

export function check(name: string, ok: boolean, detail: string): void {
  results.push({ name, ok, detail });
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}  (${detail})`);
}

// Prints the totals and sets a failing exit code if any check failed.
export function finish(): void {
  const failed = results.filter((result) => !result.ok);
  console.log(`\n${results.length - failed.length}/${results.length} checks passed.`);
  if (failed.length > 0) process.exitCode = 1;
}

export async function signUp(label: string): Promise<string> {
  const email = `mdgooey-e2e-${label}-${Date.now()}@example.com`;
  const password = `${crypto.randomUUID()}Aa1!`;

  const signUpResponse = await fetch(`${AUTH_URL}/sign-up/email`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Origin: ORIGIN },
    body: JSON.stringify({ email, password, name: `E2E ${label}` }),
  });
  if (!signUpResponse.ok) {
    throw new Error(
      `Sign-up for user ${label} failed: HTTP ${signUpResponse.status} ${await signUpResponse.text()}`,
    );
  }
  const cookie = signUpResponse.headers
    .getSetCookie()
    .map((value) => value.split(";")[0])
    .join("; ");

  const sessionResponse = await fetch(`${AUTH_URL}/get-session`, {
    headers: { Cookie: cookie, Origin: ORIGIN },
  });
  const token = sessionResponse.headers.get("set-auth-jwt");
  if (!token) {
    throw new Error(
      `No set-auth-jwt header for user ${label}: HTTP ${sessionResponse.status}`,
    );
  }
  return token;
}

export async function api(
  token: string | null,
  method: string,
  path: string,
  body?: unknown,
): Promise<Response> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (token) headers.Authorization = `Bearer ${token}`;
  const response = await fetch(`${API_URL}${path}`, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const text = await response.text();
  let parsed: unknown = text;
  try {
    parsed = text ? JSON.parse(text) : null;
  } catch {
    // Keep the raw text for the report.
  }
  return { status: response.status, body: parsed };
}

export function summary(response: Response): string {
  const message =
    response.body && typeof response.body === "object" && "message" in response.body
      ? `: ${response.body.message}`
      : "";
  return `HTTP ${response.status}${message}`;
}

export function refused(response: Response): boolean {
  return response.status >= 400;
}

// The first request after the compute wakes from scale-to-zero can see no
// user identity. Retry once, as the frontend client does, and report it.
export async function warmUp(label: string, token: string): Promise<Response> {
  let response = await api(token, "GET", "/rpc/current_user_id");
  if (response.status !== 200) {
    console.log(`NOTE  ${label}'s first request needed a retry (${summary(response)})`);
    response = await api(token, "GET", "/rpc/current_user_id");
  }
  return response;
}

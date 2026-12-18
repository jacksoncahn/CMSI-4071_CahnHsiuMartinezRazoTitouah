import json

from dotenv import dotenv_values

import psycopg

MOCK_RUN_ID = "00000000-0000-0000-0000-000000000000"
WORKER_NAME = "alavi-tower"
MOCK_RESULTS = {
    "exit_code": 0,
    "started_at": "2026-12-15T00:00:00Z",
    "finished_at": "2026-12-15T00:01:00Z",
}


#needs an .env.local file in the root directory with the DAEMON_CONNECTION_STRING variable (get this from the neon web GUI https://console.neon.tech/app/projects/round-brook-43607150/branches/br-red-voice-b54y390z/computes?branchId=br-red-voice-b54y390z&database=neondb)
def connection_string():
    value = dotenv_values(".env.local").get("DAEMON_CONNECTION_STRING")
    if not value:
        raise RuntimeError("DAEMON_CONNECTION_STRING is missing from .env.local")
    return value

def call(sql, params):
    """
    Open a connection to the database and execute the given SQL statement with the given parameters, then once the statement is executed, close the connection. This practice is to avoid leaving connections open for too long for higher workstation security.
    """
    try:
        with psycopg.connect(connection_string(), autocommit=True) as conn:
            #this with block allows the database connection to be closed after the statement is executed
            with conn.cursor() as cur:
                cur.execute(sql, params)
                row = cur.fetchone()
                return None if row is None else row[0]
    except Exception as error:
        print(f"error: {error}")
        return None


def show(value):
    if isinstance(value, (dict, list)):
        print(json.dumps(value, indent=2, default=str))
    else:
        print(value)


"""
Proper RPC function call syntax.

SELECT worker.daemon_recover_stale_runs(p_stale_after_seconds => %s);
-- p_stale_after_seconds integer, default 600, allowed 1-86400

SELECT worker.daemon_claim_simulation(p_worker_name => %s);
-- p_worker_name text, 1-64 of letters, numbers, ".", "_", "-"

SELECT worker.daemon_update_status(
    p_run_id => %s,
    p_worker_name => %s,
    p_status => %s,
    p_current_step => %s,
    p_error_message => %s
);
-- p_run_id uuid
-- p_worker_name text
-- p_status text: running, failed, cancelled, or queued
-- p_current_step text, default null
-- p_error_message text, default null; required when p_status is failed

SELECT worker.daemon_add_sim_results(
    p_run_id => %s,
    p_worker_name => %s,
    p_results => %s::jsonb
);
-- p_run_id uuid, p_worker_name text, p_results jsonb
-- required keys: exit_code, started_at, finished_at

SELECT worker.daemon_get_pending_simulations(p_limit => %s);
-- p_limit integer, default 20, allowed 1-100
"""

def daemon_recover_stale_runs(p_stale_after_seconds):
    print("daemon_recover_stale_runs")
    show(call(
        "SELECT worker.daemon_recover_stale_runs(p_stale_after_seconds => %s)",
        (p_stale_after_seconds,),
    ))


def daemon_claim_simulation(p_worker_name):
    print("daemon_claim_simulation")
    show(call(
        "SELECT worker.daemon_claim_simulation(p_worker_name => %s)",
        (p_worker_name,),
    ))


def daemon_update_status(p_run_id, p_worker_name, p_status, p_current_step=None, p_error_message=None):
    print("daemon_update_status")
    show(call(
        """
        SELECT worker.daemon_update_status(
            p_run_id => %s,
            p_worker_name => %s,
            p_status => %s,
            p_current_step => %s,
            p_error_message => %s
        )
        """,
        (p_run_id, p_worker_name, p_status, p_current_step, p_error_message),
    ))


def daemon_add_sim_results(p_run_id, p_worker_name, p_results):
    print("daemon_add_sim_results")
    show(call(
        """
        SELECT worker.daemon_add_sim_results(
            p_run_id => %s,
            p_worker_name => %s,
            p_results => %s::jsonb
        )
        """,
        (p_run_id, p_worker_name, json.dumps(p_results)),
    ))


def daemon_get_pending_simulations(p_limit):
    print("daemon_get_pending_simulations")
    show(call(
        "SELECT worker.daemon_get_pending_simulations(p_limit => %s)",
        (p_limit,),
    ))


def main():
    daemon_recover_stale_runs(600)
    print()
    daemon_claim_simulation(WORKER_NAME)
    print()
    daemon_update_status(MOCK_RUN_ID, WORKER_NAME, "running", "minimization", None)
    print()
    daemon_add_sim_results(MOCK_RUN_ID, WORKER_NAME, MOCK_RESULTS)
    print()
    daemon_get_pending_simulations(20)


if __name__ == "__main__":
    main()

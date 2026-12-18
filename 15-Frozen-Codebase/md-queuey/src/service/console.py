"""Interactive, local-only operator console."""

from __future__ import annotations

import sys
from collections import Counter
from time import monotonic
from typing import Sequence

from .allowlist import Allowlist
from .config import Config
from .daemon import Daemon


MENU = """
 [1] Toggle polling       [5] Stop active run
 [2] Preview queue        [6] Execution history
 [3] Active run           [7] System checks
 [4] Cancel waiting run   [8] Live activity log
 [9] View allowed IDs     [0] Exit"""


def show_status(daemon: Daemon) -> None:
    with daemon.lock:
        counts = Counter(item["status"] for item in daemon.journal.history)
        eligible = sum(ok and row.run_id not in daemon.journal.cancelled for row, ok in daemon.queue)
        print("\nMD-Queuey   |   Polling", "ON" if daemon.polling else "OFF",
              "  |  ", "Owner-aware" if daemon.config.filtered_rpcs else "Migration 007")
        print(f"Waiting {eligible} (last preview)   Finished {counts['finished']}   Failed {counts['failed']}   "
              f"Cancelled {counts['cancelled']}")
        active = daemon.active
        if active:
            age = monotonic() - active.started
            heartbeat = monotonic() - active.last_contact
            print(f"{active.claim.sim_name}  v{active.claim.simulation_version}  {active.control.step}  "
                  f"{age:.0f}s elapsed  Last contact {heartbeat:.0f}s ago")
            print(f"Simulation {active.claim.simulation_id}   Run {active.claim.run_id}")
            if active.reason:
                print("Stopping", active.reason)
        elif daemon.journal.pending:
            print("Awaiting report delivery for", daemon.journal.pending["run_id"])
        else:
            print("Worker idle")
        if daemon.activity:
            print(daemon.activity[-1])


def show_queue(daemon: Daemon, cancel: bool = False) -> None:
    rows = daemon.preview()
    if not rows:
        print("No pending submissions visible")
        return
    print("  #   Simulation UUID                        Version   Decision")
    for index, (row, allowed) in enumerate(rows, 1):
        decision = "Approved" if allowed else "Excluded"
        if row.run_id in daemon.journal.cancelled:
            decision = "Cancelled locally" if allowed else "Excluded"
        print(f"{index:3}   {row.simulation_id}   {row.simulation_version:7}   {decision}")
    if any(not allowed for _, allowed in rows):
        print("Polling marks excluded submissions failed in queue order without starting GROMACS.")
    if cancel:
        choice = input("Number to cancel locally (Enter goes back) > ").strip()
        if not choice:
            return
        number = int(choice)
        if not 1 <= number <= len(rows):
            raise ValueError("Select a displayed row number")
        run = rows[number - 1][0]
        daemon.cancel_waiting(run.run_id)
        print("Saved locally. When this run reaches the front, the worker will report an operator failure.")


def interact(daemon: Daemon) -> None:
    print("No automatic database checks until polling is enabled.")
    if not daemon.config.filtered_rpcs:
        print("Migration 007 uses a shared queue. Polling marks every excluded submission failed.")
    while True:
        show_status(daemon)
        print(MENU)
        action = input("Select > ").strip()
        try:
            if action == "0":
                if daemon.active:
                    print("Waiting for the active run to finish and report. No new runs will start.")
                return
            if action == "1":
                daemon.toggle()
            elif action in ("2", "4"):
                show_queue(daemon, cancel=action == "4")
            elif action == "3":
                continue  # The refreshed header includes live progress.
            elif action == "5":
                active = daemon.active
                if not active:
                    print("No active simulation")
                elif input(f"Stop {active.claim.sim_name} and report operator failure? [y/N] ").lower() == "y":
                    daemon.stop_active(active.claim.run_id)
            elif action == "6":
                with daemon.lock:
                    history = daemon.journal.history.copy()
                if not history:
                    print("No execution history")
                for entry in history:
                    results = entry["results"] or {}
                    print(entry["at"], entry["simulation_id"], entry["run_id"], entry["status"],
                          "exit", results.get("exit_code", "-"), entry["error"] or results.get("error_message", ""))
            elif action == "7":
                daemon.preflight()
                print("Checks passed")
            elif action == "8":
                with daemon.lock:
                    for event in daemon.activity:
                        print(event)
                    daemon.follow = lambda event: print(event, flush=True)
                try:
                    input("Following worker events. Press Enter to return.\n")
                finally:
                    daemon.follow = None
            elif action == "9":
                allowed = Allowlist.load(daemon.config.allowlist_dir)
                print("Allowlist folder", daemon.config.allowlist_dir)
                print("Simulation IDs", *sorted(allowed.simulation_ids))
                print("Owner IDs", *sorted(allowed.user_ids))
                if not daemon.config.filtered_rpcs:
                    print("Standard 007 replies lack owner IDs. Use simulation UUIDs.")
            else:
                print("Select an option from 0 to 9")
        except (ValueError, OSError, RuntimeError) as exc:
            print("Operation failed.", exc)


def main(argv: Sequence[str] | None = None) -> int:
    try:
        with Daemon(Config.from_args(argv)) as daemon:
            try:
                interact(daemon)
            except EOFError:
                print("Closing console")
            except KeyboardInterrupt:
                active = daemon.active
                if active:
                    with daemon.lock:
                        if daemon.active is active:
                            daemon.stop_active(active.claim.run_id)
                print("\nInterrupted. Closing console.")
                return 130
        return 0
    except (ValueError, OSError, RuntimeError) as exc:
        print("Unable to start worker.", exc, file=sys.stderr)
        return 2

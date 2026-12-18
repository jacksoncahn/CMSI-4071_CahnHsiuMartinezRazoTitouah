"""Opt in explicitly with a development DSN and one already submitted simulation."""

import os
import tempfile
import time
import unittest
from pathlib import Path

from src.service.config import Config
from src.service.daemon import Daemon
from src.unpacker.validation import canonical_id


@unittest.skipUnless(os.getenv("MD_QUEUEY_TEST_LIVE") == "1", "opt-in Neon development integration")
class LiveServiceTest(unittest.TestCase):
    def test_submitted_simulation(self):
        simulation = canonical_id(os.environ["MD_QUEUEY_LIVE_SIMULATION_ID"])
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "allowed_simulations.txt").write_text(simulation)
            (root / "allowed_uids.txt").write_text("")
            args = ["--allowlist-dir", directory, "--gmx", os.environ.get("MD_QUEUEY_MDP_GMX", "gmx"),
                    "--heartbeat-interval", "5", "--timeout", "300"]
            if os.getenv("MD_QUEUEY_LIVE_ENV_FILE"):
                args.extend(["--env-file", os.environ["MD_QUEUEY_LIVE_ENV_FILE"]])
            with Daemon(Config.from_args(args)) as daemon:
                self.assertIsNone(daemon.journal.pending, "Resolve pending reports before the live test")
                rows = daemon.preview()
                self.assertTrue(len(rows) == 1 and rows[0][1],
                                "Only the selected simulation may be queued on the isolated test branch")
                run = rows[0][0]
                self.assertNotIn(run.run_id, daemon.journal.cancelled)
                previous = len(daemon.journal.history)
                daemon.toggle()
                deadline = time.monotonic() + 600
                while len(daemon.journal.history) == previous and daemon.polling:
                    if time.monotonic() >= deadline:
                        if daemon.active:
                            daemon.stop_active(run.run_id)
                        self.fail("Development run timed out")
                    time.sleep(.25)
                if daemon.polling:
                    daemon.toggle()
                self.assertGreater(len(daemon.journal.history), previous, list(daemon.activity))
                record = daemon.journal.history[previous]
                self.assertEqual(record["run_id"], run.run_id)
                self.assertEqual(record["status"], "finished", record)
                self.assertEqual(record["results"]["exit_code"], 0)
                self.assertIsNone(daemon.journal.pending)

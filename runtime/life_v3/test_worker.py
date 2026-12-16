"""Worker-only tests with a fresh local fixture process; no external provider."""

import io
import json
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from runtime.life_v3 import worker


PACKET = {"actor": "public-fiction", "context": "private-actor-packet"}
JOB = {"actor": "public-fiction", "job_id": "secret-job", "token": "secret-token", "packet": PACKET}
NOW = "2026-12-15T10:00:00Z"


def fixture(code):
    return [sys.executable, "-c", code]


class WorkerTest(unittest.TestCase):
    def setUp(self):
        mock = patch.object(worker, "runtime")
        self.rt = mock.start()
        self.addCleanup(mock.stop)
        self.rt.now_utc.return_value = NOW
        self.rt.claim.return_value = JOB

    def test_cli_requires_explicit_provider_and_lease_margin(self):
        for args in (["--db", "secret-db"], [
            "--db", "secret-db", "--lease-seconds", "120", "--", "not-run",
        ]):
            with self.subTest(args=args), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                worker.main(args)
            self.assertEqual(error.exception.code, 2)
        self.rt.claim.assert_not_called()

    def test_cli_processes_actor_packet_without_external_output(self):
        argv = fixture(
            "import json,sys; d=json.load(sys.stdin); "
            "assert d==" + repr(PACKET) + "; "
            "assert sys.argv[1:]==['literal;not-a-shell']; "
            "print('private diagnostic',file=sys.stderr); print(json.dumps({'status':'ok'}))"
        ) + ["literal;not-a-shell"]
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            result = worker.main(["--db", "secret-db", "--once", "--", *argv])
        self.assertEqual(result, 0)
        self.assertEqual(out.getvalue(), "")
        self.assertEqual(err.getvalue(), "")
        self.rt.claim.assert_called_once_with("secret-db", NOW, 300)
        self.rt.commit.assert_called_once_with("secret-db", "secret-job", "secret-token", {"status": "ok"}, NOW)
        self.rt.defer.assert_not_called()

    def test_failure_and_invalid_decision_defer_without_diagnostics(self):
        cases = [
            (fixture("import sys;print('PRIVATE',file=sys.stderr);sys.exit(3)"), 1),
            (fixture("print('PRIVATE')"), 1),
            (fixture("print('[1]')"), 1),
            (fixture("import time;time.sleep(2)"), 0.1),
            (fixture("print('{}')"), 1),
            (fixture("print('{\"a\":1,\"a\":2}')"), 1),
        ]
        self.rt.commit.side_effect = ValueError("PRIVATE")
        for argv, timeout in cases:
            self.rt.defer.reset_mock()
            with self.subTest(argv=argv), redirect_stderr(io.StringIO()) as err:
                rc = worker.main(["--db", "secret-db", "--timeout-seconds", str(timeout), "--", *argv])
                self.assertEqual(rc, 1)
                self.assertNotIn("PRIVATE", err.getvalue())
                self.rt.defer.assert_called_once_with("secret-db", "secret-job", "secret-token", NOW, 60)

    def test_inspection_pass_only_adds_runtime_authorized_opened_bodies(self):
        requests = [{"kind": "mail", "id": "allowed"}]
        opened = [{"kind": "mail", "id": "allowed", "body": "allowed text"}]
        self.rt.inspect.return_value = opened
        argv = fixture(
            "import json,sys; d=json.load(sys.stdin); "
            "o=d.pop('opened',None); assert d==" + repr(PACKET) + "; "
            "assert o in (None," + repr(opened) + "); "
            "print(json.dumps({'status':'ok'} if o else {'inspect':" + repr(requests) + "}))"
        )
        self.assertEqual(worker.main(["--db", "secret-db", "--", *argv]), 0)
        self.rt.inspect.assert_called_once_with("secret-db", "secret-job", "secret-token", requests, NOW)
        self.rt.commit.assert_called_once_with("secret-db", "secret-job", "secret-token", {"status": "ok"}, NOW)

    def test_second_inspection_attempt_defers(self):
        self.rt.inspect.return_value = []
        argv = fixture("print(" + repr(json.dumps({"inspect": [{"kind": "world", "id": "item"}]})) + ")")
        with redirect_stderr(io.StringIO()):
            self.assertEqual(worker.main(["--db", "secret-db", "--", *argv]), 1)
        self.rt.inspect.assert_called_once()
        self.rt.commit.assert_not_called()
        self.rt.defer.assert_called_once()

    def test_poll_waits_when_idle_and_respects_attempt_cap(self):
        self.rt.claim.side_effect = [None, JOB]
        with patch.object(worker.time, "monotonic", side_effect=[0, 0, 2, 2]), patch.object(worker.time, "sleep") as sleep:
            with patch.object(worker, "run_provider", return_value={}):
                rc = worker.main(["--db", "secret-db", "--poll-seconds", "2", "--max-jobs", "1", "--", "fixture"])
            self.assertEqual(rc, 0)
            sleep.assert_called_once_with(0.25)
        self.assertEqual(self.rt.claim.call_count, 2)


    def test_max_jobs_drains_ready_jobs_without_poll_mode(self):
        self.rt.claim.side_effect = [JOB, JOB, None]
        with patch.object(worker, "run_provider", return_value={}):
            rc=worker.main(["--db","fixture-db","--max-jobs","2","--","fixture"])
        self.assertEqual(rc,0)
        self.assertEqual(self.rt.commit.call_count,2)
        self.assertEqual(self.rt.claim.call_count,2)

if __name__ == "__main__":
    unittest.main()

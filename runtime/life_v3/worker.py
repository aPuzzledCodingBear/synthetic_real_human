"""Explicit, foreground provider runner for the virtual-life v3 queue."""

import argparse
import json
import math
import signal
import subprocess
import sys
import tempfile
import threading
import time

if __package__:
    from . import runtime
else:
    import runtime


MAX_RESPONSE_BYTES = 1024 * 1024


def _reject_constant(value):
    raise ValueError("non-finite JSON number")


def _finite_float(value):
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("non-finite JSON number")
    return result


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def run_provider(argv, packet, timeout_seconds):
    """Invoke exactly the configured argv; never expose provider diagnostics."""
    payload = json.dumps(packet, ensure_ascii=False, allow_nan=False).encode("utf-8")
    # A file avoids buffering untrusted output in memory. Only read a bounded prefix.
    with tempfile.TemporaryFile() as stdout:
        subprocess.run(
            argv,
            input=payload,
            stdout=stdout,
            stderr=subprocess.DEVNULL,
            timeout=timeout_seconds,
            shell=False,
            check=True,
        )
        stdout.seek(0)
        response = stdout.read(MAX_RESPONSE_BYTES + 1)
    if len(response) > MAX_RESPONSE_BYTES:
        raise ValueError("provider response exceeds limit")
    decision = json.loads(
        response.decode("utf-8"),
        parse_constant=_reject_constant,
        parse_float=_finite_float,
        object_pairs_hook=_object,
    )
    if not isinstance(decision, dict):
        raise ValueError("provider response must be one JSON object")
    return decision


def process_one(db_path, argv, timeout_seconds, lease_seconds, retry_seconds):
    """Return idle, committed, or deferred. Queue failures propagate to the caller."""
    job = runtime.claim(db_path, runtime.now_utc(), lease_seconds)
    if job is None:
        return "idle"
    try:
        deadline = time.monotonic() + timeout_seconds
        decision = run_provider(argv, job["packet"], timeout_seconds)
        if set(decision) == {"inspect"}:
            requests = decision["inspect"]
            if not isinstance(requests, list) or not requests or any(
                not isinstance(req, dict) or set(req) != {"kind", "id"}
                or req["kind"] not in ("world", "mail")
                or not isinstance(req["id"], str) or not req["id"]
                for req in requests
            ):
                raise ValueError("invalid inspection request")
            opened = runtime.inspect(
                db_path, job["job_id"], job["token"], requests, runtime.now_utc()
            )
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("provider budget exhausted")
            decision = run_provider(argv, {**job["packet"], "opened": opened}, remaining)
            if set(decision) == {"inspect"}:
                raise ValueError("only one inspection round is allowed")
        runtime.commit(db_path, job["job_id"], job["token"], decision, runtime.now_utc())
    except (Exception, KeyboardInterrupt) as error:
        # Runtime owns the transaction/lease check and rejects invalid decisions.
        # Do not report success if there is no durable defer. Lease expiry is the fallback.
        runtime.defer(db_path, job["job_id"], job["token"], runtime.now_utc(), retry_seconds)
        if isinstance(error, KeyboardInterrupt):
            raise
        return "deferred"
    return "committed"


def _positive_int(value):
    result = int(value)
    if result < 1:
        raise argparse.ArgumentTypeError("must be positive")
    return result


def _positive_seconds(value):
    result = float(value)
    if not math.isfinite(result) or result <= 0:
        raise argparse.ArgumentTypeError("must be finite and positive")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Run the life-v3 queue in the foreground with an explicit provider.",
        usage="%(prog)s --db PATH [options] -- PROVIDER [ARG ...]",
    )
    parser.add_argument("--db", required=True, help="SQLite queue path")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true", help="check one job, then exit (default)")
    mode.add_argument("--poll-seconds", type=_positive_seconds, help="wait this long after an empty or failed check")
    parser.add_argument("--max-jobs", type=_positive_int, help="exit after this many claimed jobs (including deferrals)")
    parser.add_argument("--max-errors", type=_positive_int, help="exit unsuccessfully after this many deferrals")
    parser.add_argument("--timeout-seconds", type=_positive_seconds, default=120.0)
    parser.add_argument("--lease-seconds", type=_positive_int, default=300)
    parser.add_argument("--retry-seconds", type=_positive_int, default=60)
    args = list(sys.argv[1:] if argv is None else argv)
    provider = []
    if "--" in args:
        split = args.index("--")
        provider, args = args[split + 1 :], args[:split]
    config = parser.parse_args(args)
    if not provider or not provider[0]:
        parser.error("an explicit provider command after -- is required")
    if config.timeout_seconds >= config.lease_seconds:
        parser.error("--timeout-seconds must be less than --lease-seconds")

    stopping = False
    previous = {}

    def request_stop(*_):
        nonlocal stopping
        stopping = True

    if threading.current_thread() is threading.main_thread():
        for sig in (signal.SIGINT, signal.SIGTERM):
            previous[sig] = signal.signal(sig, request_stop)
    attempts = errors = 0
    try:
        while not stopping:
            try:
                result = process_one(
                    config.db, provider, config.timeout_seconds, config.lease_seconds,
                    config.retry_seconds,
                )
            except KeyboardInterrupt:
                return 130
            except Exception:
                print("Worker could not update the queue; any held lease can expire.", file=sys.stderr)
                return 1
            if result != "idle":
                attempts += 1
            if result == "deferred":
                errors += 1
                print("Provider decision failed; job deferred.", file=sys.stderr)
            if config.max_errors is not None and errors >= config.max_errors:
                return 1
            if (config.max_jobs is not None and attempts >= config.max_jobs) or (
                config.poll_seconds is None and (config.max_jobs is None or result == "idle")
            ):
                return int(result == "deferred")
            if result != "committed" and config.poll_seconds is not None:
                next_check = time.monotonic() + config.poll_seconds
                while not stopping:
                    remaining = next_check - time.monotonic()
                    if remaining <= 0:
                        break
                    time.sleep(min(0.25, remaining))
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)
    return 0


if __name__ == "__main__":
    sys.exit(main())

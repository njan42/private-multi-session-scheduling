"""Two-party MP-SPDZ run with Semi2k preprocessing."""

import argparse
import gzip
import hashlib
import json
from pathlib import Path
import platform
import random
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
UPSTREAM = HERE / "upstream"
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from plaintext_protocol import reference

PHASES = {1: "correlations", 2: "binding", 3: "scoring", 4: "selection",
          5: "updates", 6: "release", 7: "application_online",
          8: "eligibility", 9: "tournament", 10: "decoding",
          11: "mask_sampling", 12: "correlation_products"}
MODES = ("direct", "fresh", "reuse")
BUDGETS = [2, 4, 8, 16]
PEOPLE = [4, 8, 16, 32, 64, 128, 256]
TIMES = [4, 8, 16, 32, 64, 128, 256]
TIMER = re.compile(r"Time(\d+) = ([\deE.+-]+) seconds \(([\deE.+-]+) MB, (\d+) rounds\)")


def ports():
    with socket.socket() as a, socket.socket() as b:
        a.bind(("127.0.0.1", 0))
        b.bind(("127.0.0.1", 0))
        return [s.getsockname()[1] for s in (a, b)]


def pair(cwd, executable, program, options):
    (cwd / "hosts").write_text("".join(f"127.0.0.1:{p}\n" for p in ports()))
    start = time.perf_counter()
    processes = []
    with tempfile.TemporaryFile(mode="w+t") as log0, tempfile.TemporaryFile(mode="w+t") as log1:
        try:
            for party, log in enumerate((log0, log1)):
                args = [str(UPSTREAM / executable), "-p", str(party), "-N", "2", "-ip", "hosts",
                        *options, program]
                processes.append(subprocess.Popen(args, cwd=cwd, stdout=log, stderr=subprocess.STDOUT))
            for proc in processes:
                proc.wait(timeout=180)
            elapsed = time.perf_counter() - start
            outputs = []
            for proc, log in zip(processes, (log0, log1)):
                log.seek(0)
                output = log.read()
                if proc.returncode:
                    raise RuntimeError(f"{executable} exited {proc.returncode}:\n{output}")
                outputs.append(output)
            return elapsed, outputs
        finally:
            for proc in processes:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()


def phase_counters(log):
    counters = {PHASES[int(number)]: dict(seconds=float(seconds), sent_mb=float(mb), rounds=int(rounds))
                for number, seconds, mb, rounds in TIMER.findall(log) if int(number) in PHASES}
    missing = set(PHASES.values()) - counters.keys() - {"updates"}
    if missing:
        raise RuntimeError(f"Missing phase counters {sorted(missing)}:\n{log}")
    return counters


def run_trial(program, inputs, expected, files, batch):
    with tempfile.TemporaryDirectory(prefix="semi2k-trial-") as directory:
        work = Path(directory)
        (work / "Programs").symlink_to(UPSTREAM / "Programs", target_is_directory=True)
        (work / "libSPDZ.so").symlink_to(UPSTREAM / "libSPDZ.so")
        (work / "Player-Data").mkdir()
        pad = [secrets.randbits(1) for _ in inputs]
        for j, values in enumerate((pad, [a ^ b for a, b in zip(inputs, pad)])):
            (work / f"Player-Data/Input-P{j}-0").write_text(" ".join(map(str, values)) + "\n")
        offline_seconds, offline_logs = (pair(work, "semi2k-offline.x", program, ["-b", str(batch)])
                                         if files else (0.0, []))
        wall, outputs = pair(work, "semi2k-party.x", program,
                             ["-b", str(batch), "-OF", "."] + (["-F"] if files else []))
    for j, log in enumerate(outputs):
        found = re.search(r"Selected:\s*\[([^\]]+)\]", log)
        if found is None or list(map(int, re.findall(r"\d+", found[1]))) != expected:
            raise RuntimeError(f"Expected {expected}. Party {j} log:\n{log}")
    parties = [phase_counters(log) for log in outputs]
    offline_bytes = [int(re.search(r"Offline reported bytes: (\d+)", log)[1]) for log in offline_logs]
    vm_sent_mb = float(re.search(r"Global data sent = ([\deE.+-]+) MB", outputs[0])[1])
    return dict(cold_seconds=wall+offline_seconds, program_process_seconds=wall,
                generic_offline_process_seconds=offline_seconds, parties=parties,
                generic_offline_reported_bytes=sum(offline_bytes),
                vm_global_sent_mb=vm_sent_mb,
                output=expected, program_logs=outputs, generic_offline_logs=offline_logs)


def compile_program(workload, mode, n, m, k, leader_count, split=False):
    args = [workload, mode, str(n), str(m), str(k)]
    if workload == "leaders":
        args.append(str(leader_count))
    options = ["-R", "64"]
    if split:
        options.extend(["-Z", "2"])
    subprocess.run([sys.executable, "compile.py", *options, "greedy_coverage", *args],
                   cwd=UPSTREAM, check=True, stdout=subprocess.PIPE)
    return "greedy_coverage-" + "-".join(args)


def benchmark(args, n, m, budgets, metadata):
    rng = random.Random(args.seed)
    matrix = [[int(rng.random() < args.density) for _ in range(m)] for _ in range(n)]
    count = min(10, m) if args.feasible_count is None else args.feasible_count
    feasible = sorted(rng.sample(range(m), count))
    inputs = [bit for row in matrix for bit in row]
    leader_rng = random.Random(args.seed + 1)
    leaders = [[int(leader_rng.random() < args.leader_density) for _ in range(m)]
               for _ in range(args.leader_count)] if "leaders" in args.workloads else []
    leader_times = [t for t in range(m) if any(row[t] for row in leaders)]
    results = []

    for k in budgets:
        for workload in args.workloads:
            active_inputs = inputs
            available = range(m)
            if workload == "interviewer":
                available = feasible
                active_inputs = inputs + [int(t in feasible) for t in range(m)]
            elif workload == "leaders":
                available = leader_times
                active_inputs = inputs + [bit for row in leaders for bit in row]
            restricted = [[row[t] for t in available] for row in matrix]
            chosen = reference(restricted, min(k, len(available))) if available else []
            selected = {available[t] for t in chosen}
            expected = [int(t in selected) for t in range(m)]
            covered = sum(any(row[t] for t in selected) for row in matrix)
            programs = {mode: compile_program(workload, mode, n, m, k, args.leader_count, args.split)
                        for mode in MODES}
            for rep in range(args.repetitions):
                shift = rep % len(MODES)
                for mode in MODES[shift:] + MODES[:shift]:
                    measured = run_trial(programs[mode], active_inputs, expected, args.files, args.batch)
                    results.append(dict(measured, k=k, mode=mode, workload=workload, repetition=rep,
                                        fixture_covered=covered))
                    online_mb = sum(p["application_online"]["sent_mb"] for p in measured["parties"])
                    print(f"{n}x{m} k={k} {workload} {mode}: {online_mb:.6f} MB online", flush=True)

    return dict(metadata, status="passed", n=n, m=m, seed=args.seed, density=args.density,
                workloads=args.workloads, feasible_fixture_count=count, repetitions=args.repetitions,
                leader_count=len(leaders), leader_density=args.leader_density,
                leader_feasible_fixture_count=len(leader_times),
                batch=args.batch, file_preprocessing=args.files, runs=results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--n", type=int, default=100)
    parser.add_argument("--m", type=int, default=30)
    parser.add_argument("--grid", action="store_true",
                        help="run the default powers-of-two coverage grid")
    parser.add_argument("--people-grid", type=int, nargs="+", help="participant counts for a crossed grid")
    parser.add_argument("--time-grid", type=int, nargs="+", help="candidate counts for a crossed grid")
    parser.add_argument("--budgets", type=int, nargs="+")
    parser.add_argument("--skip-infeasible-budgets", action="store_true",
                        help="skip size/budget combinations with more picks than candidates")
    parser.add_argument("--repetitions", type=int)
    parser.add_argument("--batch", type=int, default=1000)
    parser.add_argument("--workloads", nargs="+", choices=("coverage", "interviewer", "leaders"))
    parser.add_argument("--leader-count", type=int, default=2)
    parser.add_argument("--leader-density", type=float, default=.35)
    parser.add_argument("--density", type=float, default=.35)
    parser.add_argument("--seed", type=int, default=2954)
    parser.add_argument("--feasible-count", type=int, help="number of feasible times in the secret fixture")
    parser.add_argument("--files", action="store_true", help="generate genuine preprocessing files for each run")
    parser.add_argument("--split", action="store_true", help="compile with two-party local share conversion (-Z 2)")
    parser.add_argument("--output", type=Path, required=True, help="output .json or .json.gz")
    args = parser.parse_args()
    people = args.people_grid or (PEOPLE if args.grid else [args.n])
    times = args.time_grid or (TIMES if args.grid else [args.m])
    args.budgets = args.budgets or (BUDGETS if args.grid else [4, 8])
    args.workloads = args.workloads or (("coverage",) if args.grid else ("coverage", "interviewer"))
    if args.repetitions is None:
        args.repetitions = 1 if args.grid else 5
    args.skip_infeasible_budgets = args.skip_infeasible_budgets or args.grid
    if not all(0 < n < 16383 for n in people):
        parser.error("participant counts must be between 1 and 16382")
    budget_limit = max(times) if args.skip_infeasible_budgets else min(times)
    if min(args.budgets) < 1:
        parser.error("budgets must be positive")
    if args.skip_infeasible_budgets:
        if min(args.budgets) > budget_limit:
            parser.error("at least one budget must fit a candidate count")
    elif max(args.budgets) > budget_limit:
        parser.error("budgets must fit every candidate count")
    if args.repetitions < 1 or args.batch < 1 or not 0 <= args.density <= 1:
        parser.error("repetitions and batch must be positive and density must be between 0 and 1")
    if args.leader_count < 1 or not 0 <= args.leader_density <= 1:
        parser.error("leader count must be positive and leader density must be between 0 and 1")
    if args.feasible_count is not None and not 0 <= args.feasible_count <= min(times):
        parser.error("feasible count must be between zero and the smallest candidate count")
    for values in (people, times, args.budgets, args.workloads):
        if len(set(values)) != len(values):
            parser.error("grid counts, budgets, and workloads must be unique")

    source = (HERE / "greedy_coverage.mpc").read_bytes()
    destination = UPSTREAM / "Programs/Source/greedy_coverage.mpc"
    if not destination.exists() or destination.read_bytes() != source:
        destination.write_bytes(source)
    metadata = dict(
        revision=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=UPSTREAM, text=True).strip(),
        platform=platform.platform(),
        program_sha256=hashlib.sha256(source).hexdigest(),
    )
    if args.split:
        metadata["compile_options"] = ["-R", "64", "-Z", "2"]
    budgets_by_time = {m: [k for k in args.budgets if k <= m] for m in times}
    fixtures = [benchmark(args, n, m, budgets_by_time[m], metadata)
                for n in people for m in times if budgets_by_time[m]]
    result = {"fixtures": fixtures} if args.grid or args.people_grid or args.time_grid else fixtures[0]
    payload = (json.dumps(result, indent=2) + "\n").encode()
    if args.output.suffix == ".gz":
        payload = gzip.compress(payload, mtime=0)
    args.output.write_bytes(payload)


if __name__ == "__main__":
    main()

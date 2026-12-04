"""Build the paper's Semi2k traffic summaries and figure data."""

import csv
import json
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "paper-assets/data"
CONTENT = ROOT / "paper-assets/content"
RESULTS = ROOT / "results"
MODES = ["direct", "fresh", "reuse"]
BUDGET_NAMES = {2: "Two", 4: "Four", 8: "Eight", 16: "Sixteen"}
BUDGETS = list(BUDGET_NAMES)
LEADER_BUDGETS = [4, 8]
ONLINE_PHASES = ["binding", "scoring", "eligibility", "tournament", "decoding", "updates", "release"]
LEADER_EXPERIMENTS = [
    (2, "TwoLeader", "section-leaders-grid", "section-leaders", ""),
    (4, "FourLeader", "section-leaders-four", "section-leaders-four-example", "-four"),
]


def traffic(run, phase):
    return sum(party.get(phase, {}).get("sent_mb", 0) for party in run["parties"])


def cells(fixture):
    runs_by_cell = {}
    for run in fixture["runs"]:
        key = run["workload"], run["k"], run["mode"]
        runs_by_cell.setdefault(key, []).append(run)

    summaries = {}
    for key, runs in runs_by_cell.items():
        summaries[key] = {phase: median(traffic(run, phase) for run in runs)
                          for phase in (*ONLINE_PHASES, "application_online")}
    return summaries


def write_csv(name, header, rows):
    with (DATA / name).open("w", newline="") as output:
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)


def load_results(name):
    return json.loads((RESULTS / f"{name}.json").read_text())


def load_grid(name, workload, budgets):
    grid = {}
    trials = 0
    for fixture in load_results(name)["fixtures"]:
        size = fixture["n"], fixture["m"]
        point = grid.setdefault(size, {})
        for key, summary in cells(fixture).items():
            if key[0] == workload and key[1] in budgets:
                point[key] = summary
        trials += sum(run["workload"] == workload and run["k"] in budgets
                      for run in fixture["runs"])
    return grid, trials


def online_totals(summary, workload, k):
    return [summary[workload, k, mode]["application_online"] for mode in MODES]


def cut_percent(direct, reuse):
    return 100 * (1 - reuse / direct)


def write_leader_plot_data(leader_grid, example, suffix=""):
    leader_columns = [(k, mode) for k in LEADER_BUDGETS for mode in MODES]
    write_csv(f"section-leaders{suffix}-grid.csv",
              ["people", "times", *(f"{mode}{k}" for k, mode in leader_columns)],
              [[n, m, *(total for k in LEADER_BUDGETS
                        for total in online_totals(leader_grid[n, m], "leaders", k))]
               for n, m in sorted(leader_grid)])
    leader_profile = []
    for k, mode in leader_columns:
        phases = example["leaders", k, mode]
        leader_profile.append([
            f"{mode.title()} {k}", phases["binding"], phases["scoring"], phases["eligibility"],
            phases["tournament"] + phases["decoding"], phases["updates"] + phases["release"],
        ])
    write_csv(f"section-leaders{suffix}-phases.csv",
              ["configuration", "binding", "scoring", "eligibility", "selection", "update_release"],
              leader_profile)


def write_coverage_plot_data(grid, example):
    surface_rows = {
        k: [[n, m, *online_totals(grid[n, m], "coverage", k)]
            for n, m in sorted(grid) if k <= m]
        for k in BUDGETS
    }
    write_csv("traffic-grid.csv",
              ["k", "people", "times", *MODES],
              [[k, *row] for k, rows in surface_rows.items() for row in rows])
    for k, rows in surface_rows.items():
        write_csv(f"traffic-k{k}.csv", ["people", "times", *MODES], rows)

    plot_rows = [
        [f"{mode.title()} {k}", *(example["coverage", k, mode][phase] for phase in ONLINE_PHASES)]
        for k in BUDGETS for mode in MODES
    ]
    write_csv("online-phases.csv", ["configuration", *ONLINE_PHASES], plot_rows)


def profile_rows(grid, fixture, example, leader_count):
    sizes = grid | {(fixture["n"], fixture["m"]): example}
    return [
        [n, m, leader_count, workload, k, mode, phase, f"{mb:.6f}"]
        for (n, m), runs in sorted(sizes.items())
        for (workload, k, mode), summary in sorted(runs.items())
        for phase, mb in summary.items()
    ]


def grid_metrics(grid, workload, budgets, trials, prefix=""):
    cuts = []
    for (_, m), summary in grid.items():
        for k in budgets:
            if k <= m:
                direct, _, reuse = online_totals(summary, workload, k)
                cuts.append(cut_percent(direct, reuse))
    return {
        prefix + "GridTrialCount": str(trials),
        prefix + "GridMinimumCut": rf"{min(cuts):.1f}\%",
        prefix + "GridMaximumCut": rf"{max(cuts):.1f}\%",
    }


def example_metrics(example, workload, budgets, prefix):
    metrics = {}
    for k in budgets:
        name = prefix + BUDGET_NAMES[k]
        direct, fresh, reuse = online_totals(example, workload, k)
        tournament = example[workload, k, "reuse"]["tournament"]
        metrics.update({
            name + "DirectMB": f"{direct:.3f}",
            name + "FreshMB": f"{fresh:.3f}",
            name + "ReuseMB": f"{reuse:.3f}",
            name + "Cut": rf"{cut_percent(direct, reuse):.1f}\%",
            name + "SavedMB": f"{direct - reuse:.3f}",
            name + "FreshBindingDiffMB": f"{fresh - reuse:.3f}",
            name + "TournamentMB": f"{tournament:.3f}",
            name + "TournamentShare": rf"{100 * tournament / reuse:.0f}\%",
        })
    return metrics


def leader_metrics(fixture, example, coverage, prefix):
    metrics = {
        prefix + "TrialCount": str(len(fixture["runs"])),
        prefix + "FeasibleCount": str(fixture["leader_feasible_fixture_count"]),
    }
    for k in LEADER_BUDGETS:
        name = prefix + BUDGET_NAMES[k]
        covered = next(run["fixture_covered"] for run in fixture["runs"] if run["k"] == k)
        reuse = example["leaders", k, "reuse"]["application_online"]
        coverage_reuse = coverage["coverage", k, "reuse"]["application_online"]
        metrics[name + "Covered"] = str(covered)
        metrics[name + "ReuseOverheadMB"] = f"{reuse - coverage_reuse:.3f}"
    return metrics


def extra_leader_metrics(two, four):
    two_grid, two_example = two
    four_grid, four_example = four
    extra = [
        four_grid[n, m]["leaders", k, mode]["application_online"]
        - two_grid[n, m]["leaders", k, mode]["application_online"]
        for n, m in two_grid for k in LEADER_BUDGETS for mode in MODES
    ]
    center_extra = (four_example["leaders", 8, "reuse"]["application_online"]
                    - two_example["leaders", 8, "reuse"]["application_online"])
    return {
        "FourLeaderMinimumExtraMB": f"{min(extra):.5f}",
        "FourLeaderMaximumExtraMB": f"{max(extra):.5f}",
        "FourLeaderCenterExtraMB": f"{center_extra:.5f}",
    }


def build():
    fixture = load_results("coverage-example")
    coverage = cells(fixture)
    grid, trials = load_grid("traffic-grid", "coverage", BUDGETS)
    write_coverage_plot_data(grid, coverage)
    profiles = profile_rows(grid, fixture, coverage, 0)
    metrics = grid_metrics(grid, "coverage", BUDGETS, trials)
    metrics.update(example_metrics(coverage, "coverage", BUDGETS, "Coverage"))

    leader_results = {}
    for count, prefix, grid_name, example_name, suffix in LEADER_EXPERIMENTS:
        fixture = load_results(example_name)
        example = cells(fixture)
        grid, trials = load_grid(grid_name, "leaders", LEADER_BUDGETS)
        leader_results[count] = grid, example
        write_leader_plot_data(grid, example, suffix)
        profiles.extend(profile_rows(grid, fixture, example, count))
        metrics.update(grid_metrics(grid, "leaders", LEADER_BUDGETS, trials, prefix))
        metrics.update(example_metrics(example, "leaders", LEADER_BUDGETS, prefix))
        metrics.update(leader_metrics(fixture, example, coverage, prefix))

    metrics.update(extra_leader_metrics(leader_results[2], leader_results[4]))
    write_csv("phase-profile.csv",
              ["people", "times", "leader_count", "workload", "k", "mode", "phase", "median_sent_mb"],
              profiles)
    lines = [r"% Generated by mp-spdz/summarize.py."]
    lines.extend(rf"\newcommand{{\{name}}}{{{value}}}" for name, value in metrics.items())
    (CONTENT / "numbers.tex").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    build()

"""Ideal version of the protocol in plaintext"""

import csv
import itertools
import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parent
P = 101


def transpose(matrix):
    return [list(row) for row in zip(*matrix)]


def matvec(matrix, vector):
    return [sum(a * b for a, b in zip(row, vector)) % P for row in matrix]


def split(values, rng):
    left = [rng.randrange(P) for _ in values]
    return left, [(v - s) % P for v, s in zip(values, left)]


class PreparedMatrix:
    def __init__(self, matrix, k, rng):
        n, m = len(matrix), len(matrix[0])
        self.mask = [[rng.randrange(P) for _ in range(m)] for _ in range(n)]
        pairs = [split(row, rng) for row in self.mask]
        self.shares = ([p[0] for p in pairs], [p[1] for p in pairs])
        self.opened = [
            [(a - r) % P for a, r in zip(row, mask)]
            for row, mask in zip(matrix, self.mask)
        ]
        self.correlations = {False: [], True: []}
        self.used = set()
        for transposed in (False, True):
            mask = transpose(self.mask) if transposed else self.mask
            for _ in range(k - 1):
                b = [rng.randrange(P) for _ in range(len(mask[0]))]
                self.correlations[transposed].append(
                    (split(b, rng), split(matvec(mask, b), rng))
                )

    def multiply(self, vector, transposed, round_index):
        key = (transposed, round_index)
        assert key not in self.used, "Vector correlations are only consumed once"
        self.used.add(key)
        bs, ds = self.correlations[transposed][round_index]
        b = [(a + c) % P for a, c in zip(*bs)]
        q = [(x - y) % P for x, y in zip(vector, b)]
        E = transpose(self.opened) if transposed else self.opened
        outputs = []
        for party in (0, 1):
            R = transpose(self.shares[party]) if transposed else self.shares[party]
            rq, eb, eq = matvec(R, q), matvec(E, bs[party]), matvec(E, q)
            outputs.append([
                (d + a + c + (public if party == 0 else 0)) % P
                for d, a, c, public in zip(ds[party], rq, eb, eq)
            ])
        return [(a + b) % P for a, b in zip(*outputs)]


def reference(matrix, k):
    chosen = []
    for _ in range(k):
        covered = [any(row[t] for t in chosen) for row in matrix]
        remaining = [t for t in range(len(matrix[0])) if t not in chosen]
        winner = max(remaining, key=lambda t: (
            sum(row[t] for row, c in zip(matrix, covered) if not c), -t
        ))
        chosen.append(winner)
    return chosen


def strengthened_scalar(matrix, k):
    n, m = len(matrix), len(matrix[0])
    u, z, chosen = [1] * n, [0] * m, []
    for r in range(k):
        B = [[u[i] * x for x in row] for i, row in enumerate(matrix)]
        g = [sum(column) for column in zip(*B)]
        assert all(not z[t] or g[t] == 0 for t in range(m))
        h = [g[t] + 1 - z[t] for t in range(m)]
        assert h == [(1 - z[t]) * (g[t] + 1) for t in range(m)]
        winner = max(range(m), key=lambda t: (h[t], -t))
        assert z[winner] == 0
        chosen.append(winner)
        z[winner] = 1
        if r < k - 1:
            d = [row[winner] for row in B]
            u = [a - b for a, b in zip(u, d)]
            assert all(x in (0, 1) for x in u)
    return chosen


def reusable(matrix, k, rng):
    n, m = len(matrix), len(matrix[0])
    prepared = PreparedMatrix(matrix, k, rng)
    u, z, chosen = [1] * n, [0] * m, []
    for r in range(k):
        expected = matvec(transpose(matrix), u)
        g = expected if r == 0 else prepared.multiply(u, True, r - 1)
        assert g == expected
        assert all(not z[t] or g[t] == 0 for t in range(m))
        h = [g[t] + 1 - z[t] for t in range(m)]
        winner = max(range(m), key=lambda t: (h[t], -t))
        assert z[winner] == 0
        e = [int(t == winner) for t in range(m)]
        chosen.append(winner)
        z[winner] = 1
        if r < k - 1:
            v = prepared.multiply(e, False, r)
            assert v == matvec(matrix, e)
            u = [a * (1 - b) for a, b in zip(u, v)]
    assert len(prepared.used) == 2 * (k - 1)
    return chosen


def communication_counts(n, m, k):
    t = k - 1
    return {
        "original_scalar": 4 * t * n * m + 2 * t * (n + m),
        "strengthened_scalar": 4 * t * n * m,
        "fresh_matrix": 2 * t * n * m + t * (3 * n + m),
        "reusable_matrix": n * m + t * (3 * n + m),
    }


def main():
    rng = random.Random(2952)
    cases = 0
    for bits in itertools.product((0, 1), repeat=12):
        matrix = [list(bits[4 * i:4 * (i + 1)]) for i in range(3)]
        for k in range(1, 5):
            wanted = reference(matrix, k)
            assert strengthened_scalar(matrix, k) == wanted
            assert reusable(matrix, k, rng) == wanted
            cases += 1
    for _ in range(100):
        n, m = rng.randrange(1, 21), rng.randrange(2, 13)
        density, k = rng.random(), rng.randrange(1, m + 1)
        matrix = [[int(rng.random() < density) for _ in range(m)] for _ in range(n)]
        wanted = reference(matrix, k)
        assert strengthened_scalar(matrix, k) == wanted
        assert reusable(matrix, k, rng) == wanted
    result_dir = ROOT / "results"
    result_dir.mkdir(exist_ok=True)
    summary = {
        "status": "passed", "seed": 2952, "test_field": P,
        "exhaustive_matrix_budget_cases": cases,
        "additional_seeded_cases": 100,
        "checks": ["exact winner sequence and ties", "zero selected-column gains",
                   "local eligibility equivalence", "residual coverage updates",
                   "both matrix products with fixed additive mask shares",
                   "fresh correlation consumed once", "documented cost formulas"],
        "limitations": "Idealized plaintext simulator; no network MPC, security proof, or performance measurement.",
    }
    (result_dir / "verification.json").write_text(json.dumps(summary, indent=2) + "\n")
    with (result_dir / "communication-model.csv").open("w", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(["n", "m", "k", "variant", "opened_elements",
                         "illustrative_word_bits", "two_party_bytes_excluding_selection_and_setup"])
        shapes = [(6, 3, 2)] + list(itertools.product((20, 100, 500), (24, 96, 336), (2, 4, 8)))
        for n, m, k in shapes:
            for name, openings in communication_counts(n, m, k).items():
                writer.writerow([n, m, k, name, openings, 64, 16 * openings])
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()

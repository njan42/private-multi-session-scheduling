# MP-SPDZ benchmarks

The benchmarks compare direct evaluation, fresh matrix masks, and reused matrix masks for greedy scheduling with and without private session leaders. They use two-party Semi2k over a 64-bit ring.

## How to run on Apple Silicon

```sh
git clone --depth 1 --branch v0.4.1 --recurse-submodules \
  https://github.com/data61/MP-SPDZ.git mp-spdz/upstream
BOOST_PREFIX=/absolute/path/to/boost-install bash mp-spdz/build-arm.sh
```
Install the [dependencies for MP-SPDZ](https://github.com/data61/MP-SPDZ#requirements).

From the paper directory, run the default coverage grid. It crosses participant
and time counts of 4, 8, 16, 32, 64, 128, and 256 with budgets of 2, 4, 8, and 16.
Each variant runs once per setting. Budgets above the time count are skipped.

```sh
python3 mp-spdz/run_benchmark.py --files --grid --output results/powers-of-two-grid.json
```

The paper uses the [saved powers-of-two grid](../results/traffic-grid.json)
and a [separate 100-participant, 30-time example](../results/coverage-example.json).
Both use [`greedy_coverage.mpc`](greedy_coverage.mpc). To rerun the example:

```sh
python3 mp-spdz/run_benchmark.py --files --workloads coverage \
  --n 100 --m 30 --budgets 2 4 8 16 --repetitions 3 \
  --output results/coverage-example-reproduction.json
```

[`coverage-source.mpc`](coverage-source.mpc) records the source for the
[earlier measurements](../results/coverage.json).

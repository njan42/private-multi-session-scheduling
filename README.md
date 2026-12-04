# Privacy-Preserving Multi-Session Scheduling with Secure Greedy Coverage

[Read the final paper (PDF)](final-report.pdf)

Current scheduling tools like [when2meet](https://www.when2meet.com/), [doodle](https://doodle.com/), and [crabfit](https://crab.fit/) are built to solve the problem of finding a time that works for a group of people, but they also reveal information about individual schedules. This might be information that participants would prefer to keep private. Prior work has used secure multiparty computation (MPC) to select a single meeting time while keeping individual responses private. This paper extends that approach to a fixed budget of sessions trying to optimize coverage of participants. In each round, two non-colluding servers privately choose the time that covers the most participants who still need a session. The servers reveal only the selected times. We benchmark direct evaluation, fresh matrix masks, and a reused matrix mask in Semi2k to measure how reusing preparation across rounds reduces online communication.

## Directory structure

```text
.
├── README.md
├── final-report.bib
├── final-report.pdf
├── final-report.tex
├── mp-spdz/
│   ├── README.md
│   ├── build-arm.sh
│   ├── coverage-source.mpc
│   ├── greedy_coverage.mpc
│   ├── private_session_leader.mpc
│   ├── run_benchmark.py
│   └── summarize.py
├── paper-assets/
│   ├── colors.tex
│   ├── content/
│   ├── data/
│   └── graph.tex
├── plaintext_protocol.py
└── results/
```

See the [MP-SPDZ benchmark instructions](mp-spdz/README.md) to rebuild the paper or rerun the experiments.

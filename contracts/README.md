# Contracts

The shared data formats between backend, front end and the ML track.

- `examples/`: one example per model plus `claims.csv`; the mock server answers with these. All numbers are made up.
- `schemas/`: JSON schemas, generated from `src/orbitrust/contracts.py` with `python -m orbitrust schemas`; do not edit them by hand.

The Python models are the source of truth.
`pytest` checks that every example validates.

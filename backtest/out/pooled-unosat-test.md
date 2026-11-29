# UNOSAT, pooled over chips

Roles: test. Chips from `unosat_chips.json`; each building counts once.
AUC: highest rank after the start of fighting, damaged against undamaged, with a 95 % bootstrap interval.
Flagged: verdict supported or date differs.

| scorer | size | damaged | undamaged | AUC | 95 % | damaged flagged | undamaged flagged |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `cnn_c12` | >= 1000 m2 | 38 | 744 | 0.8994 | [0.84, 0.948] | 11 | 10 |
| `cnn_c12` | >= 2000 m2 | 14 | 199 | 0.8943 | [0.794, 0.971] | 11 | 10 |
| `cnn_c14` | >= 1000 m2 | 38 | 744 | 0.9126 | [0.859, 0.954] | 11 | 13 |
| `cnn_c14` | >= 2000 m2 | 14 | 199 | 0.9017 | [0.806, 0.974] | 11 | 13 |
| `departure` | >= 1000 m2 | 38 | 744 | 0.7989 | [0.704, 0.88] | 11 | 11 |
| `departure` | >= 2000 m2 | 14 | 199 | 0.8297 | [0.698, 0.939] | 11 | 11 |
| `departure_medstd` | >= 1000 m2 | 38 | 744 | 0.7875 | [0.676, 0.886] | 11 | 14 |
| `departure_medstd` | >= 2000 m2 | 14 | 199 | 0.7283 | [0.526, 0.908] | 11 | 14 |
| `vision` | >= 1000 m2 | 15 | 142 | 0.7261 | [0.578, 0.853] | 2 | 4 |
| `vision` | >= 2000 m2 | 7 | 40 | 0.7429 | [0.604, 0.866] | 2 | 4 |

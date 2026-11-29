# UNOSAT, pooled over chips

Roles: dev, test. Chips from `unosat_chips.json`; each building counts once.
AUC: highest rank after the start of fighting, damaged against undamaged, with a 95 % bootstrap interval.
Flagged: verdict supported or date differs.

| scorer | size | damaged | undamaged | AUC | 95 % | damaged flagged | undamaged flagged |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `bright` | >= 1000 m2 | 50 | 101 | 0.7551 | [0.662, 0.838] | 15 | 0 |
| `bright` | >= 2000 m2 | 26 | 20 | 0.7644 | [0.613, 0.886] | 15 | 0 |
| `departure` | >= 1000 m2 | 88 | 845 | 0.7624 | [0.701, 0.82] | 23 | 11 |
| `departure` | >= 2000 m2 | 40 | 219 | 0.7942 | [0.706, 0.875] | 23 | 11 |
| `departure_all` | >= 1000 m2 | 50 | 101 | 0.8203 | [0.742, 0.891] | 13 | 1 |
| `departure_all` | >= 2000 m2 | 26 | 20 | 0.8231 | [0.694, 0.931] | 13 | 1 |
| `departure_drop` | >= 1000 m2 | 50 | 101 | 0.5359 | [0.432, 0.637] | 10 | 0 |
| `departure_drop` | >= 2000 m2 | 26 | 20 | 0.6721 | [0.511, 0.823] | 10 | 0 |
| `departure_half` | >= 1000 m2 | 50 | 101 | 0.8281 | [0.748, 0.9] | 12 | 0 |
| `departure_half` | >= 2000 m2 | 26 | 20 | 0.8394 | [0.712, 0.944] | 12 | 0 |
| `departure_meanmad` | >= 1000 m2 | 50 | 101 | 0.8126 | [0.728, 0.891] | 11 | 0 |
| `departure_meanmad` | >= 2000 m2 | 26 | 20 | 0.8212 | [0.686, 0.936] | 11 | 0 |
| `departure_meanstd` | >= 1000 m2 | 50 | 101 | 0.8565 | [0.784, 0.92] | 15 | 0 |
| `departure_meanstd` | >= 2000 m2 | 26 | 20 | 0.9385 | [0.853, 0.99] | 15 | 0 |
| `departure_medstd` | >= 1000 m2 | 88 | 845 | 0.7712 | [0.706, 0.831] | 27 | 14 |
| `departure_medstd` | >= 2000 m2 | 40 | 219 | 0.7866 | [0.694, 0.87] | 27 | 14 |
| `departure_pooled` | >= 1000 m2 | 50 | 101 | 0.7779 | [0.693, 0.857] | 11 | 0 |
| `departure_pooled` | >= 2000 m2 | 26 | 20 | 0.7644 | [0.615, 0.893] | 11 | 0 |
| `departure_rss` | >= 1000 m2 | 50 | 101 | 0.8078 | [0.726, 0.881] | 13 | 0 |
| `departure_rss` | >= 2000 m2 | 26 | 20 | 0.8115 | [0.671, 0.933] | 13 | 0 |
| `departure_smooth` | >= 1000 m2 | 50 | 101 | 0.7613 | [0.679, 0.836] | 11 | 3 |
| `departure_smooth` | >= 2000 m2 | 26 | 20 | 0.6538 | [0.487, 0.8] | 11 | 3 |
| `departure_vv` | >= 1000 m2 | 50 | 101 | 0.7698 | [0.684, 0.846] | 12 | 0 |
| `departure_vv` | >= 2000 m2 | 26 | 20 | 0.7279 | [0.569, 0.875] | 12 | 0 |
| `logratio` | >= 1000 m2 | 50 | 101 | 0.7388 | [0.654, 0.818] | 13 | 0 |
| `logratio` | >= 2000 m2 | 26 | 20 | 0.6846 | [0.527, 0.83] | 13 | 0 |
| `pixel` | >= 1000 m2 | 50 | 101 | 0.7164 | [0.626, 0.804] | 14 | 2 |
| `pixel` | >= 2000 m2 | 26 | 20 | 0.7673 | [0.617, 0.902] | 14 | 2 |

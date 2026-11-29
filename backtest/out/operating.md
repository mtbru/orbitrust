# Operating points: insurer and claimant

Thresholds chosen on the validation chips (buildings of 1000 m² or more): insurer = at most 2% of undamaged buildings flagged, claimant = at least 80% of damaged buildings found. Read once on the test chips. A = same-pass rank, C = centred history.

| scorer, reference | size | average precision | insurer: recall, false alarms, precision | claimant: recall, false alarms, precision |
| --- | --- | --- | --- | --- |
| `departure`, A | >= 1000 m² | 0.483 | 0.816, 0.105, 0.284 | 0.921, 0.483, 0.089 |
| `departure`, A | >= 2000 m² | 0.586 | 0.857, 0.116, 0.343 | 0.929, 0.452, 0.126 |
| `departure`, C | >= 1000 m² | 0.516 | 0.658, 0.047, 0.417 | 0.868, 0.388, 0.102 |
| `departure`, C | >= 2000 m² | 0.617 | 0.643, 0.07, 0.391 | 0.929, 0.382, 0.146 |
| `cnn_c12`, A | >= 1000 m² | 0.595 | 0.711, 0.036, 0.5 | 1.0, 0.478, 0.096 |
| `cnn_c12`, A | >= 2000 m² | 0.688 | 0.714, 0.03, 0.625 | 1.0, 0.477, 0.128 |
| `cnn_c12`, C | >= 1000 m² | 0.57 | 0.421, 0.013, 0.615 | 0.921, 0.337, 0.122 |
| `cnn_c12`, C | >= 2000 m² | 0.597 | 0.429, 0.01, 0.75 | 0.929, 0.327, 0.167 |
| `cnn_s1_size`, A | >= 1000 m² | 0.628 | 0.789, 0.069, 0.37 | 1.0, 0.575, 0.082 |
| `cnn_s1_size`, A | >= 2000 m² | 0.625 | 0.714, 0.075, 0.4 | 1.0, 0.558, 0.112 |
| `cnn_s1_size`, C | >= 1000 m² | 0.628 | 0.737, 0.035, 0.519 | 0.974, 0.285, 0.149 |
| `cnn_s1_size`, C | >= 2000 m² | 0.626 | 0.571, 0.04, 0.5 | 1.0, 0.281, 0.2 |
| `departure_cnn`, A | >= 1000 m² | 0.66 | 0.842, 0.129, 0.25 | 0.921, 0.405, 0.104 |
| `departure_cnn`, A | >= 2000 m² | 0.685 | 0.857, 0.111, 0.353 | 0.929, 0.357, 0.155 |
| `departure_cnn`, C | >= 1000 m² | 0.614 | 0.842, 0.121, 0.262 | 0.868, 0.362, 0.109 |
| `departure_cnn`, C | >= 2000 m² | 0.719 | 0.857, 0.106, 0.364 | 0.857, 0.317, 0.16 |

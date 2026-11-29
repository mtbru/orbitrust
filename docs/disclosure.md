# What we prepared before kick-off

Kick-off was Friday 27 Nov 2026, 18:00 CET.
The hackathon has a fresh code rule: all code must be written at the hackathon or be publicly available.

Before kick-off we:

- researched the problem, the Register of Damage, the method literature and the competition;
- downloaded public data (Copernicus Sentinel-1 and Sentinel-2, UNOSAT damage assessments, the ETH Zurich label set, VIINA, UCDP, NASA FIRMS, OpenStreetMap buildings) and open model weights (TerraMind, Prithvi-EO-2.0, Copernicus-FM, SSL4EO-S12, SAM 2.1), each with its source and download time recorded;
- installed a Python environment with public libraries.

Some helper scripts written before kick-off were deleted on Friday night and written again after kick-off; none of them is part of this repository.
Three other helper scripts were written with the research on 26 Nov, before kick-off: one lists Sentinel-1 passes from the Copernicus catalogue, one fetches building outlines from OpenStreetMap, one simulates radar speckle. They are not part of this repository and their code is not part of the product; one building outline that the OpenStreetMap script fetched on 26 Nov is example data in `src/orbitrust/service/examples.json`.
This repository was published on 29 Nov 2026 as a single commit of the final state; the development history is in the team's private repository.

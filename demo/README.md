# Demo batch

`claims.json` holds 46 made-up claims for the Register view, written by `make_batch.py`.
The buildings and dates are public cases: the dated back-test sites (one claim with a wrong date on purpose, and the Epicentr store that was not hit) and Irpin buildings that UNOSAT assessed, one block with five claims to show grouping.
No real claimant data is used.

```bash
python demo/make_batch.py
python -m orbitrust batch demo/claims.json --label "Demo batch (made-up claims)"
```

Claims with the same claimed date share a cached 3 km chip when their building lies well inside it, so the Irpin claims cost no new radar requests.

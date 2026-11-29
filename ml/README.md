# Learned scorer (Flo)

Data preparation, training and evaluation for the learned scorer.

- Training scripts live here; the inference class that the engine calls goes to `src/orbitrust/scorers/`.
- Install with `pip install -r requirements.txt -r requirements-ml.txt`. On the M1 use `device = "mps"`.
- Weights go to `ml/weights/` (the small trained files are tracked in git), each with a note: data, split, commit, training time.
- Scripts over notebooks where possible, so others can re-run them; the code style in the README applies.

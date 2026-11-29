`result.json` and `manifest.json` as the code before the reference options (commit 3e22c70) serialised
`contracts/examples/result.json` of that commit: `Result.model_dump_json()` and
`record.canonical(record.manifest_for(result, {}, {}))`, each with a final newline.
`tests/test_default_output.py` checks that a result with every option off still serialises to these bytes.

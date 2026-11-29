# Keys

`issuer.pub` holds the issuer's public Ed25519 key, against which the records' signatures are checked.

The private key never enters the repository: it lives outside it, at the path in `ORBITRUST_SIGNING_KEY`.
`.gitignore` blocks `*.key` and `*.pem` here as a second guard.

`freetsa/` holds the public certificates of the timestamp authority freetsa.org (`tsa.crt`, `cacert.pem`, downloaded from https://freetsa.org/files/ on 28 Nov 2026), used to check the RFC 3161 token `manifest.tsr` of each record.

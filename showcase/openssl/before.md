# OpenSSL

OpenSSL is a robust, commercial-grade, full-featured open-source toolkit for the TLS, DTLS, and QUIC protocols and a general-purpose cryptography library.

## Architecture

Applications and the `openssl(1)` CLI call into `libssl` for TLS/DTLS/QUIC and X.509 verification, and into `libcrypto` EVP APIs backed by pluggable providers (`default`, `fips`, `base`, `legacy`).

## Components

- `libssl`: TLS, DTLS, and QUIC protocol state machines and handshakes
- `libcrypto`: EVP symmetric/asymmetric crypto, digests, KDFs, ASN.1, X.509
- `providers/`: Dynamically loaded algorithm sets (`default`, `fips`, `legacy`)
- `openssl(1)`: Command-line utility for certs, chains, keys, and TLS probes

## CLI Examples

```sh
openssl version -a
openssl x509 -in cert.pem -noout -subject -dates
openssl s_client -connect example.com:443 -servername example.com </dev/null
```

Official docs: https://docs.openssl.org/
Security reports: openssl-security@openssl.org

# curl

curl is a command-line tool and library for transferring data with URLs.

## Pipeline

curl parses a URL across 25+ schemes, resolves DNS and transport (TCP/QUIC/TLS/proxies), runs the negotiated protocol (HTTP/1.1, HTTP/2, HTTP/3, FTP, FTPS, SFTP, SMTP, IMAP, POP3), and streams output to stdout or a file.

## Protocols

- HTTP / HTTPS / HTTP3: Redirects, cookies, auth, compression, multipart, QUIC
- FTP / FTPS / SFTP / SCP: Resume, passive/active mode, directory listings, SSH
- SMTP / IMAP / POP3: TLS mail submission, retrieval, and SASL auth
- libcurl Easy & Multi: Blocking single-handle or event-driven parallel I/O

## Quick Start

```sh
curl -sSLI https://example.com
curl -sS -o /dev/null -w "dns=%{time_namelookup}s ttfb=%{time_starttransfer}s\n" https://example.com
```

Official site: https://curl.se/

# Reverse proxy examples

These are the exact files the automated compatibility tests load on every change. Each test run starts a real proxy in front of the built Triggarr image and signs in through it in a real browser over HTTPS. Copy the file that matches your proxy, replace the certificate paths (`/certs/fullchain.pem` and `/certs/privkey.pem`) with your own, and change the host name where the file marks it.

## Which file is for what

| File | Proxy | What it is for | Recommended |
|---|---|---|---|
| `nginx.conf` | nginx | A site at the root of its own host name | Yes |
| `nginx-host-rewrite.conf` | nginx | Shows what happens with nginx's default Host handling. It is tested so the behavior is on record | No, shown for explanation only. Use `nginx.conf`. |
| `swag-style.conf` | nginx with SWAG's conventions | A site on the standard HTTPS port (443) | Yes, for port 443 |
| `swag-style-custom-port.conf` | nginx with SWAG's conventions | A site on any HTTPS port other than 443 | Yes, for any other port |
| `traefik-static.yml` and `traefik-dynamic.yml` | Traefik | A site at the root of its own host name. The two files are used together | Yes |
| `Caddyfile` | Caddy | A site at the root of its own host name | Yes |
| `subpath-nginx.conf` | nginx | Triggarr under `/triggarr` | Yes, for a sub-path |
| `subpath-traefik-dynamic.yml` | Traefik | Triggarr under `/triggarr`. Used with `traefik-static.yml` | Yes, for a sub-path |
| `subpath-Caddyfile` | Caddy | Triggarr under `/triggarr` | Yes, for a sub-path |

The linuxserver/swag image itself is not used in the tests. The SWAG-style files are plain nginx with SWAG's conventions.

## Settings every setup needs

- Forward the original Host header, including its port. In nginx this is `proxy_set_header Host $http_host;`. Traefik and Caddy keep it by default, so do not add a line that changes it.
- Send `X-Forwarded-Proto` and `X-Forwarded-For`. The nginx files set both. Traefik and Caddy set them on their own and ignore any value a client sent.
- Set `TRUSTED_PROXY_IPS` on Triggarr to the proxy's own address. Do not use `TRUSTED_PROXY_IPS=*`: any client could then fake its address.
- For a sub-path, start Triggarr with `ROOT_PATH=/triggarr` and have the proxy remove the prefix before it forwards the request.

Triggarr does not use `X-Forwarded-Host`. It ignores that header, and none of these files sets it.

## What you will see if a setting is missing

These are the cases the tests observed.

- **The Host header is rewritten.** This is nginx's default when the Host line is left out (`nginx-host-rewrite.conf`). The sign-in page loads, but submitting the form answers "Forbidden", because the Host header nginx sends does not match the address in the browser. Add `proxy_set_header Host $http_host;` as in `nginx.conf`.
- **SWAG-style nginx on a port other than 443 with `Host $host`.** `swag-style.conf` takes the Host header from `$host`, which drops the port. On a port other than 443 the sign-in form answers "Forbidden" for the same reason. Use `swag-style-custom-port.conf`, which differs by one line and keeps the port.
- **The proxy is not listed in `TRUSTED_PROXY_IPS`.** Signing in, saving Settings and signing out from a browser still work, because every address Triggarr writes into a page or a redirect is a path on the page's own origin. Two things stay degraded: the session cookie is not marked Secure, and everyone shares one sign-in limit, so ten failed attempts from anyone can lock everyone out for a few minutes. List your proxy anyway; that restores the Secure cookie and a separate limit for each person.
- **A sub-path where the proxy leaves the prefix in.** Without prefix removal, Triggarr sees `/triggarr/triggarr/...` and refuses pages such as `/health`. The three sub-path files remove it.

Opening `/login/` with a trailing slash leads to the public `/login` page in every tested setup.

## Tested versions

- nginx 1.31.10
- Traefik 3.8.0
- Caddy 2.11.9

## Refreshing the pinned proxy images

The images are pinned by digest in `tests/compat/proxies.py`, so a moved tag cannot change what the tests cover. Automated dependency updates do not watch that file, so refreshing the pins is a manual step. To move one proxy to a newer version:

1. Read the digest of the tag the pin came from (for example `nginx:1-alpine`, `traefik:v3` or `caddy:2-alpine`): `docker buildx imagetools inspect <tag>`.
2. Read the version that digest runs: `docker run --rm <image>@sha256:<digest> nginx -v` (for Traefik, `traefik version`; for Caddy, `caddy version`).
3. Put the digest in `ref` and the version in `version` in `tests/compat/proxies.py`, then update the version in the header of each example file for that proxy and in this guide and in the README. `tests/test_compat_docs_in_sync.py` fails if the documented versions and the pinned ones differ.

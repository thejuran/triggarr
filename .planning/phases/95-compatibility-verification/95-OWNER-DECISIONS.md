# Phase 95: Owner decisions

Date: 2026-12-02

## Proxy Host handling

HOST_REWRITE_DEFAULT: document-setting

With nginx's default Host handling the sign-in page loads but its form points at the upstream name, so a browser cannot sign in (`tests/compat/test_matrix_nginx.py::test_nginx_host_rewrite_browser_sign_in_default_behavior`); with the documented Host line in the shipped nginx file, sign-in, Settings save and sign-out all work (`tests/compat/test_matrix_nginx.py::test_nginx_trusted_browser_login_save_logout`). The first matrix run observed an unreachable form target rather than the 403 the plan expected; the plan's rule (default refused, documented Host line tested working) applies unchanged.

## Decisions

M_ESCALATIONS: none

No reproduced item is both minor and in need of a large change, so no item is of class `owner` and no `M_DECISION:` line is needed.

## M20 classification (owner product decision, 2026-12-06)

Plan 95-08 first recorded M20 (a browser cannot sign in behind an HTTPS proxy that is not listed in TRUSTED_PROXY_IPS) as a documented setting. Because that was a judgment about which setups are supported, it was put to the owner, who chose "Fix it": an HTTPS proxy that is not listed is a supported, degraded setup (one shared sign-in limit, session cookie not marked Secure, as the README describes), and browser sign-in must work in it. M20 therefore blocks sign-in in a supported setup and is classed `fix-here` (D-02, mandatory in this phase). The docs still tell operators to list their proxy, for the Secure cookie and per-user limits.

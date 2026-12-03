# Phase 95: Owner decisions

Date: 2026-12-02

## Proxy Host handling

HOST_REWRITE_DEFAULT: document-setting

With nginx's default Host handling the sign-in page loads but its form points at the upstream name, so a browser cannot sign in (`tests/compat/test_matrix_nginx.py::test_nginx_host_rewrite_browser_sign_in_default_behavior`); with the documented Host line in the shipped nginx file, sign-in, Settings save and sign-out all work (`tests/compat/test_matrix_nginx.py::test_nginx_trusted_browser_login_save_logout`). The first matrix run observed an unreachable form target rather than the 403 the plan expected; the plan's rule (default refused, documented Host line tested working) applies unchanged.

## Decisions

M_ESCALATIONS: none

No reproduced item is both minor and in need of a large change, so nothing is the owner's to decide here. The one reproduced item, M20 (a browser cannot sign in behind an HTTPS proxy that is not listed in TRUSTED_PROXY_IPS), is recorded as a documented setting: listing the proxy fixes it, the shipped example files and the README already tell the operator to do so, and the unlisted default is not unsafe (nothing is exposed).

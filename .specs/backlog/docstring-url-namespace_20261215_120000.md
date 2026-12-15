# Allowlist XML namespace URIs in the docstring URL checker (#58)

- [x] Confirm `http://www.w3.org/2001/XMLSchema` is still flagged (301) at tests/unit/test_reader.py:380 on origin/main
- [x] Add `www.w3.org` to `LIST_URL_ALLOWLIST` in `bin/test_urls_docstrings.sh` with a comment
- [x] Leave the namespace string untouched (byte-exact identifier)
- [x] Run the full test suite

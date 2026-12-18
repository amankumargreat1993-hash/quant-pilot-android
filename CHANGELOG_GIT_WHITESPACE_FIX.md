# Windows Git staged-whitespace fix

- Added `scripts/normalize_git_whitespace.py`, run by the installer before `git add`.
- It normalizes only modified and untracked UTF-8 text files; Markdown hard breaks are preserved as explicit `<br>` tags.
- It never reads or changes `.env`, private bridge/channel state, databases, logs, caches or binary models.
- Strict `git diff --cached --check` remains enabled after normalization.
- Added `.gitattributes` with `*.py text eol=lf` to avoid noisy LF/CRLF conversion warnings for Python files on Windows.

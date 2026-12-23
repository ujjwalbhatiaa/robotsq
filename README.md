# robotsq

A small, dependency-free Python CLI that parses a `robots.txt` file and
answers the question every crawler has to get right: *is this path allowed
for this user-agent, and which rule decided it?*

## What it does

- Parses user-agent **groups** (`Allow` / `Disallow` rules, `Crawl-delay`)
  and collects `Sitemap:` lines.
- Tests paths or full URLs against the rules using the standard matching
  semantics (RFC 9309):
  - the most specific matching user-agent group wins, otherwise `*`;
  - `*` in a pattern matches any sequence of characters;
  - a trailing `$` anchors the pattern to the end of the path;
  - the **longest** matching pattern decides, and Allow wins ties;
  - an empty `Disallow:` allows everything.
- Reports the deciding rule for every check, lists sitemaps, and can emit
  `--json` for scripting. Exit code is `1` if any checked path is
  disallowed, `0` otherwise, `2` on error — handy in CI.

## Requirements

Python 3.8+. No third-party packages.

## Usage

```bash
python3 robotsq.py robots.txt
python3 robotsq.py robots.txt --agent ExampleBot --check /private/secret
python3 robotsq.py robots.txt --check https://example.com/about --json
python3 robotsq.py robots.txt --sitemaps
cat robots.txt | python3 robotsq.py - --check /admin/
```

Example — given a `robots.txt` with `Disallow: /private/`,
`Allow: /private/public.html`, `Crawl-delay: 10`, and a `Sitemap:` line:

```
$ python3 robotsq.py robots.txt --check /private/secret \
      --check /private/public.html --check https://example.com/about
Groups: 1
  User-agent: *
    Disallow: /private/
    Allow: /private/public.html
    Crawl-delay: 10.0
Sitemaps:
  https://example.com/sitemap.xml
Checks for agent '*' (crawl-delay: 10.0):
  DISALLOWED /private/secret  (Disallow: /private/)
  ALLOWED    /private/public.html  (Allow: /private/public.html)
  ALLOWED    /about
```

## Tests

```bash
python3 -m unittest discover -s tests -v
```

## License

MIT — see [LICENSE](LICENSE).

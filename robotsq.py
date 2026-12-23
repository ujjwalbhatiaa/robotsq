#!/usr/bin/env python3
"""robotsq - parse a robots.txt file and test paths against its rules.

Dependency-free (Python 3.8+ standard library only).

Matching follows the de-facto robots.txt rules (RFC 9309):
  * Groups are selected by user-agent product token (case-insensitive);
    the most specific matching group wins, otherwise the ``*`` group.
  * ``*`` in a pattern matches any sequence of characters.
  * A trailing ``$`` anchors the pattern to the end of the path.
  * The longest matching pattern wins; on a tie, Allow beats Disallow.
  * An empty Disallow pattern matches nothing (everything is allowed).
"""

import argparse
import json
import re
import sys
from urllib.parse import urlsplit


class Group:
    """One user-agent group: agents, allow/disallow rules, crawl-delay."""

    def __init__(self):
        self.agents = []
        self.rules = []  # list of (is_allow: bool, pattern: str)
        self.crawl_delay = None

    def to_dict(self):
        return {
            "agents": list(self.agents),
            "rules": [
                {"type": "allow" if allow else "disallow", "pattern": pattern}
                for allow, pattern in self.rules
            ],
            "crawl_delay": self.crawl_delay,
        }


class RobotsFile:
    def __init__(self):
        self.groups = []
        self.sitemaps = []

    def to_dict(self):
        return {
            "groups": [g.to_dict() for g in self.groups],
            "sitemaps": list(self.sitemaps),
        }


def parse_robots(text):
    """Parse robots.txt content (str) into a RobotsFile."""
    robots = RobotsFile()
    current = None
    current_has_rules = False

    for raw_line in text.splitlines():
        # Strip comments and surrounding whitespace.
        line = raw_line.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        field, _, value = line.partition(":")
        field = field.strip().lower()
        value = value.strip()

        if field == "sitemap":
            if value:
                robots.sitemaps.append(value)
            continue

        if field == "user-agent":
            # A User-agent line after rules starts a new group; consecutive
            # User-agent lines belong to the same group.
            if current is None or current_has_rules:
                current = Group()
                robots.groups.append(current)
                current_has_rules = False
            if value:
                current.agents.append(value)
            continue

        if current is None:
            # Rules before any User-agent line have no group; ignore them.
            continue

        if field in ("allow", "disallow"):
            current.rules.append((field == "allow", value))
            current_has_rules = True
        elif field == "crawl-delay":
            try:
                current.crawl_delay = float(value)
            except ValueError:
                pass
            current_has_rules = True
        # Unknown extension fields are ignored.

    # Drop groups that never named an agent.
    robots.groups = [g for g in robots.groups if g.agents]
    return robots


def _pattern_regex(pattern):
    """Compile a robots.txt pattern to a regex anchored at the start."""
    anchored = pattern.endswith("$")
    if anchored:
        pattern = pattern[:-1]
    parts = [re.escape(chunk) for chunk in pattern.split("*")]
    regex = "^" + ".*".join(parts)
    if anchored:
        regex += "$"
    return re.compile(regex)


def pattern_matches(pattern, path):
    """Return True if a single Allow/Disallow pattern matches path."""
    if not pattern:
        return False
    return _pattern_regex(pattern).match(path) is not None


def select_groups(robots, agent):
    """Return the groups that apply to agent (most specific match wins)."""
    agent_lower = (agent or "").lower()
    best_len = -1
    best = []
    star = []
    for group in robots.groups:
        for name in group.agents:
            name_lower = name.lower()
            if name_lower == "*":
                if group not in star:
                    star.append(group)
            elif name_lower and name_lower in agent_lower:
                if len(name_lower) > best_len:
                    best_len = len(name_lower)
                    best = [group]
                elif len(name_lower) == best_len and group not in best:
                    best.append(group)
    return best if best else star


def normalize_path(path_or_url):
    """Accept a path or a full URL; return path (+query), always /-rooted."""
    value = (path_or_url or "").strip()
    if "://" in value:
        split = urlsplit(value)
        path = split.path or "/"
        if split.query:
            path += "?" + split.query
        return path
    if not value.startswith("/"):
        value = "/" + value
    return value


def matching_rule(robots, agent, path_or_url):
    """Return (is_allow, pattern) of the deciding rule, or None.

    Longest matching pattern wins; Allow wins ties.
    """
    path = normalize_path(path_or_url)
    best = None  # (length, is_allow, pattern)
    for group in select_groups(robots, agent):
        for is_allow, pattern in group.rules:
            if pattern_matches(pattern, path):
                candidate = (len(pattern), is_allow, pattern)
                if best is None or candidate[:2] > best[:2]:
                    best = candidate
    if best is None:
        return None
    return (best[1], best[2])


def is_allowed(robots, agent, path_or_url):
    """True unless the deciding rule is a Disallow."""
    rule = matching_rule(robots, agent, path_or_url)
    return rule is None or rule[0]


def crawl_delay(robots, agent):
    """Crawl-delay for agent from its selected groups, or None."""
    for group in select_groups(robots, agent):
        if group.crawl_delay is not None:
            return group.crawl_delay
    return None


def summarize(robots, agent, checks):
    results = []
    for target in checks:
        rule = matching_rule(robots, agent, target)
        results.append({
            "target": target,
            "path": normalize_path(target),
            "allowed": rule is None or rule[0],
            "rule": None if rule is None else {
                "type": "allow" if rule[0] else "disallow",
                "pattern": rule[1],
            },
        })
    summary = robots.to_dict()
    summary["agent"] = agent
    summary["crawl_delay"] = crawl_delay(robots, agent)
    summary["checks"] = results
    return summary


def print_summary(summary):
    print("Groups: %d" % len(summary["groups"]))
    for group in summary["groups"]:
        print("  User-agent: %s" % ", ".join(group["agents"]))
        for rule in group["rules"]:
            label = "Allow" if rule["type"] == "allow" else "Disallow"
            print("    %s: %s" % (label, rule["pattern"]))
        if group["crawl_delay"] is not None:
            print("    Crawl-delay: %s" % group["crawl_delay"])
    if summary["sitemaps"]:
        print("Sitemaps:")
        for sitemap in summary["sitemaps"]:
            print("  %s" % sitemap)
    if summary["checks"]:
        print("Checks for agent %r (crawl-delay: %s):"
              % (summary["agent"], summary["crawl_delay"]))
        for check in summary["checks"]:
            verdict = "ALLOWED" if check["allowed"] else "DISALLOWED"
            rule = check["rule"]
            suffix = "" if rule is None else "  (%s: %s)" % (
                rule["type"].capitalize(), rule["pattern"])
            print("  %-10s %s%s" % (verdict, check["path"], suffix))


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="robotsq",
        description="Parse robots.txt and test whether paths are allowed "
                    "for a user-agent.")
    parser.add_argument("file", help="robots.txt file, or - for stdin")
    parser.add_argument("--agent", default="*",
                        help="user-agent product token (default: *)")
    parser.add_argument("--check", action="append", default=[],
                        metavar="PATH_OR_URL",
                        help="path or URL to test; repeatable")
    parser.add_argument("--sitemaps", action="store_true",
                        help="print only the Sitemap URLs, one per line")
    parser.add_argument("--json", action="store_true",
                        help="emit JSON instead of text")
    args = parser.parse_args(argv)

    try:
        if args.file == "-":
            text = sys.stdin.read()
        else:
            with open(args.file, "r", encoding="utf-8", errors="replace") as fh:
                text = fh.read()
    except OSError as exc:
        print("robotsq: %s" % exc, file=sys.stderr)
        return 2

    robots = parse_robots(text)

    if args.sitemaps and not args.json:
        for sitemap in robots.sitemaps:
            print(sitemap)
        return 0

    summary = summarize(robots, args.agent, args.check)
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print_summary(summary)

    if any(not check["allowed"] for check in summary["checks"]):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

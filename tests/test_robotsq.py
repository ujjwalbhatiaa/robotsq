import json
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import robotsq

SAMPLE = """\
# Example robots.txt
User-agent: *
Disallow: /private/
Allow: /private/public.html
Disallow: /*.pdf$
Crawl-delay: 10

User-agent: ExampleBot
User-agent: OtherBot
Disallow: /tmp/
Allow: /

User-agent: *
Disallow: /admin/

Sitemap: https://example.com/sitemap.xml
Sitemap: https://example.com/news-sitemap.xml
"""


class ParseTests(unittest.TestCase):
    def setUp(self):
        self.robots = robotsq.parse_robots(SAMPLE)

    def test_group_count(self):
        self.assertEqual(len(self.robots.groups), 3)

    def test_multi_agent_group(self):
        self.assertEqual(self.robots.groups[1].agents,
                         ["ExampleBot", "OtherBot"])

    def test_sitemaps_collected(self):
        self.assertEqual(self.robots.sitemaps, [
            "https://example.com/sitemap.xml",
            "https://example.com/news-sitemap.xml",
        ])

    def test_crawl_delay_parsed(self):
        self.assertEqual(self.robots.groups[0].crawl_delay, 10.0)

    def test_comments_and_blank_lines_ignored(self):
        robots = robotsq.parse_robots("# hi\n\nUser-agent: * # inline\n"
                                      "Disallow: /x/ # note\n")
        self.assertTrue(robotsq.is_allowed(robots, "*", "/y/"))
        self.assertFalse(robotsq.is_allowed(robots, "*", "/x/y"))

    def test_case_insensitive_fields(self):
        robots = robotsq.parse_robots("USER-AGENT: *\nDISALLOW: /x/\n")
        self.assertFalse(robotsq.is_allowed(robots, "*", "/x/1"))

    def test_rules_before_agent_ignored(self):
        robots = robotsq.parse_robots("Disallow: /x/\nUser-agent: *\n"
                                      "Disallow: /y/\n")
        self.assertTrue(robotsq.is_allowed(robots, "*", "/x/1"))
        self.assertFalse(robotsq.is_allowed(robots, "*", "/y/1"))


class MatchingTests(unittest.TestCase):
    def setUp(self):
        self.robots = robotsq.parse_robots(SAMPLE)

    def test_simple_disallow(self):
        self.assertFalse(robotsq.is_allowed(self.robots, "*", "/private/a"))

    def test_longest_match_allow_wins(self):
        self.assertTrue(robotsq.is_allowed(
            self.robots, "*", "/private/public.html"))

    def test_wildcard_and_dollar_anchor(self):
        self.assertFalse(robotsq.is_allowed(self.robots, "*", "/docs/a.pdf"))
        self.assertTrue(robotsq.is_allowed(
            self.robots, "*", "/docs/a.pdf?download=1"))

    def test_star_groups_merged(self):
        # /admin/ comes from the second * group.
        self.assertFalse(robotsq.is_allowed(self.robots, "*", "/admin/panel"))

    def test_specific_agent_group_replaces_star(self):
        # ExampleBot has its own group, so * rules do not apply to it.
        self.assertTrue(robotsq.is_allowed(
            self.robots, "ExampleBot", "/private/a"))
        self.assertFalse(robotsq.is_allowed(
            self.robots, "ExampleBot", "/tmp/x"))

    def test_agent_match_case_insensitive_substring(self):
        self.assertFalse(robotsq.is_allowed(
            self.robots, "Mozilla/5.0 (compatible; examplebot/1.0)",
            "/tmp/x"))

    def test_unknown_agent_falls_back_to_star(self):
        self.assertFalse(robotsq.is_allowed(
            self.robots, "SomeNewBot", "/private/a"))

    def test_empty_disallow_allows_everything(self):
        robots = robotsq.parse_robots("User-agent: *\nDisallow:\n")
        self.assertTrue(robotsq.is_allowed(robots, "*", "/anything"))

    def test_allow_wins_tie(self):
        robots = robotsq.parse_robots(
            "User-agent: *\nDisallow: /page\nAllow: /page\n")
        self.assertTrue(robotsq.is_allowed(robots, "*", "/page"))

    def test_full_url_input(self):
        self.assertFalse(robotsq.is_allowed(
            self.robots, "*", "https://example.com/private/a?x=1"))

    def test_path_without_leading_slash(self):
        self.assertEqual(robotsq.normalize_path("private/a"), "/private/a")

    def test_crawl_delay_lookup(self):
        self.assertEqual(robotsq.crawl_delay(self.robots, "*"), 10.0)
        self.assertIsNone(robotsq.crawl_delay(self.robots, "ExampleBot"))

    def test_matching_rule_reported(self):
        rule = robotsq.matching_rule(self.robots, "*", "/private/a")
        self.assertEqual(rule, (False, "/private/"))
        self.assertIsNone(robotsq.matching_rule(self.robots, "*", "/open"))


class CliTests(unittest.TestCase):
    def run_cli(self, *args):
        script = os.path.join(os.path.dirname(__file__), "..", "robotsq.py")
        return subprocess.run([sys.executable, script] + list(args),
                              capture_output=True, text=True)

    def test_cli_json_and_exit_code(self):
        with tempfile.NamedTemporaryFile(
                "w", suffix=".txt", delete=False) as fh:
            fh.write(SAMPLE)
            path = fh.name
        try:
            proc = self.run_cli(path, "--check", "/private/a",
                                "--check", "/open", "--json")
            self.assertEqual(proc.returncode, 1)  # one disallowed
            data = json.loads(proc.stdout)
            self.assertEqual([c["allowed"] for c in data["checks"]],
                             [False, True])
            self.assertEqual(len(data["sitemaps"]), 2)

            proc = self.run_cli(path, "--sitemaps")
            self.assertEqual(proc.returncode, 0)
            self.assertIn("https://example.com/sitemap.xml", proc.stdout)
        finally:
            os.unlink(path)


if __name__ == "__main__":
    unittest.main()

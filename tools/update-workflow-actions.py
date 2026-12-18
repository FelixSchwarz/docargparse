#!/usr/bin/env python3
#
# SPDX-License-Identifier: MIT
# AI generated script so there is no copyright on this script. In case your
# jurisdiction is different, use MIT.
#
# /// script
# requires-python = ">= 3.9"
# dependencies = []
# ///
"""
Pin GitHub Actions to full commit SHAs and update them to the latest release.

Without FILE all workflows in ".github/workflows/" are processed. An action is only updated within
its current major version unless "--allow-major-upgrades" is used. Local and docker actions are
ignored.
"""

import argparse
import datetime
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from collections.abc import Iterable
from pathlib import Path
from typing import Any, Optional


API_ROOT = "https://api.github.com"
WORKFLOW_DIR = Path(".github/workflows")
MAX_TAG_PAGES = 5
MAX_RELEASE_PAGES = 5

# "- uses: owner/repo[/subdir]@ref" with an optional trailing "# version" comment
USES_RE = re.compile(
    r"""^(?P<prefix>\s*-?\s*uses:\s*['\"]?)
         (?P<action>[\w.-]+/[\w.-]+(?:/[\w./-]+)?)
         @(?P<ref>[^\s'\"\#]+)
         (?P<suffix>['\"]?[^\S\n]*(?:\#.*)?)$""",
    re.VERBOSE,
)
SEMVER_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")
MAJOR_RE = re.compile(r"^v?(\d+)\b")
SHA_RE = re.compile(r"^[0-9a-f]{40}$")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    parser.add_argument(
        "--check", action="store_true", help="only report outdated pins, exit 1 if any were found"
    )
    parser.add_argument(
        "--allow-major-upgrades", action="store_true", help="also update across major versions"
    )
    parser.add_argument(
        "--cooldown-days",
        type=int,
        default=7,
        metavar="DAYS",
        help="ignore releases younger than DAYS days (default: 7, 0 disables)",
    )
    parser.add_argument(
        "--exclude",
        action="append",
        default=[],
        metavar="ACTION",
        help="leave ACTION unchanged (may be repeated)",
    )
    parser.add_argument("files", nargs="*", type=Path, metavar="FILE")
    args = parser.parse_args()

    paths = args.files
    if not paths:
        paths = sorted(WORKFLOW_DIR.glob("*.yml")) + sorted(WORKFLOW_DIR.glob("*.yaml"))
    if not paths:
        sys.exit(f'error: no workflow files found in "{WORKFLOW_DIR}"')

    updater = Updater(usable_token(), args.allow_major_upgrades, args.cooldown_days, args.exclude)
    outdated = []
    for path in paths:
        print(f"{path}")
        if updater.process_file(path, args.check):
            outdated.append(path)

    if updater.errors:
        print(f"\n{len(updater.errors)} action(s) could not be checked:")
        for error in updater.errors:
            print(f"  {error}")
        sys.exit(1)
    if not outdated:
        print("\nall actions are up to date")
    elif args.check:
        print(
            f"\n{len(outdated)} file(s) contain outdated action pins, "
            'run "just update-workflow-actions"'
        )
        sys.exit(1)
    else:
        print(f"\nupdated {len(outdated)} file(s)")


class Updater:
    def __init__(
        self,
        token: Optional[str],
        allow_major: bool,
        cooldown_days: int,
        excluded_actions: Iterable[str],
    ) -> None:
        self.token = token
        self.allow_major = allow_major
        self.cooldown_days = cooldown_days
        self.excluded_actions = set(excluded_actions)
        self.tag_cache: dict[str, dict[str, str]] = {}
        self.release_cache: dict[str, dict[str, datetime.datetime]] = {}
        self.commit_date_cache: dict[str, Optional[datetime.datetime]] = {}
        self.errors: list[str] = []

    def fetch_json(self, url: str) -> tuple[Any, str]:
        request = urllib.request.Request(url)
        request.add_header("Accept", "application/vnd.github+json")
        request.add_header("X-GitHub-Api-Version", "2022-11-28")
        if self.token:
            request.add_header("Authorization", "Bearer " + self.token)
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response), response.headers.get("Link", "")

    def fetch_tags(self, repo: str) -> dict[str, str]:
        if repo in self.tag_cache:
            return self.tag_cache[repo]
        tags: dict[str, str] = {}
        url: Optional[str] = f"{API_ROOT}/repos/{repo}/tags?per_page=100"
        try:
            for _ in range(MAX_TAG_PAGES):
                if not url:
                    break
                payload, link_header = self.fetch_json(url)
                for tag in payload:
                    tags[tag["name"]] = tag["commit"]["sha"]
                url = next_page_url(link_header)
        except urllib.error.HTTPError as e:
            hint = " (rate limit exceeded?)" if (e.code == 403) else ""
            self.errors.append(f"{repo}: GitHub API error {e.code} {e.reason}{hint}")
            tags = {}
        except (urllib.error.URLError, OSError) as e:
            self.errors.append(f"{repo}: could not reach the GitHub API ({e})")
            tags = {}
        self.tag_cache[repo] = tags
        return tags

    def fetch_release_dates(self, repo: str) -> dict[str, datetime.datetime]:
        if repo in self.release_cache:
            return self.release_cache[repo]
        dates: dict[str, datetime.datetime] = {}
        url: Optional[str] = f"{API_ROOT}/repos/{repo}/releases?per_page=100"
        try:
            for _ in range(MAX_RELEASE_PAGES):
                if not url:
                    break
                payload, link_header = self.fetch_json(url)
                for release in payload:
                    published = parse_timestamp(release.get("published_at"))
                    if release.get("draft") or (published is None):
                        continue
                    dates[release["tag_name"]] = published
                url = next_page_url(link_header)
        except urllib.error.HTTPError as e:
            # 404 just means the repository publishes tags but no releases
            if e.code != 404:
                self.errors.append(
                    f"{repo}: could not read releases ({e.code} {e.reason}), the cooldown "
                    "may not be applied"
                )
            dates = {}
        except (urllib.error.URLError, OSError) as e:
            self.errors.append(
                f"{repo}: could not read releases ({e}), the cooldown may not be applied"
            )
            dates = {}
        self.release_cache[repo] = dates
        return dates

    def fetch_commit_date(self, repo: str, sha: str) -> Optional[datetime.datetime]:
        if sha in self.commit_date_cache:
            return self.commit_date_cache[sha]
        try:
            payload, _ = self.fetch_json(f"{API_ROOT}/repos/{repo}/commits/{sha}")
            date = parse_timestamp(payload["commit"]["committer"]["date"])
        except (urllib.error.HTTPError, urllib.error.URLError, OSError) as e:
            self.errors.append(
                f"{repo}: could not read the date of commit {sha[:10]} ({e}), the "
                "cooldown may not be applied"
            )
            date = None
        except (KeyError, TypeError):
            date = None
        self.commit_date_cache[sha] = date
        return date

    def age_in_days(self, repo: str, tag: str, sha: str) -> Optional[int]:
        published = self.fetch_release_dates(repo).get(tag)
        if published is None:
            published = self.fetch_commit_date(repo, sha)
        if published is None:
            return None
        return (utc_now() - published).days

    def latest_tag(
        self, repo: str, tags: dict[str, str], major: Optional[int]
    ) -> tuple[Optional[str], Optional[str], list[str]]:
        candidates: list[tuple[tuple[int, ...], str, str]] = []
        for name, sha in tags.items():
            match = SEMVER_RE.match(name)
            if not match:
                # skips floating tags ("v7") and pre-releases ("v8.0.0-rc1")
                continue
            version = tuple(int(part) for part in match.groups())
            if (major is not None) and (version[0] != major):
                continue
            candidates.append((version, name, sha))
        candidates.sort(reverse=True)

        skipped: list[str] = []
        for _, name, sha in candidates:
            if self.cooldown_days <= 0:
                return (name, sha, skipped)
            age = self.age_in_days(repo, name, sha)
            if (age is None) or (age >= self.cooldown_days):
                # an unknown age must not block the update forever
                return (name, sha, skipped)
            skipped.append(name)
        return (None, None, skipped)

    def process_line(self, line: str) -> tuple[Optional[str], Optional[str]]:
        match = USES_RE.match(line)
        if not match:
            return (None, None)
        action = match.group("action")
        if action in self.excluded_actions:
            return (None, None)
        ref = match.group("ref")
        repo = "/".join(action.split("/")[:2])
        tags = self.fetch_tags(repo)
        if not tags:
            return (None, f"{action}: lookup failed, left unchanged")
        major = None
        if not self.allow_major:
            major = current_major(ref, comment_version(match.group("suffix")), tags)
            if major is None:
                return (None, f"{action}: unknown major version, left unchanged")
        tag, sha, skipped = self.latest_tag(repo, tags, major)
        cooled = ""
        if skipped:
            cooled = f" ({', '.join(skipped)}: less than {self.cooldown_days} days old)"
        if tag is None or sha is None:
            return (None, f"{action}: no usable release tag found{cooled}")
        new_line = rewrite(match, action, sha, tag)
        if new_line == line:
            return (None, f"{action}: {tag} (up to date){cooled}")
        old = ref[:10] if SHA_RE.match(ref) else ref
        return (new_line, f"{action}: {old} -> {tag}{cooled}")

    def process_file(self, path: Path, check_only: bool) -> bool:
        lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
        changed = False
        for i, line in enumerate(lines):
            stripped = line.rstrip("\n")
            new_line, message = self.process_line(stripped)
            if message:
                print(f"  {message}")
            if new_line is None:
                continue
            changed = True
            lines[i] = new_line + line[len(stripped) :]
        if changed and not check_only:
            path.write_text("".join(lines), encoding="utf-8")
        return changed


def next_page_url(link_header: str) -> Optional[str]:
    for link in link_header.split(","):
        if 'rel="next"' not in link:
            continue
        match = re.search(r"<([^>]+)>", link)
        if match:
            return match.group(1)
    return None


def current_major(ref: str, version_comment: Optional[str], tags: dict[str, str]) -> Optional[int]:
    for candidate in (version_comment, ref):
        if not candidate:
            continue
        match = MAJOR_RE.match(candidate)
        if match:
            return int(match.group(1))
    if SHA_RE.match(ref):
        majors = [SEMVER_RE.match(name) for name, sha in tags.items() if sha == ref]
        known = [int(m.group(1)) for m in majors if m]
        if known:
            return max(known)
    return None


def utc_now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def parse_timestamp(value: Optional[str]) -> Optional[datetime.datetime]:
    if value is None:
        return None
    try:
        stamp = datetime.datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return None
    return stamp.replace(tzinfo=datetime.timezone.utc)


def comment_version(suffix: str) -> Optional[str]:
    _, _, comment = suffix.partition("#")
    tokens = comment.split()
    return tokens[0] if tokens else None


def rewrite(match: re.Match[str], action: str, sha: str, tag: str) -> str:
    prefix = match.group("prefix")
    suffix = match.group("suffix")
    quote = prefix[-1] if prefix.endswith(("'", '"')) else ""
    spacing = " "
    if "#" in suffix:
        spacing = suffix.partition("#")[0].lstrip("'\"") or " "
    return f"{prefix}{action}@{sha}{quote}{spacing}# {tag}"


def github_token() -> Optional[str]:
    for env_name in ("GITHUB_TOKEN", "GH_TOKEN"):
        token = os.environ.get(env_name)
        if token:
            return token
    try:
        gh = subprocess.run(
            ["gh", "auth", "token"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return gh.stdout.decode("utf-8").strip() if (gh.returncode == 0) else None


def usable_token() -> Optional[str]:
    token = github_token()
    if not token:
        print("note: no GitHub token found, API requests are rate limited to 60/h")
        return None
    request = urllib.request.Request(API_ROOT + "/rate_limit")
    request.add_header("Authorization", "Bearer " + token)
    try:
        urllib.request.urlopen(request, timeout=30).close()
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            print(
                f"note: GitHub rejected the token ({e.code}), continuing unauthenticated.\n"
                '      Run "gh auth refresh -h github.com" or set $GITHUB_TOKEN.'
            )
            return None
        raise
    except (urllib.error.URLError, OSError):
        return token
    return token


if __name__ == "__main__":
    main()

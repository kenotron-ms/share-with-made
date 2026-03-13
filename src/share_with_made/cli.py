"""CLI entry point for share-with-made."""

import argparse
import base64
import json
import subprocess
import sys


TEAM_JSON_REPO = "microsoft-amplifier/amplifier-shared"
TEAM_JSON_PATH = "made-team.json"


def run_gh(*args: str) -> str:
    """Run a gh CLI command and return stdout. Exits on failure."""
    result = subprocess.run(
        ["gh", *args],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        print(
            f"Error running gh {' '.join(args)}:\n{result.stderr.strip()}",
            file=sys.stderr,
        )
        sys.exit(1)
    return result.stdout.strip()


def fetch_team_json() -> dict:
    """Fetch made-team.json from the amplifier-shared repo via gh API."""
    raw = run_gh(
        "api",
        f"/repos/{TEAM_JSON_REPO}/contents/{TEAM_JSON_PATH}",
        "--jq",
        ".content",
    )
    # GitHub API returns base64 with embedded newlines
    content = base64.b64decode(raw.replace("\n", "")).decode("utf-8").strip()
    # Use raw_decode to tolerate any trailing junk after the root object
    obj, _ = json.JSONDecoder().raw_decode(content)
    return obj


def extract_handles(obj: object) -> set[str]:
    """Recursively extract all gh_handle values from the team JSON tree."""
    handles: set[str] = set()

    def _walk(node: object) -> None:
        if isinstance(node, dict):
            if "gh_handle" in node and isinstance(node["gh_handle"], str):
                handles.add(node["gh_handle"])
            for v in node.values():
                _walk(v)
        elif isinstance(node, list):
            for item in node:
                _walk(item)

    _walk(obj)
    return handles


def get_origin_repo() -> str:
    """Return 'owner/repo' from the git origin remote of the CWD."""
    result = subprocess.run(
        ["git", "remote", "get-url", "origin"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        print(
            "Error: Not in a git repo or no 'origin' remote found.\n"
            "Run this tool from inside the repo you want to share.",
            file=sys.stderr,
        )
        sys.exit(1)

    url = result.stdout.strip()

    # SSH:   git@github.com:owner/repo.git
    # HTTPS: https://github.com/owner/repo.git
    if url.startswith("git@"):
        path = url.split(":", 1)[1]
    else:
        from urllib.parse import urlparse

        path = urlparse(url).path.lstrip("/")

    return path.removesuffix(".git")


def get_current_gh_user() -> str:
    """Return the login of the currently authenticated gh user."""
    return run_gh("api", "/user", "--jq", ".login")


def add_collaborator(repo: str, username: str, permission: str, dry_run: bool) -> bool:
    """Add *username* as a collaborator on *repo*. Returns True on success."""
    if dry_run:
        print(f"  [dry-run] {username}")
        return True

    result = subprocess.run(
        [
            "gh",
            "api",
            "--method",
            "PUT",
            f"/repos/{repo}/collaborators/{username}",
            "--field",
            f"permission={permission}",
            "--silent",
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        print(f"  FAILED  {username}: {result.stderr.strip()}", file=sys.stderr)
        return False

    print(f"  added   {username}")
    return True


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="share-with-made",
        description=(
            "Add every member of the MADE team as a collaborator on the GitHub repo "
            "whose origin remote is set in the current working directory."
        ),
    )
    parser.add_argument(
        "--permission",
        default="push",
        choices=["pull", "triage", "push", "maintain", "admin"],
        help="Collaborator permission level (default: push)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print what would happen without making any API calls",
    )
    args = parser.parse_args()

    # Resolve target repo from CWD's git origin
    repo = get_origin_repo()
    print(f"Target repo : {repo}")

    # Who's running the tool — skip adding yourself
    current_user = get_current_gh_user()
    print(f"Logged in as: {current_user}")

    # Fetch and parse the team list
    print(f"\nFetching team list from {TEAM_JSON_REPO}/{TEAM_JSON_PATH} ...")
    team_data = fetch_team_json()
    handles = extract_handles(team_data)
    handles.discard(current_user)

    sorted_handles = sorted(handles, key=str.lower)
    print(f"Found {len(sorted_handles)} team member(s) to add:\n")

    label = (
        "[dry-run] would add"
        if args.dry_run
        else f"Adding with '{args.permission}' permission"
    )
    print(f"{label}:")

    success = 0
    failed = 0
    for handle in sorted_handles:
        ok = add_collaborator(repo, handle, args.permission, args.dry_run)
        if ok:
            success += 1
        else:
            failed += 1

    print(f"\nDone — {success} succeeded, {failed} failed.")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Post eval results to a GitHub PR using GitHub App authentication.

Runs OUTSIDE OpenShell — the App private key must never enter the sandbox.

Required environment variables:
  GITHUB_APP_ID      — GitHub App ID
  GITHUB_PR_NUMBER   — PR number to comment on
  GITHUB_REPO        — Repository in owner/name format
  GITHUB_SHA         — Commit SHA (used in comment marker)

The PEM key is read from the GitLab Secure File at .secure_files/red-hat-ai-first.private-key.pem
(relative to CI_PROJECT_DIR).
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import jwt
import requests

from strat_creator_eval.anonymize import anonymize, build_case_map, render_case_map

RESULTS_FILE = "workspace/eval-results/summary.md"
VERDICT_FILE = "workspace/eval-results/verdict.json"
DATASET_DIR = "workspace/eval/dataset/cases"
CASE_MAP_FILE = "workspace/eval-results/case-map.md"
COMMENT_MARKER = "<!-- strat-creator-eval"
API_BASE = "https://api.github.com"


def _verdict_section() -> str:
    """Threshold verdict the runner persisted independently of the summary.

    The verdict normally travels inside summary.md; when the summary step dies
    the fallback comment would otherwise say nothing about thresholds and a
    FAIL would vanish from the PR. Best-effort: a missing or corrupt file just
    means no section.
    """
    path = Path(VERDICT_FILE)
    if not path.exists():
        return ""
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return ""
    if not isinstance(data, dict) or not data.get("verdict"):
        return ""
    lines = [f"\n\n**Thresholds: {data['verdict']}**"]
    details = data.get("details")
    if isinstance(details, list):
        lines.extend(f"- {d}" for d in details)
    return "\n".join(lines)


def fallback_comment() -> str:
    """Comment body for when the eval produced no summary.

    The eval job posts even when it fails, so this has to distinguish "ran but
    wrote no summary" from "died before it could" — the second is the common
    case and saying "completed" there is actively misleading.

    Deliberately links nothing: the job log lives on an internal GitLab that
    most readers of a public GitHub PR cannot open, so a URL here is a dead
    end that also advertises internal infrastructure.
    """
    exit_code = os.environ.get("EVAL_EXIT_CODE", "").strip()
    if exit_code and exit_code != "0":
        reason = f"The eval failed (exit {exit_code}) without producing a summary."
    else:
        reason = "The eval completed but produced no summary."

    return (
        f"## strat-creator Eval Results\n\n"
        f":warning: {reason} A maintainer will need to check the CI job log."
        f"{_verdict_section()}"
    )


def create_jwt(app_id: str, pem_path: str) -> str:
    """Create a JWT for GitHub App authentication (10-min expiry)."""
    pem = Path(pem_path).read_text()
    now = int(time.time())
    payload = {
        "iat": now - 60,
        "exp": now + 600,
        "iss": app_id,
    }
    return jwt.encode(payload, pem, algorithm="RS256")


def get_installation_token(token: str, repo: str) -> str:
    """Get an installation access token scoped to the target repo."""
    resp = requests.get(
        f"{API_BASE}/repos/{repo}/installation",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
        },
        timeout=15,
    )
    if resp.status_code == 404:
        raise RuntimeError(f"App is not installed on '{repo}'")
    resp.raise_for_status()
    installation_id = resp.json()["id"]

    resp = requests.post(
        f"{API_BASE}/app/installations/{installation_id}/access_tokens",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
        },
        json={"repositories": [repo.split("/")[1]]},
        timeout=15,
    )
    resp.raise_for_status()
    installation_token: str = resp.json()["token"]
    return installation_token


def delete_previous_comments(token: str, repo: str, pr_number: str) -> None:
    """Delete previous eval comments identified by the HTML marker."""
    headers = {
        "Authorization": f"token {token}",
        "Accept": "application/vnd.github+json",
    }
    page = 1
    while True:
        resp = requests.get(
            f"{API_BASE}/repos/{repo}/issues/{pr_number}/comments",
            headers=headers,
            params={"per_page": 100, "page": page},
            timeout=15,
        )
        resp.raise_for_status()
        comments = resp.json()
        if not comments:
            break
        for comment in comments:
            if comment.get("body", "").startswith(COMMENT_MARKER):
                print(f"Deleting previous eval comment {comment['id']}...")
                requests.delete(
                    f"{API_BASE}/repos/{repo}/issues/comments/{comment['id']}",
                    headers=headers,
                    timeout=15,
                )
        page += 1


def post_comment(token: str, repo: str, pr_number: str, body: str) -> None:
    """Post a comment on the PR."""
    resp = requests.post(
        f"{API_BASE}/repos/{repo}/issues/{pr_number}/comments",
        headers={
            "Authorization": f"token {token}",
            "Accept": "application/vnd.github+json",
        },
        json={"body": body},
        timeout=15,
    )
    resp.raise_for_status()


def main() -> int:
    pr_number = os.environ.get("GITHUB_PR_NUMBER", "")
    if not pr_number:
        print("GITHUB_PR_NUMBER is not set — skipping GitHub comment (not a PR run).")
        return 0

    repo = os.environ.get("GITHUB_REPO", "")
    if not repo:
        print("GITHUB_REPO is not set — skipping GitHub comment.")
        return 0

    app_id = os.environ.get("GITHUB_APP_ID", "")
    if not app_id:
        print("ERROR: GITHUB_APP_ID is not set.", file=sys.stderr)
        return 1

    project_dir = os.environ.get("CI_PROJECT_DIR", ".")
    pem_path = os.path.join(project_dir, ".secure_files", "red-hat-ai-first.private-key.pem")
    if not Path(pem_path).exists():
        print(f"ERROR: PEM not found at {pem_path}", file=sys.stderr)
        print(
            "Upload red-hat-ai-first.private-key.pem as a Secure File in GitLab CI/CD settings.",
            file=sys.stderr,
        )
        return 1

    if Path(RESULTS_FILE).exists():
        print(f"Reading eval results from {RESULTS_FILE}...")
        comment_body = Path(RESULTS_FILE).read_text()
    else:
        print(f"WARNING: {RESULTS_FILE} not found. Posting fallback comment.")
        comment_body = fallback_comment()

    # Pseudonymize before the body goes anywhere near a public repo. This is an
    # enforcement step, not a formatting one: the summary is written inside the
    # sandbox by a model running PR-controlled skills, so the prompt's
    # confidentiality rules cannot be the last word on what gets published.
    case_map = build_case_map(DATASET_DIR)
    if not case_map:
        # Every identifier then falls through to the catch-all and is redacted.
        # Worse output, but never a leak — and the reason is in the log.
        print(f"WARNING: no cases found under {DATASET_DIR} — identifiers will be redacted.")
    else:
        Path(CASE_MAP_FILE).parent.mkdir(parents=True, exist_ok=True)
        Path(CASE_MAP_FILE).write_text(render_case_map(case_map))
        print(f"Wrote pseudonym mapping for {len(case_map) // 2} cases to {CASE_MAP_FILE}.")

    comment_body, unmapped = anonymize(comment_body, case_map)
    if unmapped:
        print(
            f"WARNING: redacted {unmapped} case identifier(s) absent from the dataset. "
            "The summary named cases that were not built for this run.",
            file=sys.stderr,
        )

    sha = os.environ.get("GITHUB_SHA", "unknown")
    full_body = f"{COMMENT_MARKER} sha:{sha} -->\n{comment_body}"

    print("Authenticating as GitHub App...")
    app_jwt = create_jwt(app_id, pem_path)
    try:
        token = get_installation_token(app_jwt, repo)
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(f"Posting eval results to {repo} PR #{pr_number}...")
    delete_previous_comments(token, repo, pr_number)
    post_comment(token, repo, pr_number, full_body)
    print(f"Posted eval results to PR #{pr_number}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

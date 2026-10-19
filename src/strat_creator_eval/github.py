#!/usr/bin/env python3
"""Post eval results to a GitHub PR using GitHub App authentication.

Runs OUTSIDE OpenShell — the App private key must never enter the sandbox.

Required environment variables:
  GITHUB_APP_ID      — GitHub App ID
  GITHUB_PR_NUMBER   — PR number to comment on
  GITHUB_REPO        — Repository in owner/name format
  GITHUB_SHA         — Commit SHA (used in comment marker)

The PEM key is read from eval-pr-importer.private-key.pem in the directory
download-secure-files wrote to — SECURE_FILES_DOWNLOAD_PATH, which CI points
outside CI_PROJECT_DIR on purpose; see secure_files_dir().

Run with ``--check`` to verify the App credentials and installation without
posting anything; see preflight().
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import jwt
import requests

from strat_creator_eval.anonymize import anonymize, build_case_map, render_case_map

# The Secure File holding the GitHub App private key. Named for the App, which
# is owned by the fullsend-ai org alongside the repos it comments on. The
# previous key belonged to opendatahub-io's red-hat-ai-first App and stopped
# resolving when strat-creator and rfe-creator were transferred out of that org:
# an App installation covers repos within one account and does not follow a
# repository transfer, so /repos/{repo}/installation began returning 404.
PEM_FILENAME = "eval-pr-importer.private-key.pem"
RESULTS_FILE = "workspace/eval-results/summary.md"
VERDICT_FILE = "workspace/eval-results/verdict.json"
DATASET_DIR = "workspace/eval/dataset/cases"
CASE_MAP_FILE = "workspace/eval-results/case-map.md"
# Unchanged on purpose, despite the App rename: the marker identifies the
# *pipeline* that posted a comment, not the identity it posted as, and
# delete_previous_comments() matches on it, so comments left by the old App
# are still replaced rather than orphaned.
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


def request_installation_token(app_jwt: str, repo: str) -> tuple[str, dict[str, str]]:
    """Mint an installation token for ``repo``, with the permissions it carries.

    Returns the token and GitHub's own report of what the installation actually
    grants. The preflight asserts on that map: being *installed* and being
    *permitted* are different failures, and a freshly created App whose
    permission checkboxes were never ticked passes an installation check and
    then 403s at the post — after the eval has already been paid for.
    """
    resp = requests.get(
        f"{API_BASE}/repos/{repo}/installation",
        headers={
            "Authorization": f"Bearer {app_jwt}",
            "Accept": "application/vnd.github+json",
        },
        timeout=15,
    )
    if resp.status_code == 404:
        raise RuntimeError(f"App is not installed on '{repo}'")
    if resp.status_code == 401:
        # The signature did not verify against the App named in the JWT. Almost
        # always GITHUB_APP_ID and the PEM belonging to two different Apps —
        # the characteristic fault of a half-finished App migration, and
        # otherwise reported as a bare traceback.
        raise RuntimeError(
            "the App's JWT was rejected (401) — GITHUB_APP_ID and the Secure File "
            "PEM look like they belong to different Apps"
        )
    resp.raise_for_status()
    installation_id = resp.json()["id"]

    resp = requests.post(
        f"{API_BASE}/app/installations/{installation_id}/access_tokens",
        headers={
            "Authorization": f"Bearer {app_jwt}",
            "Accept": "application/vnd.github+json",
        },
        json={"repositories": [repo.split("/")[1]]},
        timeout=15,
    )
    resp.raise_for_status()
    body = resp.json()
    return body["token"], body.get("permissions") or {}


def revoke_installation_token(token: str) -> None:
    """Best-effort revocation of a token the preflight minted but never used.

    The token would expire by itself within the hour; revoking keeps the
    preflight from leaving a usable write credential behind for that window.
    Failure to revoke is not worth failing a job over.
    """
    try:
        requests.delete(
            f"{API_BASE}/installation/token",
            headers={
                "Authorization": f"token {token}",
                "Accept": "application/vnd.github+json",
            },
            timeout=15,
        )
    except requests.RequestException:
        pass


def get_installation_token(token: str, repo: str) -> str:
    """Installation access token scoped to ``repo`` (the posting path's entry point)."""
    return request_installation_token(token, repo)[0]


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


def skip_reason() -> str | None:
    """Why this run will not post, or None if it will.

    main() and preflight() share it so the preflight can never fail a run whose
    posting step would have skipped anyway.
    """
    if not os.environ.get("GITHUB_PR_NUMBER", ""):
        return "GITHUB_PR_NUMBER is not set (not a PR run)"
    if not os.environ.get("GITHUB_REPO", ""):
        return "GITHUB_REPO is not set"
    return None


def secure_files_dir() -> str:
    """Directory download-secure-files put the Secure Files in.

    SECURE_FILES_DOWNLOAD_PATH is that tool's own variable (it defaults to
    ``.secure_files`` relative to the working directory). CI sets it to a 0700
    directory OUTSIDE CI_PROJECT_DIR, and that placement is load-bearing rather
    than tidiness: output trees written by the in-sandbox agent are merged
    host-side with shutil.copytree, whose default symlinks=False *dereferences*
    a symlink instead of copying it. A link planted in a case directory and
    aimed at the key would therefore be materialised into the merged run — which
    is published as a job artifact and uploaded back into a sandbox. Keeping the
    key off any subtree that merge walks removes the whole class.

    The CI_PROJECT_DIR fallback preserves the historical location for anyone
    running this outside the pipeline.
    """
    configured = os.environ.get("SECURE_FILES_DOWNLOAD_PATH", "").strip()
    if configured:
        return configured
    return os.path.join(os.environ.get("CI_PROJECT_DIR", "."), ".secure_files")


def resolve_credentials() -> tuple[str, str]:
    """Return (app_id, pem_path), or raise RuntimeError naming what is missing.

    GITHUB_APP_ID is a *protected* CI/CD variable and main is the only protected
    branch, so it is absent on every other ref. A run started from the "Run
    pipeline" form on a branch therefore fails here rather than at GitHub — the
    message says so, because the symptom is otherwise indistinguishable from the
    App being uninstalled.
    """
    app_id = os.environ.get("GITHUB_APP_ID", "")
    if not app_id:
        raise RuntimeError(
            "GITHUB_APP_ID is not set. It is a protected variable, so it is only "
            "present on protected branches (main); re-run from main."
        )

    pem_path = os.path.join(secure_files_dir(), PEM_FILENAME)
    if not Path(pem_path).exists():
        raise RuntimeError(
            f"PEM not found at {pem_path}. Upload {PEM_FILENAME} as a Secure File "
            "in GitLab CI/CD settings, and make sure download-secure-files has run."
        )
    return app_id, pem_path


def preflight() -> int:
    """Prove the posting path works, without posting. Invoked as ``--check``.

    Everything that can fail the posting step — the variable, the key, the App
    installation, and the permissions that installation carries — is knowable
    before the eval starts, and the eval costs the job timeout plus real
    inference spend. Running this in before_script turns a credential fault
    from a discovery made after that spend into one made in a few seconds.

    It resolves the installation through the same request_installation_token()
    the real run uses, so the check cannot drift from the thing it checks. The
    token it mints is revoked immediately and never used; no comment is read,
    written or deleted.

    Two deliberate non-failures:

    * An unprotected ref. GITHUB_APP_ID is a protected variable, so on any ref
      other than main it is absent *by design* — not misconfigured. Failing
      here would make branch smoke-tests impossible, so it warns and lets the
      job run exactly as it did before this check existed.
    * A transport fault. GitHub being briefly unreachable is not a credential
      fault, and should not veto an eval that would otherwise complete; the
      real posting step will still fail loudly at the end if it persists.
    """
    skip = skip_reason()
    if skip:
        print(f"Preflight skipped: {skip}.")
        return 0

    repo = os.environ["GITHUB_REPO"]

    if not os.environ.get("GITHUB_APP_ID", "") and (
        os.environ.get("CI_COMMIT_REF_PROTECTED", "").lower() == "false"
    ):
        print(
            "Preflight skipped: GITHUB_APP_ID is a protected variable and this ref "
            "is not protected, so results cannot be posted from here. Run from main "
            "to exercise the posting path."
        )
        return 0

    try:
        app_id, pem_path = resolve_credentials()
        token, perms = request_installation_token(create_jwt(app_id, pem_path), repo)
    except RuntimeError as exc:
        print(f"ERROR: preflight failed: {exc}", file=sys.stderr)
        return 1
    except (jwt.PyJWTError, ValueError) as exc:
        print(f"ERROR: preflight failed: the PEM could not sign a JWT: {exc}", file=sys.stderr)
        return 1
    except requests.RequestException as exc:
        print(f"WARNING: preflight could not reach GitHub ({exc}); continuing.", file=sys.stderr)
        return 0

    revoke_installation_token(token)

    # Comments are posted through the issues-comments endpoint, but the grant
    # GitHub checks is the one matching the *target*: for a pull request that is
    # pull_requests, not issues. Requiring issues:write would reject a correctly
    # scoped App and push operators into widening its permissions past anything
    # this code uses — the predecessor App posted for months on exactly
    # {metadata: read, pull_requests: write}. Either grant is accepted because
    # either one is sufficient at the endpoint.
    if "write" not in (perms.get("pull_requests"), perms.get("issues")):
        print(
            f"ERROR: preflight failed: the App is installed on {repo} but its "
            f"installation grants neither pull_requests:write nor issues:write "
            f"(granted: {perms or '{}'}). Add Pull requests: Read and write to the "
            "App, and accept the updated permissions on the installation — a "
            "permission added after installation stays pending until accepted.",
            file=sys.stderr,
        )
        return 1

    print(f"Preflight OK: the App is installed on {repo} with comment-write, and the key signs.")
    return 0


def main(argv: list[str] | None = None) -> int:
    # argparse rather than a membership test: a mistyped flag must not fall
    # through and run the real posting step, which before_script would then
    # execute against the PR before the eval has produced anything.
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--check",
        action="store_true",
        help="verify App credentials, installation and permissions, then exit without posting",
    )
    args = parser.parse_args(argv)
    if args.check:
        return preflight()

    skip = skip_reason()
    if skip:
        print(f"Skipping GitHub comment: {skip}.")
        return 0

    pr_number = os.environ["GITHUB_PR_NUMBER"]
    repo = os.environ["GITHUB_REPO"]

    try:
        app_id, pem_path = resolve_credentials()
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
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

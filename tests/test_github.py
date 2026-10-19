"""Tests for strat_creator_eval GitHub PR comment posting."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
import requests

from strat_creator_eval.github import (
    PEM_FILENAME,
    create_jwt,
    delete_previous_comments,
    fallback_comment,
    main,
    post_comment,
)


class TestFallbackComment:
    """The eval job posts to the PR even when it fails, so the fallback has to
    say which happened — a setup failure runs no eval at all."""

    def test_failure_says_failed_with_exit_code(self, monkeypatch):
        monkeypatch.setenv("EVAL_EXIT_CODE", "1")
        monkeypatch.delenv("CI_JOB_URL", raising=False)
        body = fallback_comment()
        assert "failed (exit 1)" in body
        assert "completed" not in body

    def test_success_says_completed(self, monkeypatch):
        monkeypatch.setenv("EVAL_EXIT_CODE", "0")
        monkeypatch.delenv("CI_JOB_URL", raising=False)
        assert "completed but produced no summary" in fallback_comment()

    def test_unset_exit_code_says_completed(self, monkeypatch):
        monkeypatch.delenv("EVAL_EXIT_CODE", raising=False)
        monkeypatch.delenv("CI_JOB_URL", raising=False)
        assert "completed but produced no summary" in fallback_comment()

    def test_never_links_the_job(self, monkeypatch):
        """The job log is on an internal GitLab most PR readers cannot open."""
        monkeypatch.setenv("EVAL_EXIT_CODE", "1")
        monkeypatch.setenv("CI_JOB_URL", "https://gitlab.com/job/123")
        body = fallback_comment()
        assert "gitlab" not in body.lower()
        assert "http" not in body
        assert "](" not in body

    def test_includes_persisted_verdict(self, monkeypatch, tmp_path):
        """The runner writes verdict.json exactly so a dead summary step cannot
        drop a FAIL from the PR comment."""
        import json

        monkeypatch.delenv("EVAL_EXIT_CODE", raising=False)
        monkeypatch.chdir(tmp_path)
        verdict = tmp_path / "workspace" / "eval-results" / "verdict.json"
        verdict.parent.mkdir(parents=True)
        verdict.write_text(
            json.dumps({"verdict": "FAIL", "details": ["[scope_score] mean: >= 1.5 -> 0.0"]})
        )

        body = fallback_comment()

        assert "produced no summary" in body
        assert "**Thresholds: FAIL**" in body
        assert "[scope_score] mean: >= 1.5 -> 0.0" in body

    def test_the_verdict_section_still_links_nothing(self, monkeypatch, tmp_path):
        """The no-links invariant has to survive the new section too — this
        comment lands on a public PR and the job log is internal."""
        import json

        monkeypatch.setenv("EVAL_EXIT_CODE", "1")
        monkeypatch.setenv("CI_JOB_URL", "https://gitlab.com/job/123")
        monkeypatch.chdir(tmp_path)
        verdict = tmp_path / "workspace" / "eval-results" / "verdict.json"
        verdict.parent.mkdir(parents=True)
        verdict.write_text(json.dumps({"verdict": "FAIL", "details": ["[scope_score] -> 0.0"]}))

        body = fallback_comment()

        assert "**Thresholds: FAIL**" in body
        assert "gitlab" not in body.lower()
        assert "http" not in body
        assert "](" not in body

    def test_corrupt_verdict_file_is_ignored(self, monkeypatch, tmp_path):
        monkeypatch.delenv("EVAL_EXIT_CODE", raising=False)
        monkeypatch.chdir(tmp_path)
        verdict = tmp_path / "workspace" / "eval-results" / "verdict.json"
        verdict.parent.mkdir(parents=True)
        verdict.write_text("{not json")

        body = fallback_comment()

        assert "produced no summary" in body
        assert "Thresholds" not in body

    def test_no_verdict_file_leaves_comment_unchanged(self, monkeypatch, tmp_path):
        monkeypatch.delenv("EVAL_EXIT_CODE", raising=False)
        monkeypatch.chdir(tmp_path)

        assert "Thresholds" not in fallback_comment()

    def test_keeps_the_results_heading(self, monkeypatch):
        monkeypatch.delenv("EVAL_EXIT_CODE", raising=False)
        monkeypatch.delenv("CI_JOB_URL", raising=False)
        assert fallback_comment().startswith("## strat-creator Eval Results")


class TestCreateJwt:
    def test_creates_valid_jwt(self, tmp_path):
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.hazmat.primitives.serialization import (
            Encoding,
            NoEncryption,
            PrivateFormat,
        )

        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        pem_path = tmp_path / "test.pem"
        pem_path.write_bytes(
            key.private_bytes(Encoding.PEM, PrivateFormat.TraditionalOpenSSL, NoEncryption())
        )

        import jwt as pyjwt

        token = create_jwt("12345", str(pem_path))
        decoded = pyjwt.decode(token, key.public_key(), algorithms=["RS256"])
        assert decoded["iss"] == "12345"
        assert decoded["exp"] - decoded["iat"] == 660


class TestDeletePreviousComments:
    @patch("strat_creator_eval.github.requests")
    def test_deletes_matching_comments(self, mock_requests):
        page1_resp = MagicMock()
        page1_resp.status_code = 200
        page1_resp.json.return_value = [
            {"id": 1, "body": "<!-- strat-creator-eval sha:abc --> results"},
            {"id": 2, "body": "Unrelated comment"},
            {"id": 3, "body": "<!-- strat-creator-eval sha:def --> old results"},
        ]
        page1_resp.raise_for_status = MagicMock()

        page2_resp = MagicMock()
        page2_resp.status_code = 200
        page2_resp.json.return_value = []
        page2_resp.raise_for_status = MagicMock()

        mock_requests.get.side_effect = [page1_resp, page2_resp]
        mock_requests.delete.return_value = MagicMock()

        delete_previous_comments("fake-token", "owner/repo", "42")

        assert mock_requests.delete.call_count == 2
        delete_calls = mock_requests.delete.call_args_list
        assert "comments/1" in delete_calls[0].args[0]
        assert "comments/3" in delete_calls[1].args[0]

    @patch("strat_creator_eval.github.requests")
    def test_leaves_the_sibling_evals_comments_alone(self, mock_requests):
        """rfe-creator-eval's marker is a different string; a strat run must
        not delete a comment it did not write."""
        page1 = MagicMock()
        page1.status_code = 200
        page1.json.return_value = [{"id": 9, "body": "<!-- rfe-creator-eval sha:abc --> results"}]
        page1.raise_for_status = MagicMock()
        page2 = MagicMock()
        page2.status_code = 200
        page2.json.return_value = []
        page2.raise_for_status = MagicMock()
        mock_requests.get.side_effect = [page1, page2]

        delete_previous_comments("fake-token", "owner/repo", "42")
        mock_requests.delete.assert_not_called()

    @patch("strat_creator_eval.github.requests")
    def test_noop_when_no_comments(self, mock_requests):
        resp = MagicMock()
        resp.status_code = 200
        resp.json.return_value = []
        resp.raise_for_status = MagicMock()
        mock_requests.get.return_value = resp

        delete_previous_comments("fake-token", "owner/repo", "42")
        mock_requests.delete.assert_not_called()


class TestPostComment:
    @patch("strat_creator_eval.github.requests")
    def test_posts_comment(self, mock_requests):
        resp = MagicMock()
        resp.raise_for_status = MagicMock()
        mock_requests.post.return_value = resp

        post_comment("fake-token", "owner/repo", "42", "test body")

        mock_requests.post.assert_called_once()
        args, kwargs = mock_requests.post.call_args
        assert "owner/repo" in args[0]
        assert "42" in args[0]
        assert kwargs["json"] == {"body": "test body"}


class TestMain:
    @patch.dict("os.environ", {}, clear=True)
    def test_skips_when_no_pr_number(self, capsys):
        assert main([]) == 0
        assert "skipping" in capsys.readouterr().out.lower()

    @patch.dict("os.environ", {"GITHUB_PR_NUMBER": "42"}, clear=True)
    def test_skips_when_no_repo(self, capsys):
        assert main([]) == 0
        assert "skipping" in capsys.readouterr().out.lower()

    @patch.dict(
        "os.environ",
        {"GITHUB_PR_NUMBER": "42", "GITHUB_REPO": "owner/repo"},
        clear=True,
    )
    def test_returns_error_when_no_app_id(self):
        assert main([]) == 1

    @patch.dict(
        "os.environ",
        {
            "GITHUB_PR_NUMBER": "42",
            "GITHUB_REPO": "owner/repo",
            "GITHUB_APP_ID": "12345",
            "CI_PROJECT_DIR": "/nonexistent",
        },
        clear=True,
    )
    def test_returns_error_when_pem_missing(self):
        assert main([]) == 1

    @patch(
        "strat_creator_eval.github.get_installation_token",
        side_effect=RuntimeError("App is not installed on 'owner/repo'"),
    )
    @patch("strat_creator_eval.github.create_jwt", return_value="fake-jwt")
    def test_returns_error_when_app_not_installed(
        self, mock_jwt, mock_inst_token, tmp_path, monkeypatch
    ):
        pem_dir = tmp_path / ".secure_files"
        pem_dir.mkdir()
        (pem_dir / PEM_FILENAME).write_text("fake-pem")

        monkeypatch.setenv("GITHUB_PR_NUMBER", "42")
        monkeypatch.setenv("GITHUB_REPO", "owner/repo")
        monkeypatch.setenv("GITHUB_APP_ID", "12345")
        monkeypatch.setenv("CI_PROJECT_DIR", str(tmp_path))

        assert main([]) == 1

    @patch("strat_creator_eval.github.post_comment")
    @patch("strat_creator_eval.github.delete_previous_comments")
    @patch("strat_creator_eval.github.get_installation_token", return_value="inst-token")
    @patch("strat_creator_eval.github.create_jwt", return_value="fake-jwt")
    def test_full_flow(
        self, mock_jwt, mock_inst_token, mock_delete, mock_post, tmp_path, monkeypatch
    ):
        pem_dir = tmp_path / ".secure_files"
        pem_dir.mkdir()
        (pem_dir / PEM_FILENAME).write_text("fake-pem")

        results_file = tmp_path / "workspace" / "eval-results" / "summary.md"
        results_file.parent.mkdir(parents=True)
        results_file.write_text("# Evaluation Summary\nAll passed.")

        monkeypatch.setenv("GITHUB_PR_NUMBER", "42")
        monkeypatch.setenv("GITHUB_REPO", "owner/repo")
        monkeypatch.setenv("GITHUB_APP_ID", "12345")
        monkeypatch.setenv("GITHUB_SHA", "abc123")
        monkeypatch.setenv("CI_PROJECT_DIR", str(tmp_path))
        monkeypatch.chdir(tmp_path)

        assert main([]) == 0

        mock_jwt.assert_called_once_with("12345", str(pem_dir / PEM_FILENAME))
        mock_inst_token.assert_called_once_with("fake-jwt", "owner/repo")
        mock_delete.assert_called_once_with("inst-token", "owner/repo", "42")
        body = mock_post.call_args.args[3]
        assert "<!-- strat-creator-eval sha:abc123 -->" in body
        assert "# Evaluation Summary" in body

    @patch("strat_creator_eval.github.post_comment")
    @patch("strat_creator_eval.github.delete_previous_comments")
    @patch("strat_creator_eval.github.get_installation_token", return_value="inst-token")
    @patch("strat_creator_eval.github.create_jwt", return_value="fake-jwt")
    def test_posts_fallback_when_no_results_file(
        self, mock_jwt, mock_inst_token, mock_delete, mock_post, tmp_path, monkeypatch
    ):
        pem_dir = tmp_path / ".secure_files"
        pem_dir.mkdir()
        (pem_dir / PEM_FILENAME).write_text("fake-pem")

        monkeypatch.setenv("GITHUB_PR_NUMBER", "42")
        monkeypatch.setenv("GITHUB_REPO", "owner/repo")
        monkeypatch.setenv("GITHUB_APP_ID", "12345")
        monkeypatch.setenv("GITHUB_SHA", "abc123")
        monkeypatch.setenv("CI_PROJECT_DIR", str(tmp_path))
        monkeypatch.setenv("EVAL_EXIT_CODE", "1")
        monkeypatch.setenv("CI_JOB_URL", "https://gitlab.com/job/123")
        monkeypatch.chdir(tmp_path)

        assert main([]) == 0

        body = mock_post.call_args.args[3]
        # A failed eval still reports back, and says so rather than claiming
        # it completed — without leaking an internal GitLab URL to a public PR.
        assert "The eval failed (exit 1) without producing a summary." in body
        assert "gitlab" not in body.lower()


@patch("strat_creator_eval.github.post_comment")
@patch("strat_creator_eval.github.delete_previous_comments")
@patch("strat_creator_eval.github.get_installation_token", return_value="inst-token")
@patch("strat_creator_eval.github.create_jwt", return_value="fake-jwt")
class TestPseudonymization:
    """The scrub has to happen on the way out of `main`, not somewhere upstream.

    `runner._build_summary_prompt` asks the model for bare keys, but that prompt
    is executed inside the sandbox by a model running PR-controlled skills. These
    tests pin the host-side boundary: whatever the summary says, the posted body
    carries no internal identifier.
    """

    CASES = (
        "RHAIRFE-1056-enable-tenant-scoped-quotas",
        "RHAIRFE-2675-retire-legacy-scheduler-shim",
    )

    def _setup(self, tmp_path, monkeypatch, summary, cases=CASES):
        pem_dir = tmp_path / ".secure_files"
        pem_dir.mkdir()
        (pem_dir / PEM_FILENAME).write_text("fake-pem")

        results_file = tmp_path / "workspace" / "eval-results" / "summary.md"
        results_file.parent.mkdir(parents=True)
        results_file.write_text(summary)

        for case in cases:
            (tmp_path / "workspace" / "eval" / "dataset" / "cases" / case).mkdir(parents=True)

        monkeypatch.setenv("GITHUB_PR_NUMBER", "42")
        monkeypatch.setenv("GITHUB_REPO", "owner/repo")
        monkeypatch.setenv("GITHUB_APP_ID", "12345")
        monkeypatch.setenv("GITHUB_SHA", "abc123")
        monkeypatch.setenv("CI_PROJECT_DIR", str(tmp_path))
        monkeypatch.chdir(tmp_path)

    def test_posted_body_carries_no_internal_identifier(
        self, mock_jwt, mock_inst_token, mock_delete, mock_post, tmp_path, monkeypatch
    ):
        self._setup(
            tmp_path,
            monkeypatch,
            "| Case | Total |\n| RHAIRFE-1056 | 7/8 |\n| RHAIRFE-2675 | 6/8 |\n",
        )
        assert main([]) == 0

        body = mock_post.call_args.args[3]
        assert "RHAIRFE" not in body
        assert "| case-01 | 7/8 |" in body
        assert "| case-02 | 6/8 |" in body

    def test_strips_a_title_slug_the_model_left_in(
        self, mock_jwt, mock_inst_token, mock_delete, mock_post, tmp_path, monkeypatch
    ):
        """The slug is the actual leak — it is the RFE title, not just its key."""
        self._setup(tmp_path, monkeypatch, "Worst case: RHAIRFE-2675-retire-legacy-scheduler-shim")
        assert main([]) == 0

        body = mock_post.call_args.args[3]
        assert "scheduler" not in body
        assert "Worst case: case-02" in body

    def test_writes_the_mapping_to_the_artifacts_but_never_posts_it(
        self, mock_jwt, mock_inst_token, mock_delete, mock_post, tmp_path, monkeypatch
    ):
        """The pseudonyms are only usable to a maintainer because this file
        exists — in the private job artifacts, not in the comment."""
        self._setup(tmp_path, monkeypatch, "| RHAIRFE-1056 | 7/8 |")
        assert main([]) == 0

        mapping = (tmp_path / "workspace" / "eval-results" / "case-map.md").read_text()
        assert "| case-01 | RHAIRFE-1056-enable-tenant-scoped-quotas |" in mapping
        assert "case-map" not in mock_post.call_args.args[3]

    def test_redacts_when_the_dataset_is_missing(
        self, mock_jwt, mock_inst_token, mock_delete, mock_post, tmp_path, monkeypatch, capsys
    ):
        """No dataset means no mapping. Fail closed and say why in the log —
        an unmappable key is a leak, not a formatting problem."""
        self._setup(tmp_path, monkeypatch, "| RHAIRFE-1056 | 7/8 |", cases=())
        assert main([]) == 0

        assert "RHAIRFE" not in mock_post.call_args.args[3]
        assert "identifiers will be redacted" in capsys.readouterr().out

    def test_reports_an_identifier_that_is_not_in_the_dataset(
        self, mock_jwt, mock_inst_token, mock_delete, mock_post, tmp_path, monkeypatch, capsys
    ):
        self._setup(tmp_path, monkeypatch, "| RHAIRFE-9999 | 7/8 |")
        assert main([]) == 0

        assert "RHAIRFE" not in mock_post.call_args.args[3]
        assert "redacted 1 case identifier" in capsys.readouterr().err

    def test_leaves_the_fallback_comment_intact(
        self, mock_jwt, mock_inst_token, mock_delete, mock_post, tmp_path, monkeypatch
    ):
        """The fallback names no case, so the scrub must be a no-op on it."""
        pem_dir = tmp_path / ".secure_files"
        pem_dir.mkdir()
        (pem_dir / PEM_FILENAME).write_text("fake-pem")
        (tmp_path / "workspace" / "eval" / "dataset" / "cases" / self.CASES[0]).mkdir(parents=True)

        monkeypatch.setenv("GITHUB_PR_NUMBER", "42")
        monkeypatch.setenv("GITHUB_REPO", "owner/repo")
        monkeypatch.setenv("GITHUB_APP_ID", "12345")
        monkeypatch.setenv("CI_PROJECT_DIR", str(tmp_path))
        monkeypatch.delenv("EVAL_EXIT_CODE", raising=False)
        monkeypatch.chdir(tmp_path)

        assert main([]) == 0
        assert "completed but produced no summary" in mock_post.call_args.args[3]


class TestPreflight:
    """``post-github-results --check`` runs in before_script, before the eval.

    Its contract is narrow and worth pinning: it must fail for exactly the
    reasons the real posting step would fail, and skip for exactly the reasons
    the real posting step would skip. Anything stricter turns a job that was
    never going to post into a red one; anything looser puts the end-of-run
    discovery back where it was.
    """

    @pytest.fixture(autouse=True)
    def _neutral_ref_protection(self, monkeypatch):
        """Clear CI_COMMIT_REF_PROTECTED for every test in this class.

        GitLab sets it on every job, so an MR pipeline (unprotected ref) leaves
        "false" in the ambient environment. The preflight's unprotected-ref
        branch then swallows exactly the failures these tests assert on — and
        because the variable is absent on a developer machine, the suite passes
        locally and fails only in CI. Tests that care about the branch set the
        variable themselves.
        """
        monkeypatch.delenv("CI_COMMIT_REF_PROTECTED", raising=False)

    @patch("strat_creator_eval.github.create_jwt")
    def test_skips_when_not_a_pr_run(self, mock_jwt, monkeypatch):
        monkeypatch.delenv("GITHUB_PR_NUMBER", raising=False)
        monkeypatch.setenv("GITHUB_REPO", "owner/repo")

        assert main(["--check"]) == 0
        mock_jwt.assert_not_called()

    def test_fails_when_app_id_missing(self, monkeypatch, capsys):
        monkeypatch.setenv("GITHUB_PR_NUMBER", "42")
        monkeypatch.setenv("GITHUB_REPO", "owner/repo")
        monkeypatch.delenv("GITHUB_APP_ID", raising=False)

        assert main(["--check"]) == 1
        # The protected-variable hint is the whole point: this failure is
        # otherwise indistinguishable from the App being uninstalled.
        assert "protected" in capsys.readouterr().err

    def test_fails_when_pem_missing(self, tmp_path, monkeypatch):
        monkeypatch.setenv("GITHUB_PR_NUMBER", "42")
        monkeypatch.setenv("GITHUB_REPO", "owner/repo")
        monkeypatch.setenv("GITHUB_APP_ID", "12345")
        monkeypatch.setenv("CI_PROJECT_DIR", str(tmp_path))

        assert main(["--check"]) == 1

    @patch(
        "strat_creator_eval.github.request_installation_token",
        side_effect=RuntimeError("App is not installed on 'owner/repo'"),
    )
    @patch("strat_creator_eval.github.create_jwt", return_value="fake-jwt")
    def test_fails_when_app_not_installed(
        self, mock_jwt, mock_inst_token, tmp_path, monkeypatch, capsys
    ):
        pem_dir = tmp_path / ".secure_files"
        pem_dir.mkdir()
        (pem_dir / PEM_FILENAME).write_text("fake-pem")

        monkeypatch.setenv("GITHUB_PR_NUMBER", "42")
        monkeypatch.setenv("GITHUB_REPO", "owner/repo")
        monkeypatch.setenv("GITHUB_APP_ID", "12345")
        monkeypatch.setenv("CI_PROJECT_DIR", str(tmp_path))

        assert main(["--check"]) == 1
        assert "App is not installed" in capsys.readouterr().err

    @patch("strat_creator_eval.github.post_comment")
    @patch("strat_creator_eval.github.delete_previous_comments")
    @patch("strat_creator_eval.github.revoke_installation_token")
    @patch(
        "strat_creator_eval.github.request_installation_token",
        return_value=("inst-token", {"issues": "write", "pull_requests": "write"}),
    )
    @patch("strat_creator_eval.github.create_jwt", return_value="fake-jwt")
    def test_passes_without_posting_or_deleting_anything(
        self, mock_jwt, mock_inst_token, mock_revoke, mock_delete, mock_post, tmp_path, monkeypatch
    ):
        pem_dir = tmp_path / ".secure_files"
        pem_dir.mkdir()
        (pem_dir / PEM_FILENAME).write_text("fake-pem")

        monkeypatch.setenv("GITHUB_PR_NUMBER", "42")
        monkeypatch.setenv("GITHUB_REPO", "owner/repo")
        monkeypatch.setenv("GITHUB_APP_ID", "12345")
        monkeypatch.setenv("CI_PROJECT_DIR", str(tmp_path))

        assert main(["--check"]) == 0
        mock_inst_token.assert_called_once_with("fake-jwt", "owner/repo")
        # The preflight has no use for the token it had to mint; leaving it live
        # for its full hour would be a gratuitous write credential.
        mock_revoke.assert_called_once_with("inst-token")
        # A preflight that mutated the PR would be worse than no preflight.
        mock_delete.assert_not_called()
        mock_post.assert_not_called()

    @patch("strat_creator_eval.github.revoke_installation_token")
    @patch("strat_creator_eval.github.create_jwt", return_value="fake-jwt")
    def test_fails_when_installation_grants_no_comment_write(
        self, mock_jwt, mock_revoke, tmp_path, monkeypatch, capsys
    ):
        """Installed is not the same as permitted.

        A freshly registered App whose permission checkboxes were never ticked
        resolves an installation and mints a token happily, then 403s at the
        post. That is the most likely fault of a just-created App, and it is
        exactly the one an installation-only check waves through.
        """
        pem_dir = tmp_path / ".secure_files"
        pem_dir.mkdir()
        (pem_dir / PEM_FILENAME).write_text("fake-pem")
        monkeypatch.setenv("GITHUB_PR_NUMBER", "42")
        monkeypatch.setenv("GITHUB_REPO", "owner/repo")
        monkeypatch.setenv("GITHUB_APP_ID", "12345")
        monkeypatch.setenv("CI_PROJECT_DIR", str(tmp_path))

        with patch(
            "strat_creator_eval.github.request_installation_token",
            return_value=("inst-token", {"metadata": "read"}),
        ):
            assert main(["--check"]) == 1
        assert "pull_requests:write" in capsys.readouterr().err
        # Still revoked: the token was minted before the permission was judged.
        mock_revoke.assert_called_once_with("inst-token")

    @patch("strat_creator_eval.github.revoke_installation_token")
    @patch("strat_creator_eval.github.create_jwt", return_value="fake-jwt")
    def test_accepts_pull_requests_write_without_an_issues_grant(
        self, mock_jwt, mock_revoke, tmp_path, monkeypatch
    ):
        """The shipped configuration, and the one the predecessor App ran on.

        PR comments go through the issues-comments endpoint, but GitHub checks
        the grant matching the target, so pull_requests:write alone is enough
        for a pull request. Demanding issues:write here would fail a correct
        App and invite widening its permissions for no reason.
        """
        pem_dir = tmp_path / ".secure_files"
        pem_dir.mkdir()
        (pem_dir / PEM_FILENAME).write_text("fake-pem")
        monkeypatch.setenv("GITHUB_PR_NUMBER", "42")
        monkeypatch.setenv("GITHUB_REPO", "owner/repo")
        monkeypatch.setenv("GITHUB_APP_ID", "12345")
        monkeypatch.setenv("CI_PROJECT_DIR", str(tmp_path))

        with patch(
            "strat_creator_eval.github.request_installation_token",
            return_value=("inst-token", {"metadata": "read", "pull_requests": "write"}),
        ):
            assert main(["--check"]) == 0
        mock_revoke.assert_called_once_with("inst-token")

    @patch("strat_creator_eval.github.create_jwt", return_value="fake-jwt")
    def test_reports_app_id_and_key_belonging_to_different_apps(
        self, mock_jwt, tmp_path, monkeypatch, capsys
    ):
        """The signature fault an App migration actually produces.

        Swapping GITHUB_APP_ID without swapping the PEM (or the reverse) yields
        a 401 from GitHub, which used to surface as a raise_for_status
        traceback. It now reports the cause.
        """
        pem_dir = tmp_path / ".secure_files"
        pem_dir.mkdir()
        (pem_dir / PEM_FILENAME).write_text("fake-pem")
        monkeypatch.setenv("GITHUB_PR_NUMBER", "42")
        monkeypatch.setenv("GITHUB_REPO", "owner/repo")
        monkeypatch.setenv("GITHUB_APP_ID", "12345")
        monkeypatch.setenv("CI_PROJECT_DIR", str(tmp_path))

        with patch(
            "strat_creator_eval.github.request_installation_token",
            side_effect=RuntimeError("the App's JWT was rejected (401)"),
        ):
            assert main(["--check"]) == 1
        assert "401" in capsys.readouterr().err

    @patch("strat_creator_eval.github.create_jwt")
    def test_transport_failure_warns_rather_than_vetoing_the_eval(
        self, mock_jwt, tmp_path, monkeypatch, capsys
    ):
        """GitHub being briefly unreachable is not a credential fault.

        Failing here would throw away an eval that would otherwise have
        completed and produced artifacts; the real posting step still fails
        loudly at the end if the outage persists.
        """
        pem_dir = tmp_path / ".secure_files"
        pem_dir.mkdir()
        (pem_dir / PEM_FILENAME).write_text("fake-pem")
        monkeypatch.setenv("GITHUB_PR_NUMBER", "42")
        monkeypatch.setenv("GITHUB_REPO", "owner/repo")
        monkeypatch.setenv("GITHUB_APP_ID", "12345")
        monkeypatch.setenv("CI_PROJECT_DIR", str(tmp_path))

        with patch(
            "strat_creator_eval.github.request_installation_token",
            side_effect=requests.ConnectionError("boom"),
        ):
            assert main(["--check"]) == 0
        assert "WARNING" in capsys.readouterr().err

    def test_skips_on_an_unprotected_ref_where_the_variable_cannot_exist(self, monkeypatch, capsys):
        """GITHUB_APP_ID is protected, so off main it is absent by design.

        Hard-failing would make branch smoke-tests impossible; this leaves such
        runs behaving exactly as they did before the preflight existed.
        """
        monkeypatch.setenv("GITHUB_PR_NUMBER", "42")
        monkeypatch.setenv("GITHUB_REPO", "owner/repo")
        monkeypatch.delenv("GITHUB_APP_ID", raising=False)
        monkeypatch.setenv("CI_COMMIT_REF_PROTECTED", "false")

        assert main(["--check"]) == 0
        assert "not protected" in capsys.readouterr().out

    def test_unknown_flag_exits_rather_than_posting(self):
        """A typo must not fall through to the real posting path.

        before_script runs this; a silently-ignored bad flag would post to the
        PR before the eval had produced anything.
        """
        with pytest.raises(SystemExit) as exc:
            main(["--chek"])
        assert exc.value.code == 2

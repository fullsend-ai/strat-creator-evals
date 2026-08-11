"""Tests for strat_creator_eval GitHub PR comment posting."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from strat_creator_eval.github import (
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
        assert main() == 0
        assert "skipping" in capsys.readouterr().out.lower()

    @patch.dict("os.environ", {"GITHUB_PR_NUMBER": "42"}, clear=True)
    def test_skips_when_no_repo(self, capsys):
        assert main() == 0
        assert "skipping" in capsys.readouterr().out.lower()

    @patch.dict(
        "os.environ",
        {"GITHUB_PR_NUMBER": "42", "GITHUB_REPO": "owner/repo"},
        clear=True,
    )
    def test_returns_error_when_no_app_id(self):
        assert main() == 1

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
        assert main() == 1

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
        (pem_dir / "red-hat-ai-first.private-key.pem").write_text("fake-pem")

        monkeypatch.setenv("GITHUB_PR_NUMBER", "42")
        monkeypatch.setenv("GITHUB_REPO", "owner/repo")
        monkeypatch.setenv("GITHUB_APP_ID", "12345")
        monkeypatch.setenv("CI_PROJECT_DIR", str(tmp_path))

        assert main() == 1

    @patch("strat_creator_eval.github.post_comment")
    @patch("strat_creator_eval.github.delete_previous_comments")
    @patch("strat_creator_eval.github.get_installation_token", return_value="inst-token")
    @patch("strat_creator_eval.github.create_jwt", return_value="fake-jwt")
    def test_full_flow(
        self, mock_jwt, mock_inst_token, mock_delete, mock_post, tmp_path, monkeypatch
    ):
        pem_dir = tmp_path / ".secure_files"
        pem_dir.mkdir()
        (pem_dir / "red-hat-ai-first.private-key.pem").write_text("fake-pem")

        results_file = tmp_path / "workspace" / "eval-results" / "summary.md"
        results_file.parent.mkdir(parents=True)
        results_file.write_text("# Evaluation Summary\nAll passed.")

        monkeypatch.setenv("GITHUB_PR_NUMBER", "42")
        monkeypatch.setenv("GITHUB_REPO", "owner/repo")
        monkeypatch.setenv("GITHUB_APP_ID", "12345")
        monkeypatch.setenv("GITHUB_SHA", "abc123")
        monkeypatch.setenv("CI_PROJECT_DIR", str(tmp_path))
        monkeypatch.chdir(tmp_path)

        assert main() == 0

        mock_jwt.assert_called_once_with("12345", str(pem_dir / "red-hat-ai-first.private-key.pem"))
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
        (pem_dir / "red-hat-ai-first.private-key.pem").write_text("fake-pem")

        monkeypatch.setenv("GITHUB_PR_NUMBER", "42")
        monkeypatch.setenv("GITHUB_REPO", "owner/repo")
        monkeypatch.setenv("GITHUB_APP_ID", "12345")
        monkeypatch.setenv("GITHUB_SHA", "abc123")
        monkeypatch.setenv("CI_PROJECT_DIR", str(tmp_path))
        monkeypatch.setenv("EVAL_EXIT_CODE", "1")
        monkeypatch.setenv("CI_JOB_URL", "https://gitlab.com/job/123")
        monkeypatch.chdir(tmp_path)

        assert main() == 0

        body = mock_post.call_args.args[3]
        # A failed eval still reports back, and says so rather than claiming
        # it completed — without leaking an internal GitLab URL to a public PR.
        assert "The eval failed (exit 1) without producing a summary." in body
        assert "gitlab" not in body.lower()

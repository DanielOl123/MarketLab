import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import subprocess
from scripts.kaggle_bootstrap import approved_sha, heartbeat, PREFIX, redis_url, checkout_approved


class KaggleBootstrap(unittest.TestCase):
    def test_approval(self):
        sha = "a" * 40
        run = dict(head_branch="main", event="push", status="completed", conclusion="success", head_sha=sha)
        self.assertEqual(approved_sha({"workflow_runs": [run]}), sha)
        for key, value in (("head_branch", "feature"), ("event", "pull_request"), ("conclusion", "failure"), ("head_sha", "bad"), ("status", "in_progress")):
            with self.assertRaises(RuntimeError):
                approved_sha({"workflow_runs": [{**run, key: value}]})
        with self.assertRaises(RuntimeError):
            approved_sha({"workflow_runs": []})

    def test_heartbeat(self):
        sha = "a" * 40
        db = Mock()
        for values, expected in [
            (["1", sha, "owner", None], sha),
            ([None, sha, "owner", None], "transition"),
            (["1", sha, "owner", "owner"], "transition"),
            (["1", "unknown", "owner", None], "unknown"),
            ([None, sha, None, None], "offline"),
        ]:
            db.mget.return_value = values
            self.assertEqual(heartbeat(db), expected)
            db.mget.assert_called_with([PREFIX + k for k in ("ready", "revision", "lock", "handover")])

    def test_secret_formats(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "secrets"
            folder.mkdir()
            url = "rediss://example.invalid:6379"
            (folder / "config.json").write_text('{"MARKETLAB_SHARED_REDIS": "' + url + '"}')
            (folder / "config.env").write_text("export MARKETLAB_SHARED_REDIS='" + url + "'")
            self.assertEqual(redis_url(tmp), url)
            (folder / "MARKETLAB_SHARED_REDIS.txt").write_text("redis://different.invalid")
            with self.assertRaises(RuntimeError):
                redis_url(tmp)

    def test_ancestry_checked_before_checkout(self):
        sha = "a" * 40
        with patch("scripts.kaggle_bootstrap.subprocess.run") as run, patch(
            "scripts.kaggle_bootstrap.subprocess.check_output", return_value=sha + "\n"
        ):
            checkout_approved(sha, Path("/tmp/mock-repo"))
            self.assertEqual(run.call_args_list[1].args[0][-4:], ["merge-base", "--is-ancestor", sha, "origin/main"])
            self.assertEqual(run.call_args_list[2].args[0][-3:], ["checkout", "--detach", sha])
            run.reset_mock()
            run.side_effect = [None, subprocess.CalledProcessError(1, ["git"])]
            with self.assertRaises(subprocess.CalledProcessError):
                checkout_approved(sha, Path("/tmp/mock-repo"))
            self.assertEqual(run.call_count, 2)

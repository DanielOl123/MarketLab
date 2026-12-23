import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from scripts.kaggle_bootstrap import heartbeat, PREFIX, redis_url, checkout_main


class KaggleBootstrap(unittest.TestCase):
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

    def test_checkout_main(self):
        sha = "a" * 40
        with patch("scripts.kaggle_bootstrap.subprocess.run") as run, patch(
            "scripts.kaggle_bootstrap.subprocess.check_output", return_value=sha + "\n"
        ):
            self.assertEqual(checkout_main(Path("/tmp/mock-repo")), sha)
            self.assertIn("main", run.call_args_list[0].args[0])
            self.assertEqual(run.call_args_list[1].args[0][-3:], ["checkout", "--detach", sha])
        with patch("scripts.kaggle_bootstrap.subprocess.run") as run, patch(
            "scripts.kaggle_bootstrap.subprocess.check_output", return_value="invalid"
        ), self.assertRaises(RuntimeError):
            checkout_main(Path("/tmp/mock-repo"))

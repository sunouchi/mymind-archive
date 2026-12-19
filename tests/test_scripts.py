# -*- coding: utf-8 -*-
"""scripts/ の部品と、backup.py --check のテスト。キーチェーンにも launchd にも触らない。

    python3 -m unittest discover -s tests -v
"""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
SCRIPTS = os.path.join(REPO, "scripts")
sys.path.insert(0, HERE)
sys.path.insert(0, SCRIPTS)
sys.path.insert(0, REPO)
import backup  # noqa: E402
import store_key  # noqa: E402
from mock_api import KID, SECRET_B64, MockMymind  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.data = os.path.join(self.tmp, "data")
        self.config = os.path.join(self.tmp, "config")
        os.makedirs(self.config)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("MYMIND_")}
        self.env.update({"MYMIND_ARCHIVE_DIR": self.data, "MYMIND_ARCHIVE_CONFIG_DIR": self.config,
                         "PYTHON": sys.executable, "PYTHONUTF8": "1"})

    def call(self, *argv, **env):
        return subprocess.run(list(argv), env=dict(self.env, **env), capture_output=True, text=True, timeout=120)

    def runs(self):
        with open(os.path.join(self.data, "runs.jsonl"), encoding="utf-8") as f:
            return [json.loads(line) for line in f]


class CheckTest(Base):
    """backup.py --check。実行の記録だけを読み、止まっているかを決める。"""

    def check(self, *records, args=()):
        os.makedirs(self.data, exist_ok=True)
        with open(os.path.join(self.data, "runs.jsonl"), "w", encoding="utf-8") as f:
            for hours_ago, rec in records:
                at = datetime.now(timezone.utc) - timedelta(hours=hours_ago)
                f.write(json.dumps(dict({"at": at.strftime("%Y-%m-%dT%H:%M:%SZ")}, **rec), ensure_ascii=False) + "\n")
        p = self.call(sys.executable, os.path.join(REPO, "backup.py"), "--check", *args)
        self.assertEqual(p.stderr, "")
        return p.returncode, p.stdout

    GOOD = {"complete": True, "listed": 5, "total": 6, "media_pending": 2, "note": [], "action": []}

    def test_never_ran(self):
        p = self.call(sys.executable, os.path.join(REPO, "backup.py"), "--check")
        self.assertEqual(p.returncode, 1)
        self.assertIn("まだ 1 度も動いていません", p.stdout)
        self.assertFalse(os.path.exists(self.data))  # 確かめるだけで、置き場は作らない

    def test_ok(self):
        code, out = self.check((5, self.GOOD))
        self.assertEqual(code, 0)
        self.assertIn("一覧 5 件 / 手元 6 件 / 取っていない画像・原本 2", out)

    def test_too_old(self):
        code, out = self.check((50, self.GOOD))
        self.assertEqual(code, 1)
        self.assertIn("50 時間たっています", out)
        self.assertEqual(self.check((50, self.GOOD), args=("--max-age-hours", "72"))[0], 0)

    def test_one_network_failure_is_not_a_problem_but_two_days_are(self):
        bad = {"complete": False, "note": ["一覧の取得が途中で失敗: HTTP 503"], "action": []}
        self.assertEqual(self.check((29, self.GOOD), (5, bad))[0], 0)
        code, out = self.check((53, self.GOOD), (29, bad), (5, bad))
        self.assertEqual(code, 1)
        self.assertIn("HTTP 503", out)

    def test_low_credit_is_not_a_problem(self):
        self.assertEqual(self.check((5, dict(self.GOOD, note=["30日枠の残りが少ないので、画像・原本はここまで。続きは次回"])))[0], 0)

    def test_needs_a_person(self):
        code, out = self.check((29, self.GOOD), (5, dict(self.GOOD, action=["300 件が一覧から消えています"])))
        self.assertEqual(code, 1)
        self.assertIn("300 件が一覧から消えています", out)
        # 直ったあとの回があれば、もう挙げない
        self.assertEqual(self.check((29, dict(self.GOOD, action=["300 件が一覧から消えています"])), (5, self.GOOD))[0], 0)

    def test_broken_line_is_skipped(self):
        self.check((5, self.GOOD))
        with open(os.path.join(self.data, "runs.jsonl"), "a", encoding="utf-8") as f:
            f.write('{"at": "2026-')
        self.assertEqual(self.call(sys.executable, os.path.join(REPO, "backup.py"), "--check").returncode, 0)


class DailyTest(Base):
    """launchd が呼ぶ入口（scripts/daily.sh）。"""

    def setUp(self):
        super().setUp()
        self.mock = MockMymind()
        self.addCleanup(self.mock.close)
        self.env["MYMIND_API_BASE"] = self.mock.base

    def daily(self, secret=SECRET_B64):
        return self.call("/bin/bash", os.path.join(SCRIPTS, "daily.sh"), MYMIND_KID=KID, MYMIND_SECRET=secret)

    def test_runs_backup(self):
        p = self.daily()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(len(self.runs()), 1)
        self.assertEqual(p.stderr, "")

    def test_hook_sees_the_exit_code(self):
        with open(os.path.join(self.config, "hook.sh"), "w", encoding="utf-8") as f:
            f.write('echo 始め\ntrap \'echo "終わり $?"\' EXIT\n')
        p = self.daily()
        self.assertEqual(p.returncode, 0)
        self.assertTrue(p.stdout.startswith("始め\n") and p.stdout.endswith("終わり 0\n"), p.stdout)
        p = self.daily(secret="d3Jvbmctc2VjcmV0LXdyb25nLXNlY3JldC13cm9uZyE=")
        self.assertEqual(p.returncode, 2)
        self.assertTrue(p.stdout.endswith("終わり 2\n"), p.stdout)

    def test_rejected_key_is_recorded_and_found_by_check(self):
        self.daily()
        self.daily(secret="d3Jvbmctc2VjcmV0LXdyb25nLXNlY3JldC13cm9uZyE=")
        self.assertFalse(self.runs()[-1]["complete"])
        p = self.call(sys.executable, os.path.join(REPO, "backup.py"), "--check")
        self.assertEqual(p.returncode, 1)
        self.assertIn("認証に失敗しました", p.stdout)


class FetchTest(Base):
    """画像・原本の取得は、Python だけのときも、curl に取らせるときも、同じ結果になる。"""

    def setUp(self):
        super().setUp()
        self.mock = MockMymind()
        self.addCleanup(self.mock.close)
        self.mock.files[("a", "blob")] = (b"x" * 1000, "image/png")
        self.mock.files[("a", "empty")] = (b"", "image/png")
        self.dest = os.path.join(self.tmp, "new", "file")
        p = mock.patch.object(backup, "API_BASE", self.mock.base)
        p.start()
        self.addCleanup(p.stop)
        self.client = backup.Client(KID, SECRET_B64, {}, dict(backup.DEFAULT_CONFIG))

    def both(self):
        for curl in (None, "/usr/bin/curl"):
            if curl and not os.path.exists(curl):
                continue
            with self.subTest(curl=curl), mock.patch.object(backup, "CURL", curl):
                yield curl

    def fails(self, status, kind, **kw):
        with self.assertRaises(backup.ApiError) as e:
            self.client.fetch_plain("%s/cdn/a/%s?Signature=secret" % (self.mock.base, kind), self.dest, **kw)
        self.assertEqual(e.exception.status, status)
        self.assertNotIn("secret", str(e.exception))

    def test_ok(self):
        for _ in self.both():
            got = self.client.fetch_plain(self.mock.base + "/cdn/a/blob", self.dest, 1000)
            self.assertEqual(got, ("image/png", 1000))
            with open(self.dest, "rb") as f:
                self.assertEqual(f.read(), b"x" * 1000)

    def test_failures(self):
        for _ in self.both():
            self.fails(413, "blob", max_bytes=999)
            self.fails(404, "none")
            self.fails(0, "empty")

    def test_unreachable_and_unsafe_url(self):
        for curl in self.both():
            with mock.patch.object(backup, "API_BASE", "http://127.0.0.1:1"), self.assertRaises(backup.ApiError) as e:
                self.client.fetch_plain("http://127.0.0.1:1/x", self.dest)
            self.assertEqual(e.exception.status, 0)
            with self.assertRaises(backup.ApiError):
                self.client.fetch_plain("http://example.com/x", self.dest)
            if curl:
                with self.assertRaises(backup.ApiError):
                    self.client.fetch_plain(self.mock.base + '/cdn/a/blob"\noutput = "/tmp/x', self.dest)

    def test_signed_url_is_not_in_the_process_list(self):
        done = subprocess.CompletedProcess([], 0, "200 image/png", "")
        os.makedirs(os.path.dirname(self.dest))
        with open(self.dest, "wb") as f:
            f.write(b"x")
        with mock.patch.object(backup, "CURL", "/usr/bin/curl"), \
                mock.patch.object(backup.subprocess, "run", return_value=done) as run:
            self.client.fetch_plain("https://example.com/x?Signature=secret", self.dest)
        self.assertNotIn("secret", " ".join(run.call_args.args[0]))
        self.assertIn("secret", run.call_args.kwargs["input"])


class StoreKeyTest(unittest.TestCase):
    """鍵を聞いて渡すところ。値が、画面・引数に出ないこと。"""

    KID = "kidkidkidkidkidkid0001"
    SECRET = "c2VjcmV0LXNlY3JldC1zZWNyZXQtc2VjcmV0LXNlY3I="

    def main(self, *answers, args=("--no-probe",)):
        calls = []
        out = io.StringIO()
        with mock.patch.object(store_key.getpass, "getpass", side_effect=list(answers)), \
                mock.patch.object(store_key.login_session, "run", side_effect=lambda argv, stdin=b"", sink=None: calls.append((argv, stdin)) or 0), \
                mock.patch.object(sys, "argv", ["store_key.py"] + list(args)), contextlib.redirect_stdout(out):
            code = store_key.main()
        return code, calls, out.getvalue()

    def test_values_go_through_stdin_only(self):
        code, calls, out = self.main(self.KID, " %s\n" % self.SECRET)  # 前後の空白は落とす
        self.assertEqual(code, 0)
        self.assertEqual(len(calls), 1)
        argv, stdin = calls[0]
        self.assertEqual(json.loads(stdin), {"kid": self.KID, "secret": self.SECRET})
        for value in (self.KID, self.SECRET):
            self.assertNotIn(value, " ".join(argv))
            self.assertNotIn(value, out)

    def test_probe_follows(self):
        _, calls, _ = self.main(self.KID, self.SECRET, args=())
        self.assertEqual(calls[1][0][-1], "--probe")
        self.assertEqual(calls[1][1], b"")

    def test_asks_again(self):
        code, calls, out = self.main("", 'a"b; rm', self.KID, self.SECRET)
        self.assertEqual((code, len(calls)), (0, 1))
        self.assertIn("何も入っていません", out)
        self.assertIn("鍵に使われない文字", out)

    def test_swapped(self):
        code, calls, out = self.main(self.SECRET, self.KID)
        self.assertEqual((code, calls), (1, []))
        self.assertIn("逆になっている", out)


if __name__ == "__main__":
    unittest.main()

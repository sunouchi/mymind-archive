#!/usr/bin/env python3
"""画面にログインしているセッションの側で、コマンドを 1 回だけ動かす。

SSH 越しのセッションからは、ログインキーチェーンが開かない（"User interaction is not allowed"）。
launchd に 1 回きりの仕事として渡すと、画面にログインしている側で動くので、ロックを外さずに読み書きできる。

使い方（例: SSH 越しに、お試し実行をする）:
  scripts/login_session.py ./backup.py --probe

Python 3.9 以上 / 標準ライブラリのみ。
"""

import errno
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile
import time

START_TIMEOUT = 20  # 仕事が始まるまで待つ秒数

# $0 = 作業用フォルダ、$@ = 動かすコマンド。標準入力は名前付きパイプから受け取り、ディスクには残さない
WRAPPER = '"$@" < "$0/in" > "$0/out" 2>&1; echo $? > "$0/code.tmp"; mv "$0/code.tmp" "$0/code"'


class SessionError(Exception):
    pass


def _open_writer(path):
    """読む側（仕事）が開くのを待ってから、パイプを書き込みで開く。"""
    deadline = time.time() + START_TIMEOUT
    while True:
        try:
            fd = os.open(path, os.O_WRONLY | os.O_NONBLOCK)
            os.set_blocking(fd, True)
            return fd
        except OSError as e:
            if e.errno != errno.ENXIO:
                raise
            if time.time() > deadline:
                raise SessionError("仕事が始まりませんでした。この Mac の画面にログインしているか確かめてください")
            time.sleep(0.1)


def run(argv, stdin=b"", sink=None):
    """argv を画面の側のセッションで動かし、終了コードを返す。出力は sink(bytes) に流す。"""
    sink = sink or (lambda b: (sys.stdout.buffer.write(b), sys.stdout.flush()))
    uid = os.getuid()
    label = "local.mymind-archive.once.%d" % os.getpid()
    work = tempfile.mkdtemp(prefix="mymind-archive-")  # 自分しか読めない（0700）
    plist = os.path.join(work, "job.plist")
    env = {"PYTHONUNBUFFERED": "1", "PYTHONUTF8": "1", "PATH": "/usr/bin:/bin:/usr/sbin:/sbin"}
    env.update({k: v for k, v in os.environ.items() if k.startswith("MYMIND_ARCHIVE_")})
    try:
        os.mkfifo(os.path.join(work, "in"), 0o600)
        with open(os.path.join(work, "out"), "wb"):
            pass
        with open(plist, "wb") as f:
            plistlib.dump({
                "Label": label,
                "ProgramArguments": ["/bin/bash", "-c", WRAPPER, work] + list(argv),
                "WorkingDirectory": os.getcwd(),
                "EnvironmentVariables": env,
                "RunAtLoad": True,
            }, f)
        r = subprocess.run(["/bin/launchctl", "bootstrap", "gui/%d" % uid, plist], capture_output=True, text=True)
        if r.returncode != 0:
            raise SessionError("画面の側のセッションに渡せませんでした: " + (r.stderr or r.stdout).strip())
        fd = _open_writer(os.path.join(work, "in"))
        with os.fdopen(fd, "wb") as f:
            f.write(stdin)
        code_path = os.path.join(work, "code")
        with open(os.path.join(work, "out"), "rb") as out:
            while True:
                finished = os.path.exists(code_path)
                chunk = out.read()
                if chunk:
                    sink(chunk)
                if finished:
                    break
                time.sleep(0.2)
        with open(code_path) as f:
            return int(f.read().strip() or 1)
    finally:
        subprocess.run(["/bin/launchctl", "bootout", "gui/%d/%s" % (uid, label)], capture_output=True)
        shutil.rmtree(work, ignore_errors=True)


def main():
    argv = sys.argv[1:]
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__.strip())
        return 0 if argv else 2
    try:
        return run(argv)
    except SessionError as e:
        print(str(e), file=sys.stderr)
        return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)

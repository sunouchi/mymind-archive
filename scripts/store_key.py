#!/usr/bin/env python3
"""mymind の API キーを、この Mac のログインキーチェーンに入れて、通るかまで確かめる。

  scripts/store_key.py            キー ID とシークレットを順に聞く（貼り付けても画面には出ない）
  scripts/store_key.py --no-probe 入れるだけ。mymind には問い合わせない

SSH 越しでも、キーチェーンのロックを外さずに使える（scripts/login_session.py を参照）。
値は、名前付きパイプと標準入力だけで渡す。ファイル・コマンドの引数・画面・ログには出さない。

Python 3.9 以上 / 標準ライブラリのみ。
"""

import getpass
import json
import os
import re
import subprocess
import sys

import login_session

SERVICE = os.environ.get("MYMIND_ARCHIVE_KEYCHAIN_SERVICE") or "mymind-archive"
SECURITY = "/usr/bin/security"
HERE = os.path.dirname(os.path.realpath(__file__))
ALLOWED = re.compile(r"^[A-Za-z0-9+/=_.-]{6,512}$")


def ask(label):
    while True:
        value = "".join(getpass.getpass("%s を貼り付けて Enter: " % label).split())
        if not value:
            print("  何も入っていません。もう一度どうぞ")
        elif not ALLOWED.match(value):
            print("  鍵に使われない文字が混ざっています。コピーし直して、もう一度どうぞ")
        else:
            print("  受け取りました（%d 文字）" % len(value))
            return value


def store_in_session():
    """画面の側のセッションで動く部分。標準入力の JSON を受け取り、書き込んでから読み直して比べる。"""
    values = json.loads(sys.stdin.read())
    commands = "".join(
        'add-generic-password -U -s "%s" -a "%s" -w "%s"\n' % (SERVICE, account, values[account])
        for account in ("kid", "secret"))
    subprocess.run([SECURITY, "-i"], input=commands, capture_output=True, text=True)
    for account in ("kid", "secret"):
        r = subprocess.run([SECURITY, "find-generic-password", "-s", SERVICE, "-a", account, "-w"],
                           capture_output=True, text=True)
        if r.returncode != 0 or r.stdout.strip() != values[account]:
            print("NG  キーチェーンに入れられませんでした（%s）" % account)
            return 1
    print("OK  キーチェーンに入れました（サービス名 %s）" % SERVICE)
    return 0


def main():
    args = sys.argv[1:]
    if "-h" in args or "--help" in args:
        print(__doc__.strip())
        return 0
    if "--in-session" in args:
        return store_in_session()
    kid = ask("1/2 キー ID（Key ID）")
    secret = ask("2/2 シークレット（Your private key）")
    if len(kid) >= len(secret):
        print("NG  キー ID のほうが長いので、2 つが逆になっているようです。最初からやり直してください")
        return 1
    me = [sys.executable, os.path.realpath(__file__), "--in-session"]
    code = login_session.run(me, stdin=json.dumps({"kid": kid, "secret": secret}).encode("utf-8"))
    if code != 0 or "--no-probe" in args:
        return code
    print("mymind に問い合わせて、鍵が通るかを確かめます（数十秒かかることがあります）")
    return login_session.run([sys.executable, os.path.join(os.path.dirname(HERE), "backup.py"), "--probe"])


if __name__ == "__main__":
    try:
        sys.exit(main())
    except login_session.SessionError as e:
        print("NG  " + str(e), file=sys.stderr)
        sys.exit(1)
    except (KeyboardInterrupt, EOFError):
        print("\n中止しました。何も入れていません", file=sys.stderr)
        sys.exit(130)

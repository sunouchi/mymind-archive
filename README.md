# mymind-archive

[mymind](https://mymind.com) に保存したものを、公式 API で毎日手元に写していくスクリプトです。
mymind で消したものも、手元には残ります。

非公式のツールです。mymind とは関係ありません。

## 何をするか

- 毎日 1 回、全件の一覧を取って手元と比べる
- 新しいものは保存する。更新されたものは最新の状態で上書きする
- mymind から消えたものは、手元からは消さずに「削除日」を書き足す
  （消してから 30 日以内なら、消える直前の最後の状態を取りに行く）
- ゴミ箱から戻したものは、削除の印を外す
- 画像・PDF などの原本とスクリーンショットも保存する
- 設定すれば、指定したフォルダ（Dropbox など）へ一方通行で写しを置く

Python 3.9 以上、標準ライブラリだけで動きます。macOS を想定しています。
画像の置き場は TLS 1.3 でしかつながりません。macOS 標準の Python のように TLS 1.3 に対応していないときは、画像と原本の取得だけ macOS 標準の `curl` を使います。

## 置き場所

コードと、あなたのデータは別の場所に置きます。データ・設定・API キーはこのリポジトリに入りません。

| もの | 場所 |
|---|---|
| コード | このリポジトリ（どこに clone してもよい） |
| 設定 | `~/.config/mymind-archive/config.json` |
| 毎日の実行に足す処理 | `~/.config/mymind-archive/hook.sh`（任意） |
| API キー | macOS のキーチェーン |
| データ | `~/mymind-archive`（設定の `data_dir` で変更可） |
| 写し | 設定の `mirror_dir`（任意） |
| ログ | `~/Library/Logs/mymind-archive/backup.log` |

`data_dir` や `mirror_dir` がこのリポジトリの中を指していると、誤ってコミットしないようスクリプトは止まります。

## セットアップ

### 1. API キーを作る

<https://access.mymind.com/extensions> の「Create new key」でキーを作ります。権限は **Read only** で足ります。
初めは書き込みもできる Full access が選ばれているので、選び直してください。
キー ID とシークレット（private key）が表示されます。シークレットは一度しか表示されません。

### 2. キーチェーンに入れる

```sh
./scripts/store_key.py
```

キー ID とシークレットを順に聞かれるので、貼り付けて Enter を押します（画面には表示されません）。
キーチェーンに入れたあと、続けて mymind に問い合わせ、認証が通るかまで確かめます。

SSH 越しの作業では、ふつうはキーチェーンがロックされていて読み書きできません。このスクリプトは、
その Mac の画面にログインしているセッションの側で動くので、ロックを外さずにそのまま使えます。

### 3. 設定を書く（任意）

```sh
mkdir -p ~/.config/mymind-archive
cp config.example.json ~/.config/mymind-archive/config.json
```

設定ファイルがなくても既定値で動きます。写しを置くなら、`mirror_dir` にフォルダを書きます。

### 4. お試し

```sh
./backup.py --probe
```

何も書き込まずに、認証が通るか、何件あるか、API クレジットをどれだけ使うかを表示します。

SSH 越しに動かすときは、`./scripts/login_session.py` を前に付けます。
以降の `./backup.py` も同じです。

```sh
./scripts/login_session.py ./backup.py --probe
```

### 5. 1 回目を動かす

```sh
./backup.py
```

文章と生データは 1 回で全部そろいます。画像・原本は 1 件ずつ取るので、件数が多いと
クレジットの残りを見て途中で止まります。続きは次の回に自動で再開します。

### 6. 毎日動かす

```sh
./scripts/install-launchd.sh
```

毎日 4:20 に動きます。時刻を変えるなら `MYMIND_ARCHIVE_HOUR=6 MYMIND_ARCHIVE_MINUTE=0 ./scripts/install-launchd.sh`。
外すときは `./scripts/uninstall-launchd.sh`（データは残ります）。

launchd での名前は `local.mymind-archive` です。登録するときに `MYMIND_ARCHIVE_LABEL` を付ければ変えられます。
外すときも同じ値を付けてください。

`mirror_dir` がクラウドストレージのフォルダ（`~/Library/CloudStorage/...`）の場合、初回に macOS が
アクセス許可を聞いてくることがあります。登録したあと一度 `launchctl kickstart gui/$(id -u)/local.mymind-archive`
で動かして、画面に許可のダイアログが出ていないか確かめてください。

## 止まっていないかを確かめる

```sh
./backup.py --check
```

実行の記録（`runs.jsonl`）を読むだけで、通信はしません。問題があれば内容を表示し、終了コード 1 で終わります。
次のどれかに当たると、問題とみなします。

- 最後に成功してから 36 時間を超えている（`--max-age-hours` で変更可）
- API キーが見つからない、または認証が通らない
- 一覧から一度に大量に消えていて、削除扱いにするのを見送った

1 回だけの通信の失敗と、クレジットが足りずに画像・原本を次回に回したことは、待てば直るので問題とみなしません。

ほかの見張りの仕組みから呼ぶか、次の `hook.sh` と組み合わせて使ってください。

### 毎日の実行に処理を足す

`~/.config/mymind-archive/hook.sh` を置くと、毎日の実行（`scripts/daily.sh`）が初めに読み込みます。
たとえば、失敗したときに画面へ通知を出すには、次のように書きます。

```sh
trap '[ $? -eq 0 ] || osascript -e "display notification \"実行に失敗しました\" with title \"mymind-archive\""' EXIT
```

## 保存される形

```
~/mymind-archive/
  index.jsonl                 1 行 1 件（タイトル、URL、保存日、更新日、削除日、ファイルの場所）
  deleted.md                  mymind から消したものの一覧（新しく消した順）
  runs.jsonl                  実行の記録
  state.json                  スクリプトが使う管理情報
  items/2026-11/
    20261120_タイトル_xxxxxx.md             読む用。タグ、スペース、要約、メモ、本文
    20261120_タイトル_xxxxxx.screenshot.png  保存時のページ全体（長いページは .pdf）
    20261120_タイトル_xxxxxx.pdf             アップロードした原本
  raw/
    <ID>.json                 API が返した生データ
    <ID>.embeddings.json      mymind が持っているベクトル
```

- ファイル名は「保存日_タイトル_ID の末尾」。あとでタイトルが変わってもファイル名は変えません
- Markdown の先頭に `status: active` か `status: deleted` が入ります
- 生データがあれば Markdown はいつでも作り直せます: `./backup.py --rebuild`

## 設定

`~/.config/mymind-archive/config.json`

| キー | 既定値 | 意味 |
|---|---|---|
| `data_dir` | `~/mymind-archive` | データの置き場 |
| `mirror_dir` | `null` | 写し先。写し側のファイルは消さない。写し側で消えたものは次回また写す |
| `include_embeddings` | `true` | ベクトルも保存する |
| `download_screenshots` | `true` | スクリーンショットを保存する |
| `download_blobs` | `true` | 原本ファイルを保存する |
| `try_direct_media_url` | `true` | 画像の URL が直接取れるなら先にそちらを試す |
| `sustained_reserve_ratio` | `0.3` | 30 日枠のクレジットがこの割合を切ったら、画像・原本の取得を次回に回す |
| `max_blob_mb` | `200` | これより大きい原本は取らない |
| `mass_delete_guard` | `0.3` | 一度にこの割合を超えて一覧から消えたら、API の不調を疑って削除扱いにしない |

環境変数 `MYMIND_ARCHIVE_DIR` `MYMIND_MIRROR_DIR` `MYMIND_ARCHIVE_CONFIG_DIR` でも指定できます。

## 知っておくこと

- **削除の検知は実行の間隔に依存します。** 保存してから次の実行までに消したものは、記録に残りません
- **大量に消したとき。** 一度に 3 割を超えて（かつ 20 件を超えて）消えていると、安全のため削除扱いにしません。
  本当に消したのなら `./backup.py --accept-mass-delete` を一度動かしてください
- **写しは同期ではありません。** 一方通行のコピーです。原本は `data_dir` 側です
- **更新前の版は残りません。** 上書きします。前の版が要るなら、写し先のサービスの版履歴に頼ることになります
- **API クレジット。** mymind の API はプランごとにクレジットの枠があります。このスクリプトは
  ほかの用途の分を残すよう、30 日枠が 3 割を切ると画像・原本の取得をやめます

### 実物の API で確かめたこと（2026 年 12 月）

- 署名に使うシークレットは base64 デコードし、`path` クレームにはクエリを含めない方式で通りました。
  通らなくなったときは、残りの 3 通りも順に試します
- 一覧に画像の URL は入っていません。画像と原本は API 経由で 1 件ずつ取ります
- 消費クレジットは、一覧が 1 回で 1、画像と原本が 1 件で 2 でした。実際の消費は毎回ログに出します
- 保存した Web ページの本文は、API からは取れません（自分で書いたメモと、X の投稿の本文は取れます）。
  代わりに、スクリーンショットがページ全体を撮ったもので、長いページは文字の情報が入った PDF です
- スペースは一覧に入っていないので、`GET /spaces` の答えと組み合わせます

## テスト

作り物の API サーバーを相手に、保存・更新・削除・復活・中断と再開を通しで確かめます。

```sh
python3 -m unittest discover -s tests -v
```

## ライセンスと利用条件

コードは MIT ライセンスです（[LICENSE](LICENSE)）。

mymind の API には mymind 側の利用規約があります（<https://access.mymind.com/api/terms>）。
API は個人的・非商用の利用に限られています。このツールを使うときは、そちらにも従ってください。

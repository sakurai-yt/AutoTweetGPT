# AutoTweetGPT

指定したテーマから、X向けに130文字以内の日本語の投稿を作るPythonツールです。手元で文章をプレビューしたり、AWS LambdaからXへ投稿したりできます。既定のテーマは技術トレンドです。ニュースの自動取得は行わないため、最近の出来事を扱うときは確認済みの事実をテーマに含めてください。

## 手元でプレビューする

Python 3の標準ライブラリだけで動作します。環境変数 `OPENAI_API_KEY` にAPIキーを設定し、次を実行してください。

```sh
python3 lambda-function.py --topic "スマートフォンの写真を月ごとに整理するコツ"
```

生成した本文が端末に表示されます。プレビューではOpenAIのAPI利用料が発生します。Xの認証情報は不要です。130文字を超えた案は一度だけ書き直し、再び超過した場合はエラーで終了します。

## Lambdaから投稿する

1. リポジトリの直下で `zip autotweet.zip lambda-function.py` を実行します。
2. PythonランタイムのLambda関数にZIPをアップロードし、ハンドラーを `lambda-function.lambda_handler` に設定します。各API通信のタイムアウトは30秒です。書き直しと投稿を含む場合を考慮して、関数のタイムアウトは120秒を目安に設定してください。
3. 下表の環境変数を設定し、まず次のJSONをテストイベントとして実行します。

```json
{"dry_run": true, "topic": "生成AIを使って会議の議題を整理するコツ"}
```

`body` に投稿案が返ります。**公開するとき**は `dry_run` を `false` にします。`dry_run` を省略した既存の定期実行も投稿モードで動き、空のイベント `{}` は既定のテーマで1件投稿します。実行のたびに新しく生成するため、プレビューと次回の投稿の文面は異なる場合があります。

| 環境変数 | 用途 |
| --- | --- |
| `OPENAI_API_KEY` | プレビュー・投稿の両方で使用するOpenAI APIキー |
| `OPENAI_MODEL` | 任意。既定は `gpt-5.4-mini`。Chat Completions対応モデルを指定 |
| `TWITTER_BEARER_TOKEN` | 投稿するときに使用するXのOAuth 2.0ユーザーアクセストークン。投稿先アカウントで `tweet.read`、`tweet.write`、`users.read` を許可 |

Xの開発者コンソールで発行するアプリ専用Bearer Tokenでは投稿できません。ユーザートークンの更新は運用側で行ってください。[Xの認証方式とスコープ](https://docs.x.com/fundamentals/authentication/guides/v2-authentication-mapping)

成功時は `tweet_id` で投稿を特定できます。生成エラーやXのエラーはLambdaの関数エラーになります。Xに送信した後で通信が切れると、投稿が公開済みでもエラーになることがあります。再実行前に投稿履歴を確認してください。定期実行ではLambdaの非同期再試行設定も確認してください。[AWSの非同期実行と再試行](https://docs.aws.amazon.com/lambda/latest/dg/invocation-async-error-handling.html)

## テスト

```sh
python3 -m unittest -v
```

テストはOpenAIとXの応答をローカルで再現します。APIキーは不要です。

## 貢献

リポジトリをフォークし、作業ブランチで変更とテストを行ってからプルリクエストを作成してください。

## ライセンス

[MIT License](LICENSE)

import argparse
import json
import os
from http.client import HTTPException, HTTPSConnection


DEFAULT_TOPIC = "技術トレンドから一つ選び、暮らしや仕事で役立つ場面を紹介する"
MAX_LENGTH = 130


def required_setting(name):
    value = os.environ.get(name, "").strip()
    if not value:
        raise ValueError(f"環境変数 {name} を設定してください。")
    return value


def post_json(host, path, token, payload, expected_status):
    connection = HTTPSConnection(host, timeout=30)
    try:
        connection.request(
            "POST",
            path,
            body=json.dumps(payload).encode("utf-8"),
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        )
        response = connection.getresponse()
        if response.status != expected_status:
            raise RuntimeError(f"{host} が HTTP {response.status} を返しました。")
        body = response.read()
    except (HTTPException, OSError):
        raise RuntimeError(f"{host} との通信に失敗しました。") from None
    except ValueError:
        raise RuntimeError(f"{host} に送る認証情報の形式を確認してください。") from None
    finally:
        connection.close()

    try:
        result = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise RuntimeError(f"{host} の応答を JSON として読み取れませんでした。") from None
    if not isinstance(result, dict):
        raise RuntimeError(f"{host} の応答形式を確認してください。")
    return result


def generate_tweet_content(topic=DEFAULT_TOPIC):
    api_key = required_setting("OPENAI_API_KEY")
    model = os.environ.get("OPENAI_MODEL", "gpt-5.4-mini")
    messages = [
        {
            "role": "developer",
            "content": (
                f"指定されたテーマで、X向けに日本語で{MAX_LENGTH}文字以内の投稿を一つ書いてください。"
                "具体例を一つ入れ、本文だけを返してください。未確認のニュース、日付、出典は作らないでください。"
            ),
        },
        {"role": "user", "content": topic},
    ]
    for attempt in range(2):
        completion = post_json(
            "api.openai.com", "/v1/chat/completions", api_key,
            {"model": model, "messages": messages, "max_completion_tokens": 1024}, 200,
        )
        try:
            choice = completion["choices"][0]
            message = choice["message"]
            finish_reason = choice["finish_reason"]
            content = message["content"]
        except (KeyError, IndexError, TypeError):
            raise RuntimeError("OpenAI の応答から投稿本文を取得できませんでした。") from None
        if finish_reason != "stop" or message.get("refusal"):
            raise RuntimeError("OpenAI から投稿できる完成文が返りませんでした。")
        if not isinstance(content, str) or not content.strip():
            raise RuntimeError("OpenAI の投稿本文が空です。")
        text = content.strip()
        if len(text) <= MAX_LENGTH:
            return text
        if attempt == 0:
            messages.extend([
                {"role": "assistant", "content": text},
                {
                    "role": "user",
                    "content": f"{len(text)}文字あります。要点を一つに絞り、{MAX_LENGTH}文字以内に書き直してください。",
                },
            ])
    raise RuntimeError(f"書き直した投稿も{MAX_LENGTH}文字を超えています。")


def post_to_twitter(tweet_content, token):
    result = post_json("api.x.com", "/2/tweets", token, {"text": tweet_content}, 201)
    data = result.get("data")
    tweet_id = data.get("id") if isinstance(data, dict) else None
    if not isinstance(tweet_id, str) or not tweet_id.strip():
        raise RuntimeError("X の応答に投稿 ID がありません。再実行する前に投稿履歴を確認してください。")
    return tweet_id


def lambda_handler(event, context):
    if not isinstance(event, dict):
        raise ValueError("イベントには JSON オブジェクトを指定してください。")
    dry_run = event.get("dry_run", False)
    if not isinstance(dry_run, bool):
        raise ValueError("dry_run には JSON の true または false を指定してください。")
    topic = event.get("topic", DEFAULT_TOPIC)
    if not isinstance(topic, str) or not topic.strip():
        raise ValueError("topic にはテーマを指定してください。")

    token = None if dry_run else required_setting("TWITTER_BEARER_TOKEN")
    text = generate_tweet_content(topic.strip())
    if dry_run:
        return {"statusCode": 200, "body": text}
    tweet_id = post_to_twitter(text, token)
    return {"statusCode": 200, "body": "Successfully posted to Twitter!", "tweet_id": tweet_id}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="X 向けの投稿案を生成してプレビューします。")
    parser.add_argument("--topic", default=DEFAULT_TOPIC, help="投稿のテーマ")
    args = parser.parse_args()
    try:
        preview = lambda_handler({"dry_run": True, "topic": args.topic}, None)
    except (ValueError, RuntimeError) as error:
        parser.exit(1, f"{error}\n")
    print(preview["body"])

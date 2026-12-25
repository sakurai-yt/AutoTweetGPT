import importlib
import json
import os
import unittest
from unittest.mock import Mock, patch


app = importlib.import_module("lambda-function")


def response(payload, status=200):
    reply = Mock(status=status)
    reply.read.return_value = json.dumps(payload).encode("utf-8")
    return reply


def completion(text, finish_reason="stop", refusal=None):
    return response({
        "choices": [{
            "finish_reason": finish_reason,
            "message": {"content": text, "refusal": refusal},
        }],
    })


class AutoTweetTests(unittest.TestCase):
    def setUp(self):
        settings = patch.dict(os.environ, {"OPENAI_API_KEY": "test-openai"}, clear=True)
        settings.start()
        self.addCleanup(settings.stop)
        connection = patch.object(app, "HTTPSConnection", autospec=True)
        self.connect = connection.start()
        self.addCleanup(connection.stop)
        self.http = self.connect.return_value

    def request_body(self, index):
        return json.loads(self.http.request.call_args_list[index].kwargs["body"])

    def test_preview_uses_topic_and_model_without_x_credentials(self):
        os.environ["OPENAI_MODEL"] = "test-model"
        self.http.getresponse.return_value = completion("  写真を整理する。\n")
        result = app.lambda_handler({"dry_run": True, "topic": " 写真の整理 "}, None)
        self.assertEqual(result, {"statusCode": 200, "body": "写真を整理する。"})
        self.connect.assert_called_once_with("api.openai.com", timeout=30)
        payload = self.request_body(0)
        self.assertEqual(payload["model"], "test-model")
        self.assertEqual(payload["messages"][-1]["content"], "写真の整理")

    def test_default_event_publishes_once_and_returns_post_id(self):
        os.environ["TWITTER_BEARER_TOKEN"] = "test-x"
        draft = "字" * 130
        self.http.getresponse.side_effect = [completion(draft), response({"data": {"id": "123"}}, 201)]
        result = app.lambda_handler({}, None)
        self.assertEqual(result["tweet_id"], "123")
        self.assertEqual(result["statusCode"], 200)
        self.assertEqual(self.http.request.call_count, 2)
        self.assertEqual(self.request_body(0)["messages"][-1]["content"], app.DEFAULT_TOPIC)
        self.assertEqual(self.request_body(1), {"text": draft})
        request = self.http.request.call_args_list[1]
        self.assertEqual(request.args, ("POST", "/2/tweets"))
        self.assertEqual(request.kwargs["headers"]["Authorization"], "Bearer test-x")

    def test_rewrites_long_draft_before_publishing(self):
        os.environ["TWITTER_BEARER_TOKEN"] = "test-x"
        long_draft = "あ" * 131
        self.http.getresponse.side_effect = [
            completion(long_draft), completion("短い文。"), response({"data": {"id": "123"}}, 201),
        ]
        app.lambda_handler({}, None)
        self.assertEqual(self.request_body(1)["messages"][-2]["content"], long_draft)
        self.assertEqual(self.request_body(2), {"text": "短い文。"})

    def test_stops_after_one_unsuccessful_rewrite(self):
        os.environ["TWITTER_BEARER_TOKEN"] = "test-x"
        self.http.getresponse.return_value = completion("あ" * 131)
        with self.assertRaisesRegex(RuntimeError, "130文字"):
            app.lambda_handler({}, None)
        self.assertEqual([c.args[0] for c in self.connect.call_args_list], ["api.openai.com"] * 2)

    def test_rejects_incomplete_or_missing_model_output_before_posting(self):
        os.environ["TWITTER_BEARER_TOKEN"] = "test-x"
        for reply in (completion("   "), completion("途中", "length"), completion(None, refusal="no"),
                      response({"choices": []}), response({}, 429)):
            with self.subTest(reply=reply):
                self.connect.reset_mock()
                self.http.getresponse.return_value = reply
                with self.assertRaises(RuntimeError):
                    app.lambda_handler({}, None)
                self.connect.assert_called_once_with("api.openai.com", timeout=30)

    def test_invalid_event_or_missing_keys_stop_before_api_call(self):
        for event in (None, {"dry_run": "true"}, {"dry_run": 1}, {"dry_run": True, "topic": " "}, {}):
            with self.subTest(event=event), self.assertRaises(ValueError):
                app.lambda_handler(event, None)
        del os.environ["OPENAI_API_KEY"]
        with self.assertRaisesRegex(ValueError, "OPENAI_API_KEY"):
            app.lambda_handler({"dry_run": True}, None)
        self.connect.assert_not_called()

    def test_failed_or_unconfirmed_posts_raise_without_resending(self):
        os.environ["TWITTER_BEARER_TOKEN"] = "test-x"
        for reply, expected in [
            (response({"detail": "private"}, 403), "HTTP 403"),
            (response({"data": {}}, 201), "投稿 ID"),
            (TimeoutError(), "通信"),
        ]:
            with self.subTest(expected=expected):
                self.connect.reset_mock()
                self.http.getresponse.side_effect = [completion("本文"), reply]
                with self.assertRaisesRegex(RuntimeError, expected) as error:
                    app.lambda_handler({}, None)
                self.assertNotIn("private", str(error.exception))
                self.assertEqual(self.connect.call_count, 2)
                self.assertEqual(self.http.close.call_count, 2)

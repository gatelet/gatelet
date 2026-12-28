"""AI orchestration. No test calls a real provider: a small local server plays them."""
import contextlib
import importlib.util
import io
import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from gatelet import App, ai, cli

PROMPTS = '''
_shared = {"not": 1}
TONE = "Be kind."
support = {
    "understand": "What is wanted? " + TONE,
    "answer": {"prompt": "Answer as {json}.", "provider": "deepseek", "model": "big"},
}
'''
SETTINGS = {
    "ANTHROPIC_API_KEY": "key-c", "OPENAI_API_KEY": "key-o", "DEEPSEEK_API_KEY": "key-d",
}


def installed(*modules):
    return all(importlib.util.find_spec(name) for name in modules)


class ProjectTests(unittest.TestCase):
    """Runs each test in an empty folder, with only the settings of the test."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(folder.name)
        environment = mock.patch.dict(os.environ)
        environment.start()
        self.addCleanup(environment.stop)
        for name in list(os.environ):
            if name.startswith(("AI_", "ANTHROPIC_", "CLAUDE_", "OPENAI_", "DEEPSEEK_", "LANG")):
                del os.environ[name]
        os.environ.update(SETTINGS)
        self.write(PROMPTS)

    def write(self, text):
        Path("prompt.py").write_text(text, encoding="utf-8")


class PromptFileTests(ProjectTests):
    def fails(self, words, name="support"):
        with self.assertRaisesRegex(ai.AIError, words):
            ai.run(name, "Hi")

    def test_a_new_orchestration_is_found_without_a_restart(self):
        self.assertEqual(list(ai.orchestrations()), ["support"])
        self.write(PROMPTS + 'poem = {"write": "Write a poem"}\n')
        with mock.patch("gatelet.ai.ask", return_value="A poem") as ask:
            self.assertEqual(ai.run("poem", "Rain"),
                             {"answer": "A poem", "levels": {"write": "A poem"}})
        self.assertEqual(ask.call_args[0][:2], ({"prompt": "Write a poem"}, "Rain"))

    def test_each_level_reads_the_earlier_answers(self):
        with mock.patch("gatelet.ai.ask", side_effect=["wants help", "Done"]) as ask:
            reply = ai.run("support", "Help me")
        self.assertEqual(reply["levels"], {"understand": "wants help", "answer": "Done"})
        self.assertEqual(reply["answer"], "Done")
        second = ask.call_args_list[1][0]
        self.assertEqual(second[0]["prompt"], "Answer as {json}.")  # no visitor text in it
        self.assertIn("Help me", second[1])
        self.assertIn('<level name="understand">\nwants help', second[1])

    def test_mistakes_are_explained(self):
        for text, words in (
            ("support = {", "prompt.py line 1"),
            ("support = {'a': x}", "NameError"),
            ("support = {}", "no levels"),
            ("support = {'a': ''}", "prompt is empty"),
            ("support = {'a': 5}", 'write "level name"'),
            ("support = {'a': {'prompt': 'x', 'modle': 'y'}}", "unknown setting modle"),
            ("support = {'a': {'prompt': 'x', 'model': None}}", "must be text"),
        ):
            self.write(text)
            self.fails(words)
        self.write(PROMPTS)
        self.fails("It has: support", name="other")
        Path("prompt.py").unlink()
        self.fails("gatelet add ai")

    def test_settings_are_explained(self):
        for name, value, words in (
            ("ANTHROPIC_API_KEY", "", "Set ANTHROPIC_API_KEY"),
            ("AI_PROVIDER", "groq", "GROQ_BASE_URL and GROQ_MODEL"),
            ("AI_PROVIDER", "../x", "not valid"),
            ("AI_ENGINE", "other", "gatelet, langchain, langgraph"),
            ("AI_TIMEOUT", "soon", "AI_TIMEOUT in .env"),
        ):
            with self.subTest(name), mock.patch.dict(os.environ, {name: value}):
                self.fails(words)

    def test_level_wins_over_env(self):
        os.environ.update(AI_PROVIDER="openai", OPENAI_MODEL="small", DEEPSEEK_MODEL="other")
        levels = ai.orchestrations()["support"]
        self.assertEqual(ai.settings_for(levels["understand"])[:3], ("openai", "small", "key-o"))
        self.assertEqual(ai.settings_for(levels["answer"])[:3], ("deepseek", "big", "key-d"))

    def test_missing_package_shows_the_command(self):
        with mock.patch("importlib.import_module", side_effect=ImportError):
            ai.claude_client.cache_clear()
            self.fails(r"gatelet\[claude\]")
            os.environ["AI_ENGINE"] = "langgraph"
            self.fails(r"gatelet\[langgraph\]")

    def test_add_ai_makes_a_working_api(self):
        Path("prompt.py").unlink()
        with contextlib.redirect_stdout(io.StringIO()):
            cli.main(["new", "."])
            Path("prompt.py").write_text(PROMPTS)  # your own file is kept
            cli.main(["add", "ai"])
        self.assertEqual(Path("prompt.py").read_text(), PROMPTS)
        self.assertRegex(Path(".env").read_text(), "(?m)^ANTHROPIC_API_KEY=$")
        self.assertIn('app.post("/ai/{name}")(ai_controller.run)',
                      Path("app/routes.py").read_text())
        with self.assertRaisesRegex(SystemExit, "already exist"):
            cli.main(["add", "ai"])

        spec = importlib.util.spec_from_file_location("c", "app/controllers/ai_controller.py")
        controller = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(controller)
        self.assertEqual(controller.index(), {"support": ["understand", "answer"]})
        app = App()
        app.post("/ai/{name}")(controller.run)
        with mock.patch("gatelet.ai.ask", return_value="Yes"):
            status, reply = self.post(app, "/ai/support")
            self.assertEqual((status, reply["answer"]), (200, "Yes"))
            self.assertIn("There is no 'x'", self.post(app, "/ai/x")[1]["error"])

    def post(self, app, path):
        import asyncio
        body, kind = b'{"text": "Hi"}', {"content-type": "application/json"}
        status, _, reply = asyncio.run(app.respond("POST", path, "", kind, body))
        return status, json.loads(reply)

    def test_the_starter_prompts_are_valid(self):
        from gatelet.scaffold import AI_FILES
        self.write(AI_FILES["prompt.py"])
        self.assertEqual(list(ai.orchestrations()), ["assistant", "summary"])


class FakeProvider(BaseHTTPRequestHandler):
    """Answers in the shape of each provider, and remembers what it was sent."""

    def do_POST(self):
        sent = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.calls.append((self.path, sent, dict(self.headers.items())))
        text, stop = self.server.reply
        path = self.path.split("?")[0]
        if self.server.status != 200:
            reply = {"error": {"message": "private detail", "type": "error"}}
        elif path.endswith("/messages"):
            reply = {"id": "m", "type": "message", "role": "assistant", "model": sent["model"],
                     "content": [{"type": "thinking", "thinking": "", "signature": "s"},
                                 {"type": "text", "text": text}],
                     "stop_reason": stop or "end_turn", "stop_sequence": None,
                     "usage": {"input_tokens": 1, "output_tokens": 1}}
        elif path.endswith("/responses"):
            part = {"type": "output_text", "text": text, "annotations": []}
            reply = {"id": "r", "object": "response", "created_at": 1, "model": sent["model"],
                     "status": "incomplete" if stop else "completed", "error": None,
                     "incomplete_details": {"reason": stop} if stop else None,
                     "output": [{"id": "o", "type": "message", "role": "assistant",
                                 "status": "completed", "content": [part]}],
                     "parallel_tool_calls": True, "tool_choice": "auto", "tools": []}
        else:
            message = {"role": "assistant", "content": text}
            reply = {"id": "c", "object": "chat.completion", "created": 1,
                     "model": sent["model"],
                     "choices": [{"index": 0, "message": message,
                                  "finish_reason": stop or "stop"}],
                     "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}
        data = json.dumps(reply).encode()
        self.send_response(self.server.status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class ProviderTests(ProjectTests):
    def setUp(self):
        super().setUp()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeProvider)
        self.server.calls, self.server.reply, self.server.status = [], ("Fine", None), 200
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        address = f"http://127.0.0.1:{self.server.server_port}"
        os.environ.update(
            CLAUDE_BASE_URL=address, OPENAI_BASE_URL=address, DEEPSEEK_BASE_URL=address,
            LOCAL_BASE_URL=address, LOCAL_MODEL="llama", LANGSMITH_TRACING="false",
            NO_PROXY="127.0.0.1",
        )
        self.write('one = {"a": "Be brief"}\n' + "".join(
            f'all_{i} = {{"a/b: 1": {{"prompt": "P1", "provider": "{first}"}},'
            f'"c": {{"prompt": "P2", "provider": "{second}"}}}}\n'
            for i, (first, second) in enumerate((("claude", "openai"), ("deepseek", "local")))
        ))

    def check_providers(self):
        for name in ("all_0", "all_1"):
            reply = ai.run(name, "Hello")
            self.assertEqual(reply, {"answer": "Fine", "levels": {"a/b: 1": "Fine", "c": "Fine"}})
        models = [sent["model"] for _, sent, _ in self.server.calls]
        self.assertEqual(models, ["claude-opus-5-6", "gpt-6.2-sol", "deepseek-flash", "llama"])
        for _, sent, _ in self.server.calls:
            self.assertIn("Hello", json.dumps(sent))
            self.assertRegex(json.dumps(sent), "P1|P2")
            self.assertIn(16000, sent.values())  # AI_MAX_TOKENS reached the provider

    @unittest.skipUnless(installed("anthropic", "openai"), "needs gatelet[claude,openai]")
    def test_gatelet_engine(self):
        self.check_providers()
        path, sent, headers = self.server.calls[0]
        self.assertEqual((sent["system"], sent["fallbacks"]), ("P1", "default"))
        self.assertIn("server-side-fallback", headers["anthropic-beta"])

    @unittest.skipUnless(installed("langchain", "langchain_deepseek"), "needs gatelet[langchain]")
    def test_langchain_engine(self):
        os.environ["AI_ENGINE"] = "langchain"
        self.check_providers()

    @unittest.skipUnless(installed("langgraph", "langchain"), "needs gatelet[langgraph]")
    def test_langgraph_engine(self):
        os.environ["AI_ENGINE"] = "langgraph"
        self.check_providers()
        levels = ", ".join(f'"level {i}": "P"' for i in range(40))
        self.write(f"many = {{{levels}}}")
        self.assertEqual(len(ai.run("many", "Hello")["levels"]), 40)

    @unittest.skipUnless(installed("anthropic", "openai"), "needs gatelet[claude,openai]")
    def test_answers_that_went_wrong(self):
        engines = ["gatelet"] + ["langchain"] * installed("langchain", "langchain_deepseek")
        for engine in engines:
            os.environ["AI_ENGINE"] = engine
            for provider, refusal, limit in (
                ("claude", "refusal", "max_tokens"),
                ("openai", "content_filter", "max_output_tokens"),
                ("deepseek", "content_filter", "length"),
            ):
                os.environ["AI_PROVIDER"] = provider
                with self.subTest(engine=engine, provider=provider):
                    self.server.status = 200
                    self.server.reply = ("", refusal)
                    with self.assertRaisesRegex(ai.AIError, "declined"):
                        ai.run("one", "Hello")
                    self.server.reply = ("", limit)
                    with self.assertRaisesRegex(ai.AIError, "AI_MAX_TOKENS"):
                        ai.run("one", "Hello")
                    self.server.reply = ("Half", limit)
                    with self.assertLogs("gatelet", "WARNING"):
                        self.assertEqual(ai.run("one", "Hello")["answer"], "Half")
                    self.server.status = 401
                    with self.assertLogs("gatelet", "ERROR"):
                        with self.assertRaises(ai.AIError) as caught:
                            ai.run("one", "Hello")
                    self.assertEqual(str(caught.exception),
                                     f"{provider} did not answer: the API key is wrong")


if __name__ == "__main__":
    unittest.main()

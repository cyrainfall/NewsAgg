# -*- coding: utf-8 -*-
"""21:00 入口的环境自举：让「只跑一条命令」真的成立。

## 这个测试存在的理由

2026-11-09 的 21:00 任务连着挂了两轮，原因都不是内容：

1. `publish_daily.py` 自己不读 `.env` → `NEWSAGG_PUBLISH_BACKEND` 缺失 →
   回落 api 后端 → 读不到 Chrome cookie → `login_lost`，还把熔断踢了起来。
2. `TEMP` 是 MSYS 风格 `/c/Users/...` → Node 的 `mkdtemp` ENOENT →
   被归类成 `login_lost`。一次纯路径问题，被读成一次登录失效。
3. `.env` 只设了 `NEWSAGG_COOKIE_INJECT=1` 却没设 `NEWSAGG_COOKIE_FILE`；
   而 `browser.js:88` 要求两者同时存在才注入 —— 于是「注入了 cookie」是假象。

三件都属于「配置没到齐」，不是判据问题。修法是入口自己补齐，判据一个不动。

跑法：python -m unittest tests.test_env_bootstrap -v
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / ".agents" / "skills" / "newsagg-publish" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import publish_daily  # noqa: E402


def _repo(td: str, env_text: str | None = None) -> Path:
    repo = Path(td)
    (repo / ".newsagg").mkdir(parents=True, exist_ok=True)
    if env_text is not None:
        (repo / ".env").write_text(env_text, encoding="utf-8")
    return repo


class EnvBootstrapTest(unittest.TestCase):

    def test_dotenv_fills_missing_keys_only(self) -> None:
        """.env 补缺，但不覆盖调度器已经显式设置的值。"""
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(td, "NEWSAGG_PUBLISH_BACKEND=browser\nNEWSAGG_HOT_BASE=http://127.0.0.1:6688\n")
            env = {"NEWSAGG_HOT_BASE": "http://already-set", **self._tmp()}
            got = publish_daily.bootstrap_env(repo, env)
            self.assertEqual(env["NEWSAGG_PUBLISH_BACKEND"], "browser")
            self.assertEqual(env["NEWSAGG_HOT_BASE"], "http://already-set")
            self.assertEqual(got["dotenv_keys"], 1)

    def test_dotenv_ignores_comments_blanks_and_quotes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(td, "# 注释\n\nA=\"quoted\"\nB='single'\nNOEQUALS\n")
            env = dict(self._tmp())
            publish_daily.bootstrap_env(repo, env)
            self.assertEqual(env["A"], "quoted")
            self.assertEqual(env["B"], "single")
            self.assertNotIn("NOEQUALS", env)

    def test_msys_temp_is_normalized_to_repo_buildtmp(self) -> None:
        """`/c/Users/...` 这种 MSYS 路径 Node 不认 → 必须换成本地 buildtmp。"""
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(td)
            env = {"TEMP": "/c/Users/cyx/AppData/Local/Temp",
                   "TMP": "/c/Users/cyx/AppData/Local/Temp"}
            got = publish_daily.bootstrap_env(repo, env)
            self.assertEqual(Path(env["TMP"]), repo / "buildtmp")
            self.assertEqual(env["TEMP"], env["TMP"])
            self.assertTrue((repo / "buildtmp").is_dir())
            self.assertTrue(any("TEMP/TMP" in n for n in got["notes"]))

    def test_valid_windows_temp_is_left_alone(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(td)
            env = {"TEMP": tempfile.gettempdir(), "TMP": tempfile.gettempdir()}
            got = publish_daily.bootstrap_env(repo, env)
            self.assertEqual(env["TMP"], tempfile.gettempdir())
            self.assertEqual(got["notes"], [])

    def test_cookie_file_defaults_when_only_inject_is_set(self) -> None:
        """`.env` 只有 INJECT=1 时补出 FILE —— 否则「注入了 cookie」是假象。"""
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(td, "NEWSAGG_COOKIE_INJECT=1\n")
            jar = repo / ".newsagg" / "toutiao-cookies.json"
            jar.write_text('{"cookies": []}', encoding="utf-8")
            env = dict(self._tmp())
            got = publish_daily.bootstrap_env(repo, env)
            self.assertEqual(Path(env["NEWSAGG_COOKIE_FILE"]), jar)
            self.assertTrue(any("NEWSAGG_COOKIE_FILE" in n for n in got["notes"]))

    def test_relative_cookie_file_resolves_against_repo(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(td, "NEWSAGG_COOKIE_INJECT=1\n"
                             "NEWSAGG_COOKIE_FILE=.newsagg/toutiao-cookies.json\n")
            jar = repo / ".newsagg" / "toutiao-cookies.json"
            jar.write_text('{"cookies": []}', encoding="utf-8")
            env = dict(self._tmp())
            got = publish_daily.bootstrap_env(repo, env)
            self.assertEqual(env["NEWSAGG_COOKIE_FILE"], ".newsagg/toutiao-cookies.json")
            self.assertEqual(got["notes"], [])

    def test_missing_dotenv_is_not_fatal(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _repo(td)
            got = publish_daily.bootstrap_env(repo, dict(self._tmp()))
            self.assertEqual(got["dotenv_keys"], 0)
            self.assertTrue(got["tmp"])

    @staticmethod
    def _tmp() -> dict:
        return {"TEMP": tempfile.gettempdir(), "TMP": tempfile.gettempdir()}


if __name__ == "__main__":
    unittest.main()

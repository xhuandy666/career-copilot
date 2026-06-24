from __future__ import annotations

import unittest

from career_agent.taste import normalize_taste


class TasteTests(unittest.TestCase):
    def test_taste_normalizes_prefer_and_avoid_tags(self) -> None:
        taste = normalize_taste("Python + LangGraph + Tool Use，不想多卡训练和纯前端")
        self.assertIn("python", taste["prefer_tags"])
        self.assertIn("langgraph", taste["prefer_tags"])
        self.assertIn("tool-use", taste["prefer_tags"])
        self.assertIn("multi-gpu", taste["avoid_tags"])
        self.assertIn("pure-frontend", taste["avoid_tags"])


if __name__ == "__main__":
    unittest.main()

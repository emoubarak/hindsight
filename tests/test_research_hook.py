"""research_hook: query extraction per tool, and silence when the endpoint is off."""
import io, json, os, subprocess, sys, unittest

HOOKS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "hooks")
sys.path.insert(0, HOOKS)
import research_hook as R  # noqa: E402


class QueryOf(unittest.TestCase):
    def test_web_search_uses_query_and_docs(self):
        q, kinds = R.query_of("WebSearch", {"query": "instagram graph api limits"})
        self.assertEqual(q, "instagram graph api limits")
        self.assertIn("doc", kinds)

    def test_agent_leaves_docs_out(self):
        q, kinds = R.query_of("Agent", {"description": "Reddit SEO", "prompt": "find a niche " * 200})
        self.assertTrue(q.startswith("Reddit SEO. find a niche"))
        self.assertLessEqual(len(q), 620)
        self.assertNotIn("doc", kinds)

    def test_firecrawl_agent_prompt(self):
        q, _ = R.query_of("mcp__claude_ai_Firecrawl__firecrawl_agent", {"prompt": "list competitors"})
        self.assertEqual(q, "list competitors")


class FailsOpen(unittest.TestCase):
    def run_hook(self, payload, **env):
        e = {k: v for k, v in os.environ.items() if not k.startswith("HINDSIGHT_")}
        e.update(env)
        return subprocess.run([sys.executable, os.path.join(HOOKS, "research_hook.py")], input=json.dumps(payload),
                              capture_output=True, text=True, env=e, timeout=20)

    def test_no_endpoint_is_silent(self):
        r = self.run_hook({"tool_name": "WebSearch", "tool_input": {"query": "some long enough query here"}})
        self.assertEqual(r.stdout, "")
        self.assertEqual(r.returncode, 0)

    def test_turned_off(self):
        r = self.run_hook({"tool_name": "WebSearch", "tool_input": {"query": "some long enough query"}},
                          HINDSIGHT_RESEARCH="0", HINDSIGHT_EMBED_URL="http://127.0.0.1:9/v1/embeddings")
        self.assertEqual(r.stdout, "")

    def test_bad_input_is_silent(self):
        r = subprocess.run([sys.executable, os.path.join(HOOKS, "research_hook.py")], input="not json",
                           capture_output=True, text=True, timeout=20)
        self.assertEqual((r.stdout, r.returncode), ("", 0))


if __name__ == "__main__":
    unittest.main()

import tempfile
import unittest
from pathlib import Path

from core.memory_store import MemoryStore


class MemoryRecallTests(unittest.TestCase):
    def test_natural_language_recall_uses_terms_and_tags(self):
        with tempfile.TemporaryDirectory() as directory:
            store = MemoryStore(str(Path(directory) / "memory.db"))
            preferred = store.remember(
                "The preferred editor is VS Code",
                category="preference",
                tags=["editor", "development"],
                importance=0.8,
            )
            store.remember("The weather was sunny", category="general")
            matches = store.recall("What editor do I prefer for development?")
            self.assertEqual(matches[0]["id"], preferred)

    def test_conversational_singular_plural_terms_match(self):
        with tempfile.TemporaryDirectory() as directory:
            store = MemoryStore(str(Path(directory) / "memory.db"))
            memory_id = store.remember("Alice likes hiking in the mountains", tags=["alice", "hiking"])
            self.assertEqual(store.recall("What does Alice like to do?")[0]["id"], memory_id)

    def test_forget_and_durable_readback(self):
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "memory.db")
            first = MemoryStore(path)
            memory_id = first.record_turn("user", "I prefer concise answers", session_id="session-1")
            self.assertEqual(first.recall("What answers do I prefer?")[0]["id"], memory_id)
            second = MemoryStore(path)
            self.assertEqual(second.recall("concise answers")[0]["id"], memory_id)
            self.assertTrue(second.forget(memory_id))
            self.assertEqual(second.recall("concise answers"), [])

    def test_category_and_limit_are_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            store = MemoryStore(str(Path(directory) / "memory.db"))
            store.remember("alpha project note", category="project", importance=0.4)
            store.remember("alpha personal note", category="personal", importance=1.0)
            results = store.recall("alpha", category="project", limit=1)
            self.assertEqual(len(results), 1)
            self.assertEqual(results[0]["category"], "project")


if __name__ == "__main__":
    unittest.main()

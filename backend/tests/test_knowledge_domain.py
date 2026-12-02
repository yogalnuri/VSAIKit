import unittest

from app.domain.knowledge import split_document


class KnowledgeDomainTests(unittest.TestCase):
    def test_overlap_and_exact_boundary(self):
        self.assertEqual(split_document("source", "abcdefghij", 4, 1), ["abcd", "defg", "ghij"])
        self.assertEqual(split_document("source", "abcd", 4, 1), ["abcd"])

    def test_invalid_input_is_rejected(self):
        for source, content, size, overlap in [
            (" ", "text", 4, 1),
            ("x" * 256, "text", 4, 1),
            ("source", " ", 4, 1),
            ("source", "text", 0, 0),
            ("source", "text", 4, -1),
            ("source", "text", 4, 4),
        ]:
            with self.subTest(source=source, size=size, overlap=overlap):
                with self.assertRaises(ValueError):
                    split_document(source, content, size, overlap)

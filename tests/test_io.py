from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from career_agent.io import (
    InputReadError,
    extract_resume_text,
    read_json_or_text,
    read_text_or_literal,
)
from tests.fixtures import _write_minimal_docx


class IoTests(unittest.TestCase):
    def test_resume_extracts_markdown_pdf_and_docx(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            md = root / "resume.md"
            md.write_text("Python LangGraph Agent 项目", encoding="utf-8")
            text, source = extract_resume_text(str(md), "default")
            self.assertIn("LangGraph", text)
            self.assertEqual(source, str(md))

            pdf = root / "resume.pdf"
            pdf.write_bytes(
                b"%PDF-1.4\n1 0 obj <<>> endobj\n"
                b"stream\nBT /F1 12 Tf 72 720 Td (PDF Candidate Python Agent) Tj ET\nendstream\n%%EOF"
            )
            text, source = extract_resume_text(str(pdf), "default")
            self.assertIn("PDF Candidate", text)
            self.assertEqual(source, str(pdf))

            docx = root / "resume.docx"
            _write_minimal_docx(docx, "DOCX Candidate Python LangGraph")
            text, source = extract_resume_text(str(docx), "default")
            self.assertIn("DOCX Candidate", text)
            self.assertEqual(source, str(docx))

    def test_missing_path_like_inputs_are_rejected_instead_of_treated_as_literal(self) -> None:
        with self.assertRaises(InputReadError):
            read_text_or_literal("missing-jd.txt", "default")
        with self.assertRaises(InputReadError):
            extract_resume_text("missing-resume.pdf", "default")

        text, source = read_text_or_literal("Python Agent literal JD", "default")
        self.assertEqual(text, "Python Agent literal JD")
        self.assertIsNone(source)

    def test_sensitive_resume_files_and_symlinks_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env_file = root / ".env"
            env_file.write_text("OPENAI_API_KEY=secret", encoding="utf-8")
            symlink = root / "resume.md"
            symlink.symlink_to(env_file)

            with self.assertRaises(InputReadError):
                extract_resume_text(str(env_file), "default")
            with self.assertRaises(InputReadError):
                extract_resume_text(str(symlink), "default")

    def test_taste_file_reads_use_input_file_guards(self) -> None:
        self.assertEqual(
            read_json_or_text("Python + LangGraph/LangChain + Agent 工程闭环"),
            "Python + LangGraph/LangChain + Agent 工程闭环",
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            taste = root / "taste.json"
            taste.write_text('{"prefer_tags": ["Python"]}', encoding="utf-8")
            self.assertEqual(read_json_or_text(str(taste)), {"prefer_tags": ["Python"]})

            env_file = root / ".env"
            env_file.write_text("OPENAI_API_KEY=secret", encoding="utf-8")
            symlink = root / "taste.txt"
            symlink.symlink_to(env_file)
            large = root / "large-taste.txt"
            large.write_bytes(b"x" * (5 * 1024 * 1024 + 1))

            with self.assertRaises(InputReadError):
                read_json_or_text(str(env_file))
            with self.assertRaises(InputReadError):
                read_json_or_text(str(symlink))
            with self.assertRaises(InputReadError):
                read_json_or_text(str(large))


if __name__ == "__main__":
    unittest.main()

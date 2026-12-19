#!/usr/bin/env python3
"""
Code chunking utilities for AllSeeingEye.
"""

import re
from typing import List

class CodeChunker:
    """Splits code into meaningful, overlapping chunks."""

    def __init__(self, chunk_size=1024, overlap=100):
        self.chunk_size = chunk_size
        self.overlap = overlap

    def chunk(self, code: str, language: str) -> List[str]:
        """
        Chunks the given code into smaller pieces.

        Args:
            code (str): The code to chunk.
            language (str): The language of the code.

        Returns:
            List[str]: A list of code chunks.
        """
        if language == "python":
            return self._chunk_python(code)
        else:
            return self._chunk_generic(code)

    # A top-level def/class (including async def) starts a new piece. The
    # lookahead keeps every character, so "".join(chunks) == code.
    _PY_TOP_LEVEL = re.compile(r"(?=^(?:async[ \t]+def|def|class)\b)", re.MULTILINE)

    def _chunk_python(self, code: str) -> List[str]:
        """Chunks Python code at top-level definitions, keeping module-level code.

        Pieces (the module preamble, then each top-level def/class with whatever
        follows it) are packed into chunks of up to chunk_size characters. A
        piece longer than chunk_size becomes a chunk of its own.
        """
        pieces = [piece for piece in self._PY_TOP_LEVEL.split(code) if piece]
        chunks: List[str] = []
        current = ""
        for piece in pieces:
            if current and len(current) + len(piece) > self.chunk_size:
                chunks.append(current)
                current = ""
            current += piece
        if current:
            chunks.append(current)
        return chunks

    def _chunk_generic(self, code: str) -> List[str]:
        """Chunks generic code by line."""
        chunks = []
        lines = code.splitlines()

        step = max(1, self.chunk_size - self.overlap)
        start = 0
        while start < len(lines):
            end = start + self.chunk_size
            chunks.append("\n".join(lines[start:end]))
            if end >= len(lines):
                break  # the last window already reaches the end
            start += step

        return chunks

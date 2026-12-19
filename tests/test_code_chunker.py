from src.llm.code_chunker import CodeChunker

CODE = '''"""Module doc."""
import os

CONSTANT = 3


def first():
    return os.getcwd()


async def second():
    return CONSTANT


class Third:
    def method(self):
        return 1


if __name__ == "__main__":
    first()
'''


def test_python_chunks_keep_every_character():
    for size in (10, 60, 200, 10_000):
        chunks = CodeChunker(chunk_size=size).chunk(CODE, "python")
        assert "".join(chunks) == CODE
        assert all(chunks)


def test_python_module_level_code_is_kept():
    chunks = CodeChunker(chunk_size=60).chunk(CODE, "python")
    assert chunks[0].startswith('"""Module doc."""\nimport os')
    assert any("async def second" in c for c in chunks)
    assert 'if __name__ == "__main__":' in chunks[-1]


def test_python_methods_stay_with_their_class():
    chunks = CodeChunker(chunk_size=10).chunk(CODE, "python")
    assert any(c.startswith("class Third:") and "def method" in c for c in chunks)


def test_generic_has_no_duplicate_tail_and_overlap_safe():
    text = "\n".join(str(i) for i in range(10))
    assert CodeChunker(chunk_size=20, overlap=5).chunk(text, "js") == [text]
    chunks = CodeChunker(chunk_size=4, overlap=1).chunk(text, "js")
    assert chunks[0] == "0\n1\n2\n3" and chunks[1].startswith("3")
    assert chunks[-1].endswith("9")
    # overlap >= chunk_size used to loop forever
    assert CodeChunker(chunk_size=2, overlap=5).chunk(text, "js")[-1].endswith("9")

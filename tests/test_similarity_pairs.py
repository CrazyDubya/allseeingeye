"""Pair scoring in CodeSimilarityAnalyzer: each pair scored once, same results."""
from pathlib import Path

from src.similarity.code_similarity import CodeSimilarityAnalyzer

SNIPPET = '''
def handler_{n}(request, config):
    items = load_items(request.path, config.limit)
    total = 0
    for item in items:
        if item.enabled and item.size > config.minimum:
            total += item.size * config.factor
        else:
            skipped.append(item.name)
    report = build_report(total, skipped, request.user)
    return render(report, template="summary.html", extra={n})
'''


def _codebase(tmp_path: Path) -> str:
    for f in range(4):
        body = "".join(SNIPPET.format(n=f * 10 + k) for k in range(3))
        (tmp_path / f"mod{f}.py").write_text(body)
    return str(tmp_path)


def _brute_force_pairs(analyzer):
    """The pair set the old implementation produced: every orientation that
    shares an n-gram, scored directly, kept when >= threshold."""
    pairs = {}
    for fragments in analyzer.similarity_index['ngram'].values():
        fragments = list(fragments)
        for i in range(len(fragments)):
            for j in range(i + 1, len(fragments)):
                a, b = fragments[i], fragments[j]
                if a.file_path == b.file_path and a.start_line <= b.end_line and a.end_line >= b.start_line:
                    continue
                if (a, b) in pairs:
                    continue
                t1 = set(analyzer._generate_ngrams(a.normalized_tokens, 3))
                t2 = set(analyzer._generate_ngrams(b.normalized_tokens, 3))
                union = len(t1 | t2)
                score = len(t1 & t2) / union if union else 0
                if score >= analyzer.SIMILARITY_THRESHOLD:
                    pairs[(a, b)] = score
    return pairs


def test_pairs_match_brute_force_and_each_pair_is_scored_once(tmp_path, monkeypatch):
    analyzer = CodeSimilarityAnalyzer(_codebase(tmp_path), min_clone_size=10)
    analyzer._find_code_files()
    analyzer._generate_fragments()
    analyzer._build_similarity_index()

    calls = []
    original = CodeSimilarityAnalyzer._calculate_similarity

    def counting(self, f1, f2):
        calls.append(tuple(sorted((f1.hash_value, f2.hash_value))))
        return original(self, f1, f2)

    monkeypatch.setattr(CodeSimilarityAnalyzer, "_calculate_similarity", counting)
    found = analyzer._find_similar_fragments()

    assert found, "expected near-duplicate pairs"
    assert len(calls) == len(set(calls))
    expected = _brute_force_pairs(analyzer)
    assert list(found) == list(expected)
    assert all(abs(found[k] - expected[k]) < 1e-12 for k in found)

import pytest

from app.knowledge.store import KnowledgeError, KnowledgeStore, chunk_pages, extract_pages
from conftest import FakeEmbedder

HANDBOOK = """Vacation policy

Employees get 23 paid vacation days per year. Unused days roll over.

Travel policy

Meals during business travel are reimbursed up to 60 dollars per day.

Security policy

Laptops must use full-disk encryption and auto-lock after 5 minutes."""


def test_chunking_respects_size_and_keeps_pages():
    text = "\n\n".join(f"Paragraph {i} " + "word " * 60 for i in range(10))
    chunks = chunk_pages([(3, text)], size=400, overlap=50)
    assert len(chunks) > 3
    assert all(p == 3 for p, _ in chunks)
    assert all(len(t) <= 400 + 50 + 2 for _, t in chunks)


def test_giant_paragraph_is_split():
    chunks = chunk_pages([(None, "x" * 2500)], size=1000, overlap=0)
    assert [len(t) for _, t in chunks] == [1000, 1000, 500]


def test_unsupported_type_rejected():
    with pytest.raises(KnowledgeError, match="Unsupported"):
        extract_pages("photo.exe", b"MZ")


def test_add_search_delete(kb):
    doc = kb.add_document("handbook.md", HANDBOOK.encode())
    assert doc["duplicate"] is False and doc["chunks"] >= 1
    assert kb.add_document("copy.md", HANDBOOK.encode())["duplicate"] is True  # same bytes
    kb.add_document("recipes.txt", b"Pancakes need flour, eggs and milk.\n\nWhisk the batter well.")

    hits = kb.search("how many vacation days per year", k=2)
    assert hits and hits[0].doc_name == "handbook.md" and "23" in hits[0].text
    assert kb.search("pancakes flour batter", k=1)[0].doc_name == "recipes.txt"

    assert kb.stats()["documents"] == 2
    assert kb.delete_document(doc["id"]) is True
    assert all(h.doc_name != "handbook.md" for h in kb.search("vacation days"))
    assert kb.delete_document(doc["id"]) is False


def test_search_empty_and_blank(kb):
    assert kb.search("anything") == []
    assert kb.search("   ") == []


def test_embedding_model_mismatch_refuses(tmp_path):
    path = tmp_path / "kb.sqlite"
    KnowledgeStore(path, FakeEmbedder()).add_document("a.txt", b"some text here")

    class Other(FakeEmbedder):
        name = "other-model"

    with pytest.raises(KnowledgeError, match="re-index"):
        KnowledgeStore(path, Other()).search("text")

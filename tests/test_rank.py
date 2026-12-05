import pytest

from jobpilot.models import Bullet, MasterResume
from jobpilot.resume.jd_extract import JDRequirements, extract_requirements
from jobpilot.resume.rank import rank_bullets, score_bullet
from jobpilot.resume.terms import canonical, terms_in_text


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("JS", "javascript"),
        ("Node.js", "nodejs"),
        ("NodeJS", "nodejs"),
        ("postgres", "postgresql"),
        ("REST APIs", "rest"),
        ("Machine Learning", "machine-learning"),
        ("  React.js ", "react"),
        ("CI/CD", "ci"),
        ("k8s", "kubernetes"),
    ],
)
def test_canonical(raw: str, expected: str) -> None:
    assert canonical(raw) == expected


def test_terms_in_text_finds_words_phrases_and_slash_parts() -> None:
    found = terms_in_text("Streamed events via WebSocket/SSE from a Node.js REST API backend")
    assert {"websocket", "sse", "nodejs", "rest"} <= found


def make_reqs(**kw: list[str]) -> JDRequirements:
    return JDRequirements(role="Intern", company="X", **kw)


def test_score_counts_tags_and_text_case_insensitively() -> None:
    bullet = Bullet(id="b", text="Built APIs in FastAPI with Postgres", tags=["Python"], priority=3)
    score, matched = score_bullet(
        bullet, make_reqs(must_have=["python", "PostgreSQL"], nice_to_have=["Go"])
    )
    assert matched == ["python", "PostgreSQL"]
    assert score == 6.0  # 2 must-haves x 3, priority 3 adds nothing


def test_weights_and_priority_bonus() -> None:
    bullet = Bullet(id="b", text="x", tags=["docker", "testing"], priority=1)
    score, _ = score_bullet(bullet, make_reqs(nice_to_have=["Docker"], keywords=["Testing"]))
    assert score == 1.5 + 1.0 + 0.5


def test_term_matched_once_even_if_listed_twice() -> None:
    bullet = Bullet(id="b", text="x", tags=["react"], priority=3)
    score, matched = score_bullet(bullet, make_reqs(must_have=["React"], keywords=["ReactJS"]))
    assert score == 3.0 and matched == ["React"]


def test_rank_puts_matching_bullets_first(master: MasterResume, reqs: JDRequirements) -> None:
    ranked = rank_bullets(master, reqs)
    assert ranked[0].bullet.id == "taskflow-1"  # React + Node.js + REST
    assert ranked[0].entry is not None and ranked[0].entry.id == "taskflow"
    assert len(ranked) == len(master.iter_bullets())
    scores = [r.score for r in ranked]
    assert scores == sorted(scores, reverse=True)


def test_extract_requirements_uses_fast_model(fake_llm, reqs: JDRequirements) -> None:
    llm = fake_llm({JDRequirements: reqs})
    assert extract_requirements("  We need React.  ", llm=llm) == reqs
    assert llm.calls[0]["fast"] is True
    assert "We need React." in llm.calls[0]["user"]


def test_extract_requirements_rejects_empty_jd(fake_llm) -> None:
    with pytest.raises(ValueError, match="empty"):
        extract_requirements("   ", llm=fake_llm({}))

import json
from functools import partial
from pathlib import Path

import pytest
from typer.testing import CliRunner

from jobpilot import cli
from jobpilot.models import MasterResume
from jobpilot.resume.jd_extract import JDRequirements
from jobpilot.resume.report import format_report, save
from jobpilot.resume.tailor import tailor
from jobpilot.resume.tailored import LLMBullet, LLMEntry, LLMTailoring
from jobpilot.resume.validator import check_rephrase, validate, watched_terms

TASKFLOW_1 = "Built a Kanban task manager with a React front end and a Node.js/Express REST API"


def llm_out(*entries: LLMEntry, achievements: list[str] | None = None, skills=None) -> LLMTailoring:
    return LLMTailoring(
        entries=list(entries), achievement_ids=achievements or [], skills=skills or []
    )


def entry(entry_id: str, *bullets: tuple[str, str]) -> LLMEntry:
    return LLMEntry(entry_id=entry_id, bullets=[LLMBullet(source_id=i, text=t) for i, t in bullets])


def bullets_by_id(result) -> dict[str, str]:
    return {b.source_id: b.text for es in result.entries.values() for e in es for b in e.bullets}


# --- The "never invent" guarantee -----------------------------------------


def test_invented_kubernetes_and_40_percent_are_removed(master, reqs) -> None:
    invented = "Built a React and Node.js task manager on Kubernetes, cutting load time by 40%"
    result = validate(llm_out(entry("taskflow", ("taskflow-1", invented))), master, reqs)
    assert bullets_by_id(result)["taskflow-1"] == TASKFLOW_1
    assert any("reverted 'taskflow-1'" in w for w in result.warnings)


@pytest.mark.parametrize(
    ("new_text", "reason"),
    [
        ("Built a Kanban task manager in React, deployed on Kubernetes", "kubernetes"),
        ("Built a Kanban task manager used by 40% of the class", "40"),
        ("Built a Kanban task manager with React and Docker", "docker"),
        ("Built a Kanban task manager with React for 500 users", "500"),
    ],
)
def test_each_kind_of_invention_is_caught(master, reqs, new_text: str, reason: str) -> None:
    source = master.bullet_by_id()["taskflow-1"]
    text, why = check_rephrase(source, new_text, watched_terms(master, reqs))
    assert text == TASKFLOW_1
    assert why is not None and reason in why


def test_honest_rephrase_is_kept(master, reqs) -> None:
    source = master.bullet_by_id()["taskflow-1"]
    new = "Built a Kanban task manager using React and a Node.js/Express REST API"
    assert check_rephrase(source, new, watched_terms(master, reqs)) == (new, None)


def test_numbers_already_in_source_are_allowed(master, reqs) -> None:
    source = master.bullet_by_id()["taskflow-3"]  # "Wrote 40 Jest tests ... GitHub Actions"
    new = "Wrote 40 Jest tests that GitHub Actions runs on every push"
    assert check_rephrase(source, new, watched_terms(master, reqs)) == (new, None)


def test_much_longer_rephrase_is_reverted(master, reqs) -> None:
    source = master.bullet_by_id()["taskflow-1"]
    text, why = check_rephrase(source, TASKFLOW_1 + " and" * 30, watched_terms(master, reqs))
    assert text == TASKFLOW_1 and "longer" in (why or "")


# --- Ids, caps and skills --------------------------------------------------


def test_unknown_and_misplaced_ids_are_dropped(master, reqs) -> None:
    out = llm_out(
        entry("ghost", ("ghost-1", "Made up")),
        entry("taskflow", ("smartsort-1", "Wrong entry"), ("nope", "Unknown"), ("taskflow-2", "x")),
        achievements=["ach-leetcode", "ach-fake"],
    )
    result = validate(out, master, reqs)
    assert list(bullets_by_id(result)) == ["taskflow-2"]
    assert [a.source_id for a in result.achievements] == ["ach-leetcode"]
    joined = "\n".join(result.warnings)
    for needle in ("'ghost'", "'smartsort-1'", "'nope'", "'ach-fake'"):
        assert needle in joined


def test_caps_on_bullets_and_entries(master, reqs) -> None:
    out = llm_out(
        entry("taskflow", *[(f"taskflow-{i}", "x") for i in range(1, 5)]),
        entry("taskflow", ("taskflow-1", "again")),
    )
    result = validate(out, master, reqs)
    assert len(result.entries["projects"]) == 1
    assert len(result.entries["projects"][0].bullets) == 3
    assert any("more than 3 bullets" in w for w in result.warnings)
    assert any("duplicate entry" in w for w in result.warnings)


def test_entries_land_in_their_own_section(master, reqs) -> None:
    out = llm_out(
        entry("campus-it", ("campus-it-1", "x")), entry("coding-club", ("coding-club-1", "y"))
    )
    result = validate(out, master, reqs)
    assert [e.id for e in result.entries["experience"]] == ["campus-it"]
    assert [e.id for e in result.entries["leadership"]] == ["coding-club"]


def test_skills_are_reordered_and_invented_ones_dropped(master, reqs) -> None:
    result = validate(llm_out(skills=["Node.js", "Kubernetes", "react"]), master, reqs)
    assert result.skills.frameworks[:2] == ["Node.js", "React"]
    assert sorted(result.skills.all()) == sorted(master.skills.all())  # nothing added or lost
    assert any("'Kubernetes'" in w for w in result.warnings)


# --- End to end with a fake LLM -------------------------------------------


def good_reply() -> LLMTailoring:
    return llm_out(
        entry(
            "taskflow",
            (
                "taskflow-1",
                "Built a Kanban task manager using React and a Node.js/Express REST API",
            ),
        ),
        entry("smartsort", ("smartsort-2", "Served the model through a FastAPI endpoint")),
        achievements=["ach-leetcode"],
        skills=["React", "Node.js"],
    )


def test_tailor_never_sends_contact_details(master, reqs, fake_llm) -> None:
    llm = fake_llm({LLMTailoring: good_reply()})
    result = tailor(master, reqs, llm=llm)
    prompt = llm.calls[0]["user"]
    for private in (master.basics.name, master.basics.email, master.basics.phone):
        assert private and private not in prompt
    assert "taskflow-1" in prompt
    assert llm.calls[0].get("fast") is None  # main model for tailoring
    assert result.basics == master.basics  # kept locally for rendering
    assert [p.id for p in result.projects] == ["taskflow", "smartsort"]


def test_save_and_report(master, reqs, fake_llm, tmp_path: Path) -> None:
    result = tailor(master, reqs, llm=fake_llm({LLMTailoring: good_reply()}))
    path = save(result, tmp_path)
    assert path == tmp_path / "acme-labs-software-engineering-intern" / "tailored.json"
    assert json.loads(path.read_text())["projects"][0]["id"] == "taskflow"
    report = format_report(result)
    assert "was: " + TASKFLOW_1 in report
    assert "= [smartsort-2]" not in report  # it was rephrased, so shown as a diff


def test_cli_tailor(
    master: MasterResume, reqs: JDRequirements, fake_llm, tmp_path, monkeypatch
) -> None:
    jd = tmp_path / "jd.txt"
    jd.write_text("We need React and Node.js.")
    monkeypatch.setattr(cli, "extract_requirements", lambda text: reqs)
    monkeypatch.setattr(cli, "tailor", partial(tailor, llm=fake_llm({LLMTailoring: good_reply()})))
    from tests.conftest import EXAMPLE

    result = CliRunner().invoke(
        cli.app,
        ["tailor", "--jd", str(jd), "--master", str(EXAMPLE), "--out", str(tmp_path / "out")],
    )
    assert result.exit_code == 0, result.output
    assert "Software Engineering Intern at Acme Labs" in result.output
    assert (tmp_path / "out" / "acme-labs-software-engineering-intern" / "tailored.json").is_file()


def test_cli_tailor_missing_jd(tmp_path: Path) -> None:
    result = CliRunner().invoke(cli.app, ["tailor", "--jd", str(tmp_path / "missing.txt")])
    assert result.exit_code == 1
    assert "not found" in result.output

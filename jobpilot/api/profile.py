"""The details an application form asks for, from your master resume (for the extension).

This stays on your machine: the API only listens on localhost, and nothing here is
ever sent to the LLM.
"""

from pydantic import BaseModel

from jobpilot.config import Settings
from jobpilot.models import Link, MasterResume


class Profile(BaseModel):
    first_name: str
    last_name: str
    full_name: str
    email: str
    phone: str | None
    location: str | None
    linkedin: str | None
    github: str | None
    website: str | None
    school: str | None
    degree: str | None
    graduation_year: int | None


def build_profile(master: MasterResume, settings: Settings) -> Profile:
    first, _, last = master.basics.name.strip().partition(" ")
    links = master.basics.links
    linkedin = _link(links, "linkedin.com")
    github = _link(links, "github.com")
    others = [
        _absolute(link.url) for link in links if _absolute(link.url) not in (linkedin, github)
    ]
    school = master.education[0] if master.education else None
    return Profile(
        first_name=first,
        last_name=last,
        full_name=master.basics.name,
        email=master.basics.email,
        phone=master.basics.phone,
        location=master.basics.location,
        linkedin=linkedin,
        github=github,
        website=others[0] if others else None,
        school=school.school if school else None,
        degree=school.degree if school else None,
        graduation_year=_grad_year(master) or settings.profile.grad_year,
    )


def _absolute(url: str) -> str:
    return url if url.startswith(("http://", "https://")) else f"https://{url}"


def _link(links: list[Link], host: str) -> str | None:
    for link in links:
        if host in link.url.lower() or host.split(".")[0] in link.label.lower():
            return _absolute(link.url)
    return None


def _grad_year(master: MasterResume) -> int | None:
    end = master.education[0].end if master.education else None
    if end is None or not str(end)[:4].isdigit():
        return None
    return int(str(end)[:4])

"""Find the stored job for an application page the browser extension is on.

A posting has several URLs: Greenhouse lists stripe.com/jobs/search?gh_jid=123 while the
form lives at job-boards.greenhouse.io/stripe/jobs/123; Lever and Ashby add /apply or
/application. All of them carry the same posting id, so match on that.
"""

import re

from sqlmodel import Session, col, select

from jobpilot.jobs.db import Job

_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)
_GH_JID = re.compile(r"[?&](?:gh_jid|token)=(\d+)")
_GH_PATH = re.compile(r"/jobs/(\d+)")


def posting_key(url: str) -> str | None:
    """The posting id inside a job or application URL, or None if there isn't one."""
    for pattern in (_UUID, _GH_JID, _GH_PATH):
        found = pattern.search(url)
        if found:
            return (found.group(1) if found.groups() else found.group(0)).lower()
    return None


def find_job_for_url(session: Session, url: str) -> Job | None:
    """The job whose URL is this page, or carries the same posting id."""
    clean = url.split("#")[0]
    exact = session.exec(select(Job).where(Job.url == clean)).first()
    if exact:
        return exact
    key = posting_key(clean)
    if key is None:
        return None
    candidates = session.exec(select(Job).where(col(Job.url).icontains(key))).all()
    return next((j for j in candidates if posting_key(j.url) == key), None)

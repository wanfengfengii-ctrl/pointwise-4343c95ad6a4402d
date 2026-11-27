from dataclasses import dataclass


@dataclass(frozen=True)
class FeedEntry:
    session_id: str
    question_id: str
    bundle_id: str
    responder: str
    submission_id: str
    sequence: int
    text: str


def build_feed(answers):
    entries = [FeedEntry(**answer) for answer in answers]
    return sorted(entries, key=lambda entry: entry.sequence)

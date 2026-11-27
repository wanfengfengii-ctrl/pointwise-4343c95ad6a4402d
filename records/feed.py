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
    original_question_id: str | None = None
    refile_id: str | None = None

    def as_entry(self):
        entry = {
            'session_id': self.session_id,
            'question_id': self.question_id,
            'bundle_id': self.bundle_id,
            'responder': self.responder,
            'submission_id': self.submission_id,
            'sequence': self.sequence,
            'text': self.text,
        }
        if self.original_question_id is not None:
            entry['original_question_id'] = self.original_question_id
        if self.refile_id is not None:
            entry['refile_id'] = self.refile_id
        return entry


def build_feed(answers):
    entries = []
    for answer in answers:
        fields = ('session_id', 'question_id', 'bundle_id', 'responder', 'submission_id', 'sequence', 'text')
        entry = {key: answer[key] for key in fields}
        if answer.get('original_question_id') is not None:
            entry['original_question_id'] = answer['original_question_id']
        if answer.get('refile_id') is not None:
            entry['refile_id'] = answer['refile_id']
        entries.append(FeedEntry(**entry))
    return sorted(entries, key=lambda item: item.sequence)

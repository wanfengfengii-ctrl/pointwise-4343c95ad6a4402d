from dataclasses import asdict, dataclass

from wire import Fault, canonical, fields, text


@dataclass(frozen=True)
class AnswerDraft:
    question_id: str
    text: str


def answer_payload(answer):
    payload = asdict(answer)
    if getattr(answer, 'original_question_id', None) is None:
        payload.pop('original_question_id', None)
        payload.pop('refile_id', None)
    return payload


def parse_drafts(value):
    if not isinstance(value, list) or not value:
        raise Fault(400, 'invalid_drafts')
    seen = set()
    drafts = []
    for item in value:
        fields(item, ('question_id', 'text'))
        question_id = text(item['question_id'], 'question_id')
        body = text(item['text'], 'text')
        if question_id in seen:
            raise Fault(400, 'duplicate_draft', question_id=question_id)
        seen.add(question_id)
        drafts.append(AnswerDraft(question_id, body))
    return drafts


def canonical_submission(bundle_id, responder, drafts):
    return canonical({'bundle_id': bundle_id, 'responder': responder,
                      'drafts': [asdict(draft) for draft in drafts]})

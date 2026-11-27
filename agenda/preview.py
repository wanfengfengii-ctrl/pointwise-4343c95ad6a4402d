from dataclasses import asdict, dataclass

from agenda.groups import get_bundle
from agenda.membership import list_members
from agenda.topics import get_topic
from questions.listing import resolve_question_ids


@dataclass(frozen=True)
class BundlePreview:
    bundle_id: str
    session_id: str
    topic: dict
    members: list[dict]


def build_bundle_preview(db, bundle_id):
    bundle = get_bundle(db, bundle_id)
    members = list_members(db, bundle_id)
    questions = resolve_question_ids(db, [member.question_id for member in members])
    topic = get_topic(db, bundle.session_id, bundle.topic_id)
    items = [{'question_id': question.question_id, 'text': question.text, 'position': member.position}
             for member, question in zip(members, questions, strict=True)]
    return BundlePreview(bundle_id, bundle.session_id, asdict(topic), items)

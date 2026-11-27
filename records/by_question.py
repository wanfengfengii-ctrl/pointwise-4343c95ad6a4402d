from dataclasses import asdict

from wire import Fault


def build_question_index(feed):
    return {entry.question_id: entry.as_entry() for entry in feed}


def list_unanswered(questions, index):
    return [asdict(question) for question in questions if question.question_id not in index]


def lookup_answer(record, question_id):
    answer = record.by_question.get(question_id)
    if answer is None:
        raise Fault(404, 'answer_not_found')
    return answer

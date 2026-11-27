import json
from tempfile import TemporaryDirectory

from tests.transport import Desks
from wire import request_json


SESSION_ID = "QH-REFILE"
QUESTIONS = {
    "A": "讲义在哪里领取？",
    "B": "下期怎么报名？",
    "C": "今天几点散场？",
}


def prepare(desk, publication):
    scope = {"session_id": SESSION_ID}
    request_json(desk, "/session", {
        **scope, "name": "青禾公益讲座", "enablement": {"desk": "入口志愿台"},
    })
    originals = {}
    for label, body in QUESTIONS.items():
        receipt = request_json(desk, "/question", {**scope, "receipt_id": label, "text": body})
        originals[label] = receipt["question_id"]
    bundles = {}
    for label, members in (("A", ["A", "C"]), ("B", ["B"])):
        question_ids = [originals[member] for member in members]
        bundle = request_json(desk, "/bundle", {
            **scope, "topic": {"topic_id": label, "title": QUESTIONS[label]},
            "question_ids": question_ids,
        })
        bundle_id = bundle["bundle_id"]
        assigned = request_json(desk, "/assign", {
            "bundle_id": bundle_id, "operation_id": "assign-" + label, "responder": "甲",
        })
        assert assigned["status"] == "assigned" and assigned["question_ids"] == question_ids
        bundles.update({member: bundle_id for member in members})
    first_request = {
        "bundle_id": bundles["A"], "responder": "甲", "submission_id": "p1",
        "drafts": [{"question_id": originals["A"], "text": "下期请在门口登记。"}],
    }
    first_receipt = request_json(publication, "/publish", first_request)
    outcome, = first_receipt["outcomes"]
    assert outcome["status"] == "published" and outcome["answer"]["sequence"] == 1
    work = request_json(desk, "/worklist", scope)
    assert work["publication_checked"]
    assert {item["question_id"]: item["status"] for item in work["items"]} == {
        originals["A"]: "answered", originals["B"]: "awaiting_answer", originals["C"]: "awaiting_answer",
    }
    directory = request_json(desk, "/close", scope)
    assert directory["entries"] == [outcome["answer"]]
    assert [item["question_id"] for item in directory["unanswered"]] == [originals["B"], originals["C"]]
    return {**scope, "originals": originals, "bundles": bundles, "first_request": first_request,
            "first_receipt": first_receipt, "worklist": work, "directory": directory}


def main():
    with TemporaryDirectory(prefix="qinghe-refile-") as directory:
        desks = Desks(directory)
        try:
            desks.restart()
            result = prepare(desks.desk, desks.relay_port)
            print(json.dumps(result, ensure_ascii=False, indent=2))
        finally:
            desks.close()


if __name__ == "__main__":
    main()

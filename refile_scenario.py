import json
from tempfile import TemporaryDirectory

from tests.transport import Desks
from wire import Unreachable, request_json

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


REFILE_REQUEST = {
    "session_id": SESSION_ID, "refile_id": "r1", "source_sequence": 1,
    "target_question_id": "QH-REFILE/Q002", "supplement_responder": "乙",
}
SUPPLEMENT_REQUEST = {
    "session_id": SESSION_ID, "refile_id": "r1", "responder": "乙",
    "submission_id": "p3", "text": "讲义在出口领取。",
}


def main():
    with TemporaryDirectory(prefix="qinghe-refile-") as directory:
        desks = Desks(directory)
        try:
            desks.restart()
            result = prepare(desks.desk, desks.relay_port)
            print("== 录入派答实发与首次整理 ==")
            print(json.dumps(result, ensure_ascii=False, indent=2))
            originals, bundles = result["originals"], result["bundles"]
            A, B, C = originals["A"], originals["B"], originals["C"]
            scope = {"session_id": SESSION_ID}

            # A pre-refile reassign on the already-published A; its reply is dropped.
            desks.relay.arm("/internal/reassign", "drop")
            late = request_json(desks.desk, "/reassign", {
                **scope, "question_id": A, "operation_id": "late-a", "new_responder": "丙"})
            assert late["status"] == "pending"

            # The refile request itself loses its reply after the publication commits.
            desks.relay.arm("/refile", "drop")
            try:
                request_json(desks.relay_port, "/refile", REFILE_REQUEST)
            except Unreachable:
                pass
            desks.restart()
            refiled = request_json(desks.relay_port, "/refile", REFILE_REQUEST)
            print("== 归位（失答后重开按原号复领首次裁决） ==")
            print(json.dumps(refiled, ensure_ascii=False, indent=2))
            assert refiled["status"] == "refiled" and refiled["source_question_id"] == A

            worklist = request_json(desks.desk, "/worklist", scope)
            items = {item["question_id"]: item for item in worklist["items"]}
            print("== 归位后的待办：B 已答、A 欠答并挂归位号 ==")
            print(json.dumps(worklist, ensure_ascii=False, indent=2))
            assert items[B]["status"] == "answered"
            assert items[B]["answer"]["original_question_id"] == A
            assert items[A]["status"] == "awaiting_answer"
            assert items[A]["responder"] == "乙" and items[A]["refile_id"] == "r1"

            # The late old receipt is reclaimed by its original operation number.
            old_receipt = request_json(desks.desk, "/worklist",
                                       {**scope, "operation_id": "late-a"})
            print("== 归位前旧改派按原号查回原 answered ==")
            print(json.dumps(old_receipt, ensure_ascii=False, indent=2))
            assert old_receipt["status"] == "answered"
            again = {item["question_id"]: item
                     for item in request_json(desks.desk, "/worklist", scope)["items"]}
            assert again[A]["status"] == "awaiting_answer" and again[A]["responder"] == "乙"

            # Same submission p2 carries A and C; only C is first-published as sequence 2.
            p2 = request_json(desks.relay_port, "/publish", {
                "bundle_id": bundles["A"], "responder": "甲", "submission_id": "p2",
                "drafts": [{"question_id": A, "text": "旧 A 稿不能首发"},
                           {"question_id": C, "text": "散场时间。"}],
            })
            print("== 同稿 p2：A 被拒、C 实发为第 2 条 ==")
            print(json.dumps(p2, ensure_ascii=False, indent=2))
            p2_outcomes = {item["question_id"]: item for item in p2["outcomes"]}
            assert p2_outcomes[A]["status"] == "unpublished"
            assert p2_outcomes[C]["answer"]["sequence"] == 2

            # The old A and B sheets cannot be reassigned anymore.
            for qid in (A, B):
                retired = request_json(desks.desk, "/reassign", {
                    **scope, "question_id": qid, "operation_id": "retire-" + qid,
                    "new_responder": "丁"})
                assert retired["status"] == "retired"

            # The directory before the supplement lists A as unanswered.
            pre = request_json(desks.desk, "/close", scope)
            assert A in {q["question_id"] for q in pre["unanswered"]}

            # The supplement reply is dropped; reopening and replaying reclaims the first result.
            desks.relay.arm("/supplement", "drop")
            try:
                request_json(desks.relay_port, "/supplement", SUPPLEMENT_REQUEST)
            except Unreachable:
                pass
            desks.restart()
            supplement = request_json(desks.relay_port, "/supplement", SUPPLEMENT_REQUEST)
            print("== 补答（失答后重开按原号复领，取下一实发序） ==")
            print(json.dumps(supplement, ensure_ascii=False, indent=2))
            assert supplement["status"] == "published"
            assert supplement["answer"]["sequence"] == 3
            assert request_json(desks.relay_port, "/supplement", SUPPLEMENT_REQUEST) == supplement

            request_json(desks.desk, "/worklist", scope)
            directory = request_json(desks.desk, "/close", scope)
            print("== 整理后的目录（当前原问 / 原发原问 / 出处） ==")
            print(json.dumps(directory, ensure_ascii=False, indent=2))
            assert [(e["question_id"], e["original_question_id"], e["sequence"])
                    for e in directory["entries"]] == [(B, A, 1), (C, C, 2), (A, A, 3)]

            lookup_b = request_json(desks.desk, "/lookup", {**scope, "question_id": B})
            lookup_a = request_json(desks.desk, "/lookup", {**scope, "question_id": A})
            p1 = request_json(desks.relay_port, "/publish", result["first_request"])
            print("== 按当前归属查答与原单 p1 查回 ==")
            print(json.dumps({"lookup_B": lookup_b, "lookup_A": lookup_a,
                              "p1_reclaim": p1["outcomes"][0]}, ensure_ascii=False, indent=2))
            assert lookup_b["text"] == "下期请在门口登记。" and lookup_b["sequence"] == 1
            assert lookup_a["text"] == "讲义在出口领取。" and lookup_a["sequence"] == 3
            assert p1["outcomes"][0]["answer"]["sequence"] == 1

            # Divergent params on the bound numbers conflict.
            try:
                request_json(desks.relay_port, "/refile",
                             {**REFILE_REQUEST, "target_question_id": C})
                raise AssertionError("expected 409")
            except Exception as error:
                assert getattr(error, "status", None) == 409
            try:
                request_json(desks.relay_port, "/supplement",
                             {**SUPPLEMENT_REQUEST, "text": "改写正文"})
                raise AssertionError("expected 409")
            except Exception as error:
                assert getattr(error, "status", None) == 409

            # A separate run demonstrates the second ordering: B really published first.
            second = _second_ordering()
            print("== 另一场：B 先实发，归位整笔退回 ==")
            print(json.dumps(second, ensure_ascii=False, indent=2))
        finally:
            desks.close()


def _second_ordering():
    with TemporaryDirectory(prefix="qinghe-refile-order2-") as path:
        desks = Desks(path)
        try:
            desks.restart()
            prepared = prepare(desks.desk, desks.relay_port)
            originals, bundles = prepared["originals"], prepared["bundles"]
            scope = {"session_id": SESSION_ID}
            b_receipt = request_json(desks.relay_port, "/publish", {
                "bundle_id": bundles["B"], "responder": "甲", "submission_id": "pb",
                "drafts": [{"question_id": originals["B"], "text": "报名答正文。"}],
            })
            assert b_receipt["outcomes"][0]["answer"]["sequence"] == 2
            request = {**REFILE_REQUEST, "refile_id": "r-other"}
            rejected = request_json(desks.relay_port, "/refile", request)
            assert rejected == {"status": "rejected", "reason": "target_answered",
                                "session_id": SESSION_ID, "refile_id": "r-other"}
            answers = request_json(desks.publication, "/internal/publications", scope)["answers"]
            assert {(a["question_id"], a["sequence"]) for a in answers} == {
                (originals["A"], 1), (originals["B"], 2)}
            return {"rejected_refile": rejected,
                    "attributions": [(a["question_id"], a["sequence"], a["responder"]) for a in answers]}
        finally:
            desks.close()


if __name__ == "__main__":
    main()

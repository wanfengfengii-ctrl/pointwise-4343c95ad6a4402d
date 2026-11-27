import json
from pathlib import Path
from tempfile import TemporaryDirectory

from desk.service import serve_desk
from publication.service import serve_publication
from wire import request_json, running


def run(desk, publication, data):
    session = data['session']
    scope = {'session_id': session['session_id']}
    request_json(desk, '/session', session)
    receipts = [request_json(desk, '/question', {**scope, **item}) for item in data['questions']]
    a, b, c = (receipt['question_id'] for receipt in receipts)
    assert (a, b, c) == ('QH01/Q001', 'QH01/Q002', 'QH01/Q003')
    assert request_json(desk, '/question', {**scope, **data['questions'][0]}) == receipts[0]
    preview = request_json(desk, '/bundle', {**scope, 'topic': data['topic'], 'question_ids': [a, b, c]})
    bundle = {'bundle_id': preview['bundle_id']}
    initial, replacement = (data['responders'][key] for key in ('initial', 'replacement'))
    assigned = request_json(desk, '/assign', {**bundle, 'operation_id': 'initial', 'responder': initial})
    assert assigned['status'] == 'assigned' and assigned['question_ids'] == [a, b, c]
    reassigned = request_json(desk, '/reassign', {**scope, 'question_id': a, 'operation_id': 'replace-a',
                                                  'new_responder': replacement})
    assert reassigned['status'] == 'reassigned' and reassigned['responder'] == '乙'
    bodies = data['draft_text']
    old = {**bundle, 'responder': initial, 'submission_id': 'old',
           'drafts': [{'question_id': a, 'text': bodies['old_A']}, {'question_id': b, 'text': bodies['old_B']}]}
    old_receipt = request_json(publication, '/publish', old)
    actual = [[item['question_id'], item['status'], item.get('reason')]
              for item in old_receipt['outcomes']]
    expected = [[a, 'unpublished', 'ineligible'], [b, 'published', None]]
    assert actual == expected
    halfway = request_json(desk, '/worklist', scope)
    assert [(item['question_id'], item['status']) for item in halfway['items']] == [
        (a, 'awaiting_answer'), (b, 'answered'), (c, 'awaiting_answer')]
    new_receipt = request_json(publication, '/publish', {**bundle, 'responder': replacement, 'submission_id': 'new',
                               'drafts': [{'question_id': a, 'text': bodies['new_A']}]})
    assert new_receipt['outcomes'][0]['answer']['sequence'] == 2
    assert request_json(publication, '/publish', old) == old_receipt
    directory = request_json(desk, '/close', scope)
    answer_a = request_json(desk, '/lookup', {**scope, 'question_id': a})
    answer_b = request_json(desk, '/lookup', {**scope, 'question_id': b})
    downstream_actual = {
        'feed': [[item['question_id'], item['responder'], item['sequence'], item['text']] for item in directory['entries']],
        'unanswered': [item['question_id'] for item in directory['unanswered']],
        'lookup_text': [answer_a['text'], answer_b['text']],
    }
    downstream_expected = {
        'feed': [[b, '甲', 1, '下期报名请到社区服务台。'], [a, '乙', 2, '周五开放登记，携带本次纸质回执即可。']],
        'unanswered': [c],
        'lookup_text': ['周五开放登记，携带本次纸质回执即可。', '下期报名请到社区服务台。'],
    }
    assert downstream_actual == downstream_expected
    evidence = {'case_id': 'reassigned', 'input': {'sample': data, 'old_submission': old},
                'expected': expected, 'actual': actual,
                'downstream_expected': downstream_expected, 'downstream_actual': downstream_actual,
                'code_paths': ['publication/eligibility.py', 'publication/commit.py', 'desk/reconcile.py',
                               'desk/worklist.py', 'records/close.py', 'records/by_question.py'],
                'oracle': '手工跟踪 A 的换席和甲稿的可发子集。B 先发、A 后发、C 从未实发，再凭原号核对样例原文。'}
    print('POINTWISE_SCENARIO ' + json.dumps(evidence, ensure_ascii=False))


def run_refile(desk, publication):
    """Drive the original-answer refile and supplement against the live HTTP services."""
    scope = {'session_id': 'QH-REFILE'}
    request_json(desk, '/session', {**scope, 'name': '青禾公益讲座', 'enablement': {'desk': '入口志愿台'}})
    questions = {
        'A': ('rA', '讲义在哪里领取？'),
        'B': ('rB', '下期怎么报名？'),
        'C': ('rC', '今天几点散场？'),
    }
    ids = {}
    for label, (receipt_id, body) in questions.items():
        ids[label] = request_json(desk, '/question',
                                  {**scope, 'receipt_id': receipt_id, 'text': body})['question_id']
    bundles = {}
    for label, members in (('A', ['A', 'C']), ('B', ['B'])):
        members_ids = [ids[m] for m in members]
        preview = request_json(desk, '/bundle', {
            **scope, 'topic': {'topic_id': label, 'title': questions[label][1]},
            'question_ids': members_ids})
        bundle_id = preview['bundle_id']
        request_json(desk, '/assign',
                     {'bundle_id': bundle_id, 'operation_id': 'assign-' + label, 'responder': '甲'})
        for member in members:
            bundles[member] = bundle_id
    # The answer mistakenly published under the lecture question A.
    first = request_json(publication, '/publish', {
        'bundle_id': bundles['A'], 'responder': '甲', 'submission_id': 'p1',
        'drafts': [{'question_id': ids['A'], 'text': '下期请在门口登记。'}]})
    request_json(desk, '/worklist', scope)

    refile_request = {'session_id': 'QH-REFILE', 'refile_id': 'r1', 'source_sequence': 1,
                      'target_question_id': ids['B'], 'supplement_responder': '乙'}
    refiled = request_json(publication, '/refile', refile_request)
    worklist = request_json(desk, '/worklist', scope)
    items = {item['question_id']: item for item in worklist['items']}
    assert items[ids['B']]['status'] == 'answered'
    assert items[ids['A']]['status'] == 'awaiting_answer'
    assert items[ids['A']]['refile_id'] == 'r1'

    supplement_request = {'session_id': 'QH-REFILE', 'refile_id': 'r1', 'responder': '乙',
                          'submission_id': 'p3', 'text': '讲义在出口领取。'}
    supplement = request_json(publication, '/supplement', supplement_request)
    request_json(desk, '/worklist', scope)
    directory = request_json(desk, '/close', scope)
    lookup_b = request_json(desk, '/lookup', {**scope, 'question_id': ids['B']})
    lookup_a = request_json(desk, '/lookup', {**scope, 'question_id': ids['A']})
    reclaimed = request_json(publication, '/publish', {
        'bundle_id': bundles['A'], 'responder': '甲', 'submission_id': 'p1',
        'drafts': [{'question_id': ids['A'], 'text': '下期请在门口登记。'}]})

    demonstration = {
        'case_id': 'refile',
        'refile': refiled,
        'worklist_after_refile': {
            ids['A']: {'status': items[ids['A']]['status'], 'responder': items[ids['A']]['responder'],
                       'refile_id': items[ids['A']]['refile_id'], 'answer': items[ids['A']]['answer']},
            ids['B']: {'status': items[ids['B']]['status'],
                       'answer_origin': items[ids['B']]['answer']['original_question_id'],
                       'answer_bundle': items[ids['B']]['answer']['bundle_id']},
        },
        'supplement': supplement,
        'directory': [[entry['question_id'], entry.get('original_question_id'),
                       entry['sequence'], entry.get('refile_id')] for entry in directory['entries']],
        'lookup_by_current_question': {
            ids['B']: {'text': lookup_b['text'], 'sequence': lookup_b['sequence'],
                       'original_question_id': lookup_b['original_question_id']},
            ids['A']: {'text': lookup_a['text'], 'sequence': lookup_a['sequence']},
        },
        'original_p1_reclaim': reclaimed['outcomes'][0]['answer'],
    }
    assert demonstration['directory'] == [
        [ids['B'], ids['A'], 1, 'r1'], [ids['A'], ids['A'], 2, 'r1']]
    assert demonstration['original_p1_reclaim']['sequence'] == 1
    print('REFILE_DEMO ' + json.dumps(demonstration, ensure_ascii=False))


def main():
    data = json.loads(Path(__file__).with_name('sample.json').read_text(encoding='utf-8'))
    with TemporaryDirectory(prefix='qinghe-demo-') as directory:
        root = Path(directory)
        with running(serve_publication(root / 'publication.sqlite3')) as publication:
            with running(serve_desk(root / 'desk.sqlite3', publication)) as desk:
                run(desk, publication, data)
                run_refile(desk, publication)


if __name__ == '__main__':
    main()

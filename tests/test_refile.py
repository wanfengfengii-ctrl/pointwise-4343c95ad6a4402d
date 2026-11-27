import unittest
from tempfile import TemporaryDirectory

from tests.transport import Desks
from wire import Fault, Unreachable, request_json

SESSION = 'QH-REFILE'


class RefileCase(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory(prefix='qinghe-refile-test-')
        self.addCleanup(directory.cleanup)
        self.desks = Desks(directory.name)
        self.addCleanup(self.desks.close)
        self.desks.restart()
        self.scope = {'session_id': SESSION}
        request_json(self.desks.desk, '/session',
                      {**self.scope, 'name': '青禾公益讲座', 'enablement': {'desk': '入口志愿台'}})
        self.ids = {}
        for label, body in (('A', '讲义在哪里领取？'), ('B', '下期怎么报名？'), ('C', '今天几点散场？')):
            self.ids[label] = request_json(
                self.desks.desk, '/question',
                {**self.scope, 'receipt_id': label, 'text': body})['question_id']
        self.bundles = {}
        for label, members in (('A', ['A', 'C']), ('B', ['B'])):
            members_ids = [self.ids[m] for m in members]
            preview = request_json(self.desks.desk, '/bundle', {
                **self.scope, 'topic': {'topic_id': label, 'title': label},
                'question_ids': members_ids})
            bundle_id = preview['bundle_id']
            assigned = request_json(self.desks.desk, '/assign', {
                'bundle_id': bundle_id, 'operation_id': 'assign-' + label, 'responder': '甲'})
            self.assertEqual(assigned['status'], 'assigned')
            for member in members:
                self.bundles[member] = bundle_id
        self.A, self.B, self.C = self.ids['A'], self.ids['B'], self.ids['C']

    def publish(self, port, bundle_id, submission_id, responder, drafts):
        return request_json(port, '/publish', {
            'bundle_id': bundle_id, 'submission_id': submission_id, 'responder': responder,
            'drafts': [{'question_id': qid, 'text': text} for qid, text in drafts]})

    def refile(self, **overrides):
        command = {'session_id': SESSION, 'refile_id': 'r1', 'source_sequence': 1,
                   'target_question_id': self.B, 'supplement_responder': '乙', **overrides}
        return request_json(self.desks.relay_port, '/refile', command)

    def supplement(self, **overrides):
        command = {'session_id': SESSION, 'refile_id': 'r1', 'responder': '乙',
                   'submission_id': 'p3', 'text': '讲义在出口领取。', **overrides}
        return request_json(self.desks.relay_port, '/supplement', command)

    def reject(self, status, code, call, *args, **kwargs):
        with self.assertRaises(Fault) as caught:
            call(*args, **kwargs)
        self.assertEqual(caught.exception.status, status)
        self.assertEqual(caught.exception.body['error'], code)
        return caught.exception.body

    def publish_original_on_a(self):
        receipt = self.publish(self.desks.relay_port, self.bundles['A'], 'p1', '甲',
                               [(self.A, '下期请在门口登记。')])
        answer = receipt['outcomes'][0]['answer']
        self.assertEqual(answer['sequence'], 1)
        request_json(self.desks.desk, '/worklist', self.scope)
        return answer

    def test_refile_moves_answer_and_opens_supplement(self):
        original = self.publish_original_on_a()
        result = self.refile()
        self.assertEqual(result, {
            'status': 'refiled', 'session_id': SESSION, 'refile_id': 'r1',
            'source_sequence': 1, 'target_question_id': self.B,
            'supplement_responder': '乙', 'source_question_id': self.A})
        # Same command reclaims the first verdict; divergent params conflict.
        self.assertEqual(self.refile(), result)
        self.reject(409, 'refile_conflict', self.refile, target_question_id=self.C)
        # A second refile for the session is rejected as a business verdict.
        second = self.refile(refile_id='r2', target_question_id=self.C)
        self.assertEqual(second, {'status': 'rejected', 'reason': 'already_refiled',
                                  'session_id': SESSION, 'refile_id': 'r2'})

        work = request_json(self.desks.desk, '/worklist', self.scope)
        self.assertTrue(work['publication_checked'])
        items = {item['question_id']: item for item in work['items']}
        self.assertEqual(items[self.B]['status'], 'answered')
        moved = items[self.B]['answer']
        self.assertEqual((moved['question_id'], moved['original_question_id'], moved['sequence'],
                          moved['responder'], moved['bundle_id']),
                         (self.B, self.A, 1, '甲', self.bundles['A']))
        self.assertEqual(moved['refile_id'], 'r1')
        self.assertEqual(items[self.B]['bundle_id'], self.bundles['B'])
        self.assertNotIn('refile_id', items[self.B])
        self.assertEqual(items[self.A]['status'], 'awaiting_answer')
        self.assertIsNone(items[self.A]['answer'])
        self.assertEqual(items[self.A]['responder'], '乙')
        self.assertEqual(items[self.A]['refile_id'], 'r1')
        # The work order keeps A's original bundle.
        self.assertEqual(items[self.A]['bundle_id'], self.bundles['A'])
        # Responder filtering follows the new attribution.
        yi = request_json(self.desks.desk, '/worklist', {**self.scope, 'responder': '乙'})
        self.assertEqual([item['question_id'] for item in yi['items']], [self.A])
        jia = request_json(self.desks.desk, '/worklist', {**self.scope, 'responder': '甲'})
        self.assertNotIn(self.A, {item['question_id'] for item in jia['items']})

    def test_old_publish_and_reassign_are_retired_but_other_questions_continue(self):
        self.publish_original_on_a()
        self.refile()
        # A and C in the same submission: only C goes out, as the second sequence.
        receipt = self.publish(self.desks.relay_port, self.bundles['A'], 'p2', '甲',
                               [(self.A, '旧 A 稿'), (self.C, '散场时间。')])
        outcomes = {item['question_id']: item for item in receipt['outcomes']}
        self.assertEqual((outcomes[self.A]['status'], outcomes[self.A]['reason']),
                         ('unpublished', 'ineligible'))
        self.assertEqual(outcomes[self.C]['status'], 'published')
        self.assertEqual(outcomes[self.C]['answer']['sequence'], 2)
        # B's old bundle can no longer first-publish its question.
        b_receipt = self.publish(self.desks.relay_port, self.bundles['B'], 'pb', '甲',
                                 [(self.B, '旧 B 稿')])
        self.assertEqual(b_receipt['outcomes'][0]['status'], 'unpublished')
        self.assertEqual(b_receipt['outcomes'][0]['reason'], 'already_published')
        # Reassignment against the retired old assignments is terminal.
        for qid in (self.A, self.B):
            op = 'rr-' + qid
            retired = request_json(self.desks.desk, '/reassign', {
                **self.scope, 'question_id': qid, 'operation_id': op, 'new_responder': '丙'})
            self.assertEqual(retired, {'status': 'retired', 'session_id': SESSION,
                                       'question_id': qid, 'bundle_id': retired['bundle_id'],
                                       'operation_id': op})
            again = request_json(self.desks.desk, '/worklist', {**self.scope, 'operation_id': op})
            self.assertEqual(again, retired)

    def test_supplement_rules_and_directory(self):
        self.publish_original_on_a()
        self.refile()
        sup = self.supplement()
        self.assertEqual(sup['status'], 'published')
        answer = sup['answer']
        self.assertEqual((answer['question_id'], answer['bundle_id'], answer['responder'],
                          answer['sequence'], answer['refile_id'], answer['original_question_id']),
                         (self.A, self.bundles['A'], '乙', 2, 'r1', self.A))
        self.assertEqual(answer['text'], '讲义在出口领取。')
        # Replaying the same supplement reclaims the first result.
        self.assertEqual(self.supplement(), sup)
        # Another responder is ineligible; a repeat is already published. Neither takes a sequence.
        wrong = self.supplement(responder='甲', submission_id='p4')
        self.assertEqual(wrong, {'status': 'rejected', 'reason': 'ineligible', 'session_id': SESSION,
                                 'refile_id': 'r1', 'submission_id': 'p4'})
        repeated = self.supplement(submission_id='p5', text='再补一次')
        self.assertEqual(repeated['reason'], 'already_published')
        self.assertEqual(repeated['submission_id'], 'p5')
        self.reject(409, 'submission_conflict', self.supplement, text='改过的正文')
        self.reject(404, 'refile_not_found', self.supplement, refile_id='missing', submission_id='p6')

        request_json(self.desks.desk, '/worklist', self.scope)
        directory = request_json(self.desks.desk, '/close', self.scope)
        self.assertEqual([(e['question_id'], e['original_question_id'], e['sequence'])
                          for e in directory['entries']],
                         [(self.B, self.A, 1), (self.A, self.A, 2)])
        self.assertEqual([e['refile_id'] for e in directory['entries']], ['r1', 'r1'])
        self.assertEqual([q['question_id'] for q in directory['unanswered']], [self.C])
        lookup_b = request_json(self.desks.desk, '/lookup', {**self.scope, 'question_id': self.B})
        self.assertEqual((lookup_b['text'], lookup_b['sequence']), ('下期请在门口登记。', 1))
        lookup_a = request_json(self.desks.desk, '/lookup', {**self.scope, 'question_id': self.A})
        self.assertEqual((lookup_a['text'], lookup_a['sequence']), ('讲义在出口领取。', 2))

    def test_before_supplement_a_is_unanswered_in_the_directory(self):
        self.publish_original_on_a()
        self.refile()
        request_json(self.desks.desk, '/worklist', self.scope)
        directory = request_json(self.desks.desk, '/close', self.scope)
        self.assertEqual([q['question_id'] for q in directory['unanswered']],
                         [self.A, self.C])
        self.reject(404, 'answer_not_found', request_json, self.desks.desk, '/lookup',
                    {**self.scope, 'question_id': self.A})
        # B still resolves to the moved original answer.
        lookup_b = request_json(self.desks.desk, '/lookup', {**self.scope, 'question_id': self.B})
        self.assertEqual(lookup_b['original_question_id'], self.A)

    def test_target_already_answered_rejects_the_whole_refile(self):
        self.publish_original_on_a()
        # B gets really published first (second ordering).
        b_receipt = self.publish(self.desks.relay_port, self.bundles['B'], 'pb', '甲',
                                 [(self.B, '报名答正文。')])
        self.assertEqual(b_receipt['outcomes'][0]['answer']['sequence'], 2)
        rejected = self.refile()
        self.assertEqual(rejected, {'status': 'rejected', 'reason': 'target_answered',
                                    'session_id': SESSION, 'refile_id': 'r1'})
        # The verdict persists under the request number and survives a restart.
        self.desks.restart()
        self.assertEqual(self.refile(), rejected)
        # Attributions are unchanged and no supplement qualification exists.
        answers = request_json(self.desks.publication, '/internal/publications', self.scope)['answers']
        self.assertEqual({(a['question_id'], a['sequence']) for a in answers},
                         {(self.A, 1), (self.B, 2)})
        self.assertTrue(all('refile_id' not in a for a in answers))
        self.reject(404, 'refile_not_found', self.supplement)

    def test_validation_errors_do_not_bind_request_numbers(self):
        self.publish_original_on_a()
        self.reject(404, 'source_answer_not_found', self.refile, source_sequence=99)
        self.reject(404, 'target_assignment_not_found', self.refile,
                    target_question_id=SESSION + '/Q999')
        self.reject(400, 'same_question', self.refile, target_question_id=self.A)
        self.reject(400, 'invalid_sequence', self.refile, source_sequence=0)
        # The refile number is still free and a valid request succeeds.
        self.assertEqual(self.refile()['status'], 'refiled')

    def test_lost_refile_and_supplement_replies_reclaim_first_results_after_restart(self):
        original = self.publish_original_on_a()
        r1 = {'session_id': SESSION, 'refile_id': 'r1', 'source_sequence': 1,
              'target_question_id': self.B, 'supplement_responder': '乙'}
        self.desks.relay.arm('/refile', 'drop')
        with self.assertRaises(Unreachable):
            request_json(self.desks.relay_port, '/refile', r1)
        self.desks.restart()
        self.assertEqual(request_json(self.desks.relay_port, '/refile', r1)['status'], 'refiled')
        items = {item['question_id']: item
                 for item in request_json(self.desks.desk, '/worklist', self.scope)['items']}
        self.assertEqual(items[self.A]['status'], 'awaiting_answer')
        self.assertEqual(items[self.A]['responder'], '乙')

        s3 = {'session_id': SESSION, 'refile_id': 'r1', 'responder': '乙',
              'submission_id': 'p3', 'text': '讲义在出口领取。'}
        self.desks.relay.arm('/supplement', 'drop')
        with self.assertRaises(Unreachable):
            request_json(self.desks.relay_port, '/supplement', s3)
        self.desks.restart()
        sup = request_json(self.desks.relay_port, '/supplement', s3)
        self.assertEqual(sup['status'], 'published')
        self.assertEqual(request_json(self.desks.relay_port, '/supplement', s3), sup)
        # The original submission p1 still reclaims its first-sequence receipt under A.
        p1 = self.publish(self.desks.relay_port, self.bundles['A'], 'p1', '甲',
                          [(self.A, '下期请在门口登记。')])
        self.assertEqual(p1['outcomes'][0]['answer']['sequence'], 1)
        self.assertEqual(p1['outcomes'][0]['answer']['question_id'], self.A)

    def test_late_old_reassignment_receipt_does_not_reopen_the_refiled_todo(self):
        self.publish_original_on_a()
        # A reassign on the published A is submitted before the refile; its reply is dropped.
        self.desks.relay.arm('/internal/reassign', 'drop')
        pending = request_json(self.desks.desk, '/reassign', {
            **self.scope, 'question_id': self.A, 'operation_id': 'late-a', 'new_responder': '丙'})
        self.assertEqual(pending['status'], 'pending')
        self.refile()
        self.desks.restart()
        request_json(self.desks.desk, '/worklist', self.scope)
        # The old operation number still returns the original "answered" verdict.
        old = request_json(self.desks.desk, '/worklist', {**self.scope, 'operation_id': 'late-a'})
        self.assertEqual(old['status'], 'answered')
        self.assertEqual(old['answer']['sequence'], 1)
        # The late receipt cannot move A back to a pending todo; it stays with 乙.
        items = {item['question_id']: item
                 for item in request_json(self.desks.desk, '/worklist', self.scope)['items']}
        self.assertEqual(items[self.A]['status'], 'awaiting_answer')
        self.assertEqual(items[self.A]['responder'], '乙')
        self.assertIsNone(items[self.A]['pending_operation_id'])

    def test_disconnection_keeps_last_verified_state_and_marks_unchecked(self):
        self.publish_original_on_a()
        self.refile()
        self.supplement()
        verified = request_json(self.desks.desk, '/worklist', self.scope)
        self.assertTrue(verified['publication_checked'])
        self.desks.relay.arm('/internal/publications', 'drop')
        stale = request_json(self.desks.desk, '/worklist', self.scope)
        self.assertFalse(stale['publication_checked'])
        items = {item['question_id']: item for item in stale['items']}
        self.assertEqual(items[self.A]['status'], 'answered')
        self.assertEqual(items[self.B]['status'], 'answered')


if __name__ == '__main__':
    unittest.main()

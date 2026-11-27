from tests.support import LectureCase
from wire import Unreachable, request_json


class TestAnswer(LectureCase):
    def test_two_question_publication(self):
        bundle, (a, b) = self.prepare()
        drafts = [(a, ' 甲的 A 原稿。\n'), (b, '甲的 B 原稿。')]
        result = self.publish(bundle, 'joint', '甲', drafts)
        self.assertEqual([(item['question_id'], item['status']) for item in result['outcomes']],
                         [(a, 'published'), (b, 'published')])
        recorded = self.published()
        self.assertEqual([(item['question_id'], item['sequence'], item['text']) for item in recorded],
                         [(a, 1, drafts[0][1]), (b, 2, drafts[1][1])])
        self.assertEqual([item['answer'] for item in result['outcomes']], recorded)
        items = self.work()
        self.assertEqual([(items[q]['status'], items[q]['answer']) for q in (a, b)],
                         [('answered', recorded[0]), ('answered', recorded[1])])
        self.desks.restart()
        self.assertEqual(self.publish(bundle, 'joint', '甲', drafts), result)
        self.assertEqual(self.published(), recorded)

    def test_partial_reassignment(self):
        bundle, (a, b) = self.prepare()
        confirmed = self.reassign(a)
        self.assertEqual((confirmed['status'], confirmed['question_id'], confirmed['responder']), ('reassigned', a, '乙'))
        old = self.publish(bundle, 'old', '甲', [(a, '旧 A'), (b, '旧 B')])
        self.assertEqual(old['outcomes'][0], {'question_id': a, 'status': 'unpublished', 'reason': 'ineligible'})
        self.assertEqual(old['outcomes'][1]['status'], 'published')
        self.assertEqual([(item['question_id'], item['responder']) for item in self.published()], [(b, '甲')])
        items = self.work()
        self.assertEqual((items[a]['status'], items[a]['responder'], items[a]['answer']), ('awaiting_answer', '乙', None))
        self.assertEqual((items[b]['status'], items[b]['responder']), ('answered', '甲'))
        self.reject(409, 'operation_conflict', self.reassign, b)
        self.reject(409, 'operation_conflict', self.reassign, a, new_responder='甲')
        self.assertEqual(self.reassign(a), confirmed)
        later = self.publish(bundle, 'later', '乙', [(a, '新 A')])
        self.assertEqual(later['outcomes'][0]['answer']['sequence'], 2)
        self.assertEqual(self.work()[a]['answer']['text'], '新 A')
        directory = self.host('/close', session_id=self.session)
        self.assertEqual([(item['question_id'], item['responder']) for item in directory['entries']], [(b, '甲'), (a, '乙')])

    def test_no_reassignment_after_publication(self):
        bundle, (a,) = self.prepare(1)
        original = self.publish(bundle, 'first', '甲', [(a, '保留原稿')])['outcomes'][0]['answer']
        result = self.reassign(a)
        self.assertEqual((result['status'], result['answer']), ('answered', original))
        self.assertEqual(self.work()[a]['answer'], original)
        self.assertEqual(self.publish(bundle, 'second', '乙', [(a, '不会取代原稿')])['outcomes'],
                         [{'question_id': a, 'status': 'unpublished', 'reason': 'already_published'}])
        self.host('/close', session_id=self.session)
        self.assertEqual(self.host('/lookup', session_id=self.session, question_id=a), original)

    def test_publish_request_mismatch(self):
        bundle, (a, b) = self.prepare()
        drafts = [(a, '原稿一'), (b, '原稿二')]
        result = self.publish(bundle, 'stable', '甲', drafts)
        before = self.published()
        self.reject(409, 'submission_conflict', self.publish, bundle, 'stable', '甲', [(a, '换稿'), drafts[1]])
        self.reject(409, 'submission_conflict', self.publish, bundle, 'stable', '甲', list(reversed(drafts)))
        self.desks.restart()
        reordered_keys = {'drafts': [{'text': body, 'question_id': q} for q, body in drafts], 'responder': '甲',
                          'submission_id': 'stable', 'bundle_id': bundle}
        replay = request_json(self.desks.relay_port, '/publish', reordered_keys)
        self.assertEqual(replay, result)
        self.assertEqual(self.published(), before)
        self.assertEqual([(entry['sequence'], entry['text']) for entry in before], [(1, '原稿一'), (2, '原稿二')])

    def test_invalid_drafts_and_empty_publication_subset(self):
        bundle, (a, b, c) = self.prepare(3, assigned_count=2)
        self.reject(400, 'duplicate_draft', self.publish, bundle, 'bad', '甲', [(a, '有效'), (a, '重复')])
        self.reject(400, 'invalid_text', self.publish, bundle, 'bad', '甲', [(a, '有效'), (b, ' ')])
        self.reject(400, 'invalid_drafts', self.publish, bundle, 'bad', '甲', [])
        self.assertEqual(self.published(), [])
        drafts = [(c, '单外原问'), (a, '无资格稿')]
        empty = self.publish(bundle, 'bad', '乙', drafts)
        self.assertEqual([(item['question_id'], item['status'], item['reason']) for item in empty['outcomes']],
                         [(c, 'unpublished', 'outside_bundle'), (a, 'unpublished', 'ineligible')])
        self.assertEqual(self.published(), [])
        self.assertEqual(self.reassign(a)['status'], 'reassigned')
        self.desks.restart()
        self.assertEqual(self.publish(bundle, 'bad', '乙', drafts), empty)
        result = self.publish(bundle, 'new', '乙', [(a, '取得资格后交稿')])
        self.assertEqual(result['outcomes'][0]['answer']['sequence'], 1)

    def test_reassignment_committed_before_lost_reply(self):
        bundle, (a, b) = self.prepare()
        self.desks.relay.arm('/internal/reassign', 'drop')
        pending = self.reassign(a)
        self.assertEqual(pending['status'], 'pending')
        old = [(a, '迟到的 A'), (b, '有效的 B')]
        receipt = self.publish(bundle, 's-old', '甲', old)
        self.assertEqual([(item['question_id'], item['status']) for item in receipt['outcomes']],
                         [(a, 'unpublished'), (b, 'published')])
        self.assertEqual(receipt['outcomes'][0]['reason'], 'ineligible')
        self.assertEqual([entry['question_id'] for entry in self.published()], [b])
        items = self.work()
        self.assertEqual((items[a]['status'], items[a]['pending_operation_id'], items[a]['answer']), ('pending', 'r-A', None))
        self.assertEqual((items[b]['status'], items[b]['answer']['text']), ('answered', '有效的 B'))
        self.desks.restart()
        self.reject(409, 'operation_conflict', self.reassign, b)
        confirmed = self.reassign(a)
        self.assertEqual((confirmed['status'], confirmed['responder']), ('reassigned', '乙'))
        self.assertEqual(self.work()[a]['status'], 'awaiting_answer')
        self.assertEqual(self.publish(bundle, 's-old', '甲', old), receipt)
        self.publish(bundle, 's-new', '乙', [(a, '乙的 A 原稿')])
        closed = self.host('/close', session_id=self.session)
        self.assertEqual([(row['question_id'], row['responder'], row['sequence']) for row in closed['entries']],
                         [(b, '甲', 1), (a, '乙', 2)])

    def test_first_answer_committed_before_lost_reply(self):
        bundle, (a, b) = self.prepare()
        self.desks.relay.arm('/publish', 'drop')
        drafts = [(a, '甲已经公开的答稿')]
        with self.assertRaises(Unreachable):
            self.publish(bundle, 's-first', '甲', drafts)
        self.desks.restart()
        result = self.reassign(a)
        self.assertEqual(result['status'], 'answered')
        original = self.publish(bundle, 's-first', '甲', drafts)['outcomes'][0]['answer']
        self.assertEqual(result['answer'], original)
        self.assertEqual((original['text'], original['responder'], original['sequence']), ('甲已经公开的答稿', '甲', 1))
        self.reject(409, 'submission_conflict', self.publish, bundle, 's-first', '甲', [(a, '替换正文')])
        self.assertEqual(self.publish(bundle, 's-b', '甲', [(b, '甲继续答 B')])['outcomes'][0]['answer']['sequence'], 2)
        closed = self.host('/close', session_id=self.session)
        self.assertEqual([(row['question_id'], row['responder']) for row in closed['entries']], [(a, '甲'), (b, '甲')])

    def test_delayed_reassignment_receipt_preserves_later_publication(self):
        bundle, (a, b) = self.prepare()
        self.desks.relay.arm('/internal/reassign', 'drop')
        self.assertEqual(self.reassign(a)['status'], 'pending')
        receipt = self.publish(bundle, 'already-new', '乙', [(a, '新席已实发')])
        self.assertEqual(self.work()[a]['answer'], receipt['outcomes'][0]['answer'])
        operation = self.host('/worklist', session_id=self.session, operation_id='r-A')
        self.assertEqual(operation['status'], 'reassigned')
        self.assertEqual(self.reassign(a), operation)
        items = self.work()
        self.assertEqual((items[a]['status'], items[a]['pending_operation_id']), ('answered', None))
        self.assertEqual((items[b]['status'], items[b]['responder']), ('awaiting_answer', '甲'))

from tests.support import LectureCase


class TestRecords(LectureCase):
    def test_real_publication_order(self):
        bundle, (a, b, c) = self.prepare(3)
        self.publish(bundle, 's-b', '甲', [(b, '先回答 B')])
        self.publish(bundle, 's-a', '甲', [(a, '后回答 A')])
        record = self.host('/close', session_id=self.session)
        self.assertEqual([(item['question_id'], item['sequence'], item['text']) for item in record['entries']],
                         [(b, 1, '先回答 B'), (a, 2, '后回答 A')])
        self.assertEqual([item['question_id'] for item in record['unanswered']], [c])
        self.desks.restart()
        self.assertEqual(self.host('/lookup', session_id=self.session), record)
        self.assertEqual(self.host('/lookup', session_id=self.session, question_id=a), record['entries'][1])
        self.assertEqual(self.host('/lookup', session_id=self.session, question_id=b), record['entries'][0])
        self.reject(404, 'answer_not_found', self.host, '/lookup', session_id=self.session, question_id=c)
        self.reject(404, 'answer_not_found', self.host, '/lookup', session_id=self.session, question_id='unknown')

    def test_pending_reassignment_delays_close(self):
        bundle, (a, b) = self.prepare()
        self.desks.relay.arm('/internal/reassign', 'hold')
        pending = self.reassign(a)
        self.assertEqual(pending['status'], 'pending')
        self.assertEqual(self.host('/worklist', session_id=self.session, operation_id='r-A'), pending)
        self.reject(409, 'operation_conflict', self.reassign, b)
        self.reject(409, 'reassignment_pending', self.reassign, a, 'another')
        self.assertEqual(self.work()[a]['status'], 'pending')
        result = self.publish(bundle, 's-b', '甲', [(b, '独立回答 B')])
        self.assertEqual(result['outcomes'][0]['answer']['sequence'], 1)
        self.assertEqual(self.work()[b]['status'], 'answered')
        error = self.reject(409, 'pending_operations', self.host, '/close', session_id=self.session)
        self.assertEqual(error['operation_ids'], ['r-A'])
        self.reject(404, 'record_not_found', self.host, '/lookup', session_id=self.session)
        self.assertEqual(self.desks.relay.release()['result']['status'], 'reassigned')
        self.desks.restart()
        self.assertEqual(self.reassign(a)['status'], 'reassigned')
        done = self.host('/close', session_id=self.session)
        self.assertEqual([item['question_id'] for item in done['entries']], [b])
        self.assertEqual([item['question_id'] for item in done['unanswered']], [a])

    def test_pending_and_failed_refresh_keep_previous_index(self):
        bundle, (a, b) = self.prepare()
        previous = self.host('/close', session_id=self.session)
        self.desks.relay.arm('/internal/reassign', 'drop')
        self.assertEqual(self.reassign(a)['status'], 'pending')
        self.publish(bundle, 's-b', '甲', [(b, '新实发 B')])
        self.reject(409, 'pending_operations', self.host, '/close', session_id=self.session)
        self.assertEqual(self.host('/lookup', session_id=self.session), previous)
        self.assertEqual(self.reassign(a)['status'], 'reassigned')
        self.desks.relay.arm('/internal/publications', 'drop')
        self.reject(503, 'publication_unavailable', self.host, '/close', session_id=self.session)
        self.assertEqual(self.host('/lookup', session_id=self.session), previous)
        current = self.host('/close', session_id=self.session)
        self.assertEqual([(item['question_id'], item['text']) for item in current['entries']], [(b, '新实发 B')])
        self.assertEqual([item['question_id'] for item in current['unanswered']], [a])

    def test_unassigned_question_is_unanswered(self):
        bundle, (a, b, c) = self.prepare(3, assigned_count=2)
        self.assertEqual([item['question_id'] for item in self.host('/questions', session_id=self.session)['questions']], [a, b, c])
        self.assertEqual(set(self.work()), {a, b})
        self.publish(bundle, 's', '甲', [(b, 'B 原文'), (a, 'A 原文')])
        directory = self.host('/close', session_id=self.session)
        published_ids = [item['question_id'] for item in directory['entries']]
        unanswered_ids = [item['question_id'] for item in directory['unanswered']]
        self.assertEqual((published_ids, unanswered_ids), ([b, a], [c]))
        self.assertFalse(set(published_ids) & set(unanswered_ids))
        self.assertEqual(set(published_ids + unanswered_ids), {a, b, c})
        self.reject(404, 'session_not_found', self.host, '/close', session_id='unknown')

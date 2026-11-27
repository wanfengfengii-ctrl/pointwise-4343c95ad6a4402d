from tests.support import LectureCase


class TestPreparation(LectureCase):
    def test_identical_text_distinct_receipts(self):
        body = '如何报名下期讲座？'
        first = self.question('r01', body)
        second = self.question('r02', body)
        self.assertEqual((first['question_id'], first['sequence']), ('QH01/Q001', 1))
        self.assertEqual((second['question_id'], second['sequence']), ('QH01/Q002', 2))
        self.assertEqual(self.question('r01', body), first)
        self.reject(409, 'intake_conflict', self.question, 'r01', '换一个问题')
        self.reject(404, 'session_not_found', self.question, 'r00', body, 'unknown')
        self.reject(400, 'invalid_text', self.question, 'r03', '  ')
        self.desks.restart()
        self.assertEqual(self.host('/session', **self.session_data), self.session_data)
        self.reject(409, 'session_conflict', self.host, '/session',
                    **{**self.session_data, 'enablement': {'desk': '另一端'}})
        self.assertEqual(self.host('/session', **self.session_data), self.session_data)
        questions = self.host('/questions', session_id=self.session)['questions']
        self.assertEqual([(item['question_id'], item['text']) for item in questions],
                         [(first['question_id'], body), (second['question_id'], body)])
        single = self.host('/questions', session_id=self.session, question_id=second['question_id'])
        self.assertEqual(single, questions[1])
        self.assertEqual(self.question('r03', '讲义能否带走？')['sequence'], 3)

    def test_cross_session_bundle(self):
        a = self.question('r01', '原问甲')['question_id']
        b = self.question('r02', '原问乙')['question_id']
        self.host('/session', session_id='QH02', name='另一场讲座', enablement={})
        x = self.question('r01', '外场原问', 'QH02')['question_id']
        args = {'session_id': self.session, 'topic': {'topic_id': 'next', 'title': '原议题'}}
        preview = self.host('/bundle', **args, question_ids=[b, a])
        self.assertEqual([(item['question_id'], item['text'], item['position']) for item in preview['members']],
                         [(b, '原问乙', 1), (a, '原问甲', 2)])
        new_args = {**args, 'topic': {'topic_id': 'other', 'title': '未保存的议题'}}
        self.reject(400, 'foreign_member', self.host, '/bundle', **new_args, question_ids=[a, x])
        self.reject(400, 'duplicate_member', self.host, '/bundle', **new_args, question_ids=[a, a])
        self.reject(404, 'question_not_found', self.host, '/bundle', **new_args, question_ids=[a, 'unknown'])
        self.reject(404, 'bundle_not_found', self.host, '/preview', bundle_id='B-2')
        self.assertEqual(self.host('/preview', bundle_id=preview['bundle_id']), preview)
        new_args['topic']['title'] = '可保存的议题'
        accepted = self.host('/bundle', **new_args, question_ids=[a])
        self.assertEqual(accepted['bundle_id'], 'B-2')

    def test_initial_assignment_and_restart(self):
        bundle_id, originals = self.prepare(3)
        operation = {'bundle_id': bundle_id, 'operation_id': 'initial', 'responder': '甲'}
        first = self.host('/assign', **operation)
        self.assertEqual((first['status'], first['question_ids']), ('assigned', originals))
        host_items = self.host('/worklist', session_id=self.session)['items']
        responder_items = self.host('/worklist', session_id=self.session, responder='甲')['items']
        self.assertEqual(host_items, responder_items)
        self.assertEqual([(item['question_id'], item['status']) for item in host_items],
                         [(question_id, 'awaiting_answer') for question_id in originals])
        self.desks.restart()
        self.assertEqual(self.host('/assign', **operation), first)
        self.assertEqual(self.host('/worklist', session_id=self.session, operation_id='initial'), first)
        self.reject(409, 'operation_conflict', self.host, '/assign', **{**operation, 'responder': '乙'})
        self.reject(409, 'question_already_assigned', self.host, '/assign', **{**operation, 'operation_id': 'duplicate'})
        self.assertEqual(self.host('/worklist', session_id=self.session)['items'], host_items)

    def test_initial_assignment_lost_confirmation(self):
        a = self.question('r01', '可以带讲义吗？')['question_id']
        bundle = self.host('/bundle', session_id=self.session, topic={'topic_id': 'handouts', 'title': '讲义'},
                           question_ids=[a])['bundle_id']
        params = {'bundle_id': bundle, 'operation_id': 'initial', 'responder': '甲'}
        self.desks.relay.arm('/internal/assign', 'drop')
        self.assertEqual(self.host('/assign', **params)['status'], 'pending')
        self.assertEqual(self.work()[a]['status'], 'pending')
        self.desks.restart()
        verified = self.host('/worklist', session_id=self.session, operation_id='initial')
        self.assertEqual((verified['status'], verified['question_ids']), ('assigned', [a]))
        self.assertEqual(self.host('/assign', **params), verified)
        self.assertEqual(self.work()[a]['status'], 'awaiting_answer')
        self.reject(404, 'operation_not_found', self.host, '/worklist', session_id=self.session, operation_id='unknown')

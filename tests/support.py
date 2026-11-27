import unittest
from tempfile import TemporaryDirectory

from tests.transport import Desks
from wire import Fault, request_json


class LectureCase(unittest.TestCase):
    session = 'QH01'
    session_data = {'session_id': 'QH01', 'name': '青禾社区公益讲座', 'enablement': {'desk': '入口志愿台'}}

    def setUp(self):
        directory = TemporaryDirectory(prefix='qinghe-test-')
        self.addCleanup(directory.cleanup)
        self.desks = Desks(directory.name)
        self.addCleanup(self.desks.close)
        self.desks.restart()
        self.host('/session', **self.session_data)

    def host(self, path, **data):
        return request_json(self.desks.desk, path, data)

    def publish(self, bundle_id, submission_id, responder, drafts):
        data = {'bundle_id': bundle_id, 'submission_id': submission_id, 'responder': responder,
                'drafts': [{'question_id': question_id, 'text': body} for question_id, body in drafts]}
        return request_json(self.desks.relay_port, '/publish', data)

    def reassign(self, question_id, operation_id='r-A', new_responder='乙'):
        return self.host('/reassign', session_id=self.session, question_id=question_id,
                         operation_id=operation_id, new_responder=new_responder)

    def question(self, receipt_id, body, session_id=None):
        return self.host('/question', session_id=session_id or self.session, receipt_id=receipt_id, text=body)

    def prepare(self, count=2, assigned_count=None):
        bodies = ('如何报名下期讲座？', '如何报名下期讲座？', '讲义能否带走？')
        originals = [self.question(f'r{index:02d}', body)['question_id']
                     for index, body in enumerate(bodies[:count], 1)]
        scope = originals if assigned_count is None else originals[:assigned_count]
        preview = self.host('/bundle', session_id=self.session, topic={'topic_id': 'next', 'title': '下期活动'},
                            question_ids=scope)
        bundle_id = preview['bundle_id']
        result = self.host('/assign', bundle_id=bundle_id, operation_id='initial', responder='甲')
        self.assertEqual((result['status'], result['question_ids']), ('assigned', scope))
        return bundle_id, originals

    def work(self):
        view = self.host('/worklist', session_id=self.session)
        self.assertTrue(view['publication_checked'])
        return {item['question_id']: item for item in view['items']}

    def published(self):
        return request_json(self.desks.publication, '/internal/publications', {'session_id': self.session})['answers']

    def reject(self, status, code, call, *args, **kwargs):
        with self.assertRaises(Fault) as caught:
            call(*args, **kwargs)
        self.assertEqual(caught.exception.status, status)
        self.assertEqual(caught.exception.body['error'], code)
        return caught.exception.body

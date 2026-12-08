import copy
import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from app import make_handler
from scheduling.demo import demo
from scheduling.model import Invalid, conflicts, metrics, requirements, validate_project
from scheduling.moves import suggest_moves
from scheduling.storage import Store


def fixture():
    p = demo()
    p['groups'] = p['groups'][:2]
    p['settings']['days'] = [0, 1]
    p['streams'] = [dict(id='flow', name='Поток', group_ids=['g1', 'g2'])]
    p['plans'] = [dict(id='lecture-' + g, group_id=g, subject_id='sub1', count=1, stream_id='flow')
                  for g in ('g1', 'g2')]
    p['plans'].append(dict(id='practice', group_id='g2', subject_id='sub2', count=1))
    validate_project(p)
    reqs = requirements(p)
    lessons = [dict(r, day=0, slot_id='s1' if r.get('stream_id') else 's2',
                    teacher_id='t2' if r.get('stream_id') else 't1',
                    room_id='r2' if r.get('stream_id') else 'r1', locked=False) for r in reqs]
    return dict(id=1, project=p, lessons=lessons, metrics=metrics(p, lessons))


class MoveOptionsTests(unittest.TestCase):
    def test_suggestions_are_complete_valid_ranked_and_read_only(self):
        version = fixture()
        original = copy.deepcopy(version)
        lecture = next(l for l in version['lessons'] if l.get('stream_id'))
        result = suggest_moves(version, lecture['id'])
        self.assertTrue(result['complete'])
        self.assertTrue(result['options'])
        penalties = [o['penalty_delta'] for o in result['options']]
        self.assertEqual(penalties, sorted(penalties))
        for option in result['options']:
            self.assertNotEqual((option['day'], option['slot_id']), (0, 's1'))
            # The second member of the stream already has a practice here.
            self.assertNotEqual((option['day'], option['slot_id']), (0, 's2'))
            candidate = copy.deepcopy(version['lessons'])
            moved = next(l for l in candidate if l['id'] == lecture['id'])
            moved.update({k: option[k] for k in ('day', 'slot_id', 'teacher_id', 'room_id')})
            self.assertEqual(conflicts(version['project'], candidate), [])
            actual = metrics(version['project'], candidate)
            self.assertEqual(option['penalty_delta'], round(actual['penalty'] - version['metrics']['penalty'], 2))
        self.assertEqual(version, original)

    def test_teacher_availability_can_leave_no_direct_move(self):
        version = fixture()
        version['project']['teachers'][1]['availability'] = {'0': ['s1']}
        lecture = next(l for l in version['lessons'] if l.get('stream_id'))
        result = suggest_moves(version, lecture['id'])
        self.assertEqual(result['options'], [])
        self.assertTrue(result['complete'])

    def test_short_gap_requires_a_room_in_the_same_building(self):
        version = fixture()
        p = version['project']
        p['buildings'] = [dict(id='a', name='Ближний'), dict(id='b', name='Дальний')]
        for room in p['rooms']:
            room['building_id'] = 'b' if room['id'] == 'r2' else 'a'
        p['rooms'].append(dict(p['rooms'][1], id='near', name='Ближняя лекционная', building_id='a'))
        p['settings']['transfer_minutes'] = 60
        practice = next(l for l in version['lessons'] if not l.get('stream_id'))
        practice['slot_id'] = 's3'
        validate_project(p)
        version['metrics'] = metrics(p, version['lessons'])
        self.assertEqual(version['metrics']['hard_conflicts'], 0)
        lecture = next(l for l in version['lessons'] if l.get('stream_id'))
        result = suggest_moves(version, lecture['id'])
        between = next(o for o in result['options'] if (o['day'], o['slot_id']) == (0, 's2'))
        self.assertEqual(between['room_id'], 'near')

    def test_locked_unknown_and_unqualified_requests_rejected(self):
        version = fixture()
        lecture = next(l for l in version['lessons'] if l.get('stream_id'))
        with self.assertRaises(Invalid):
            suggest_moves(version, 'missing')
        with self.assertRaises(Invalid):
            suggest_moves(version, lecture['id'], 'missing')
        self.assertEqual(suggest_moves(version, lecture['id'], 't3')['options'], [])
        lecture['locked'] = True
        with self.assertRaisesRegex(Invalid, 'закрепление'):
            suggest_moves(version, lecture['id'])

    def test_budget_is_reported_without_claiming_no_possible_moves(self):
        version = fixture()
        lecture = next(l for l in version['lessons'] if l.get('stream_id'))
        # A domain exists, but no candidates can be evaluated within this budget.
        from unittest.mock import patch
        with patch('scheduling.moves.domains', return_value={lecture['id']: [dict(day=1, slot_id='s1', teacher_id='t2', room_id='r2')]}):
            result = suggest_moves(version, lecture['id'], seconds=0)
        self.assertFalse(result['complete'])
        self.assertEqual(result['options'], [])


class MoveOptionsHTTPTests(unittest.TestCase):
    def test_endpoint_does_not_save_and_rejects_outdated_versions(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / 'test.sqlite3')
            version = fixture()
            store.save_project(version['project'])
            saved = store.save_version(version)
            server = ThreadingHTTPServer(('127.0.0.1', 0), make_handler(store))
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                lesson = next(l for l in saved['lessons'] if l.get('stream_id'))
                request = Request(f'http://127.0.0.1:{server.server_port}/api/move-options',
                                  data=json.dumps({'id': lesson['id']}).encode(),
                                  headers={'Content-Type': 'application/json'})
                with urlopen(request) as response:
                    result = json.load(response)
                self.assertTrue(result['options'])
                self.assertEqual(store.version(), saved)
                project = store.project()
                project['settings']['weights']['windows'] = 1
                store.save_project(project)
                with self.assertRaises(HTTPError) as rejected:
                    urlopen(request)
                self.assertEqual(rejected.exception.code, 400)
                rejected.exception.close()
            finally:
                server.shutdown()
                server.server_close()
                worker.join()

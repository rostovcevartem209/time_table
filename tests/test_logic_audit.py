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
from scheduling.engine import CannotSchedule, domains, generate
from scheduling.exports import rows
from scheduling.model import Invalid, conflicts, lesson_groups, metrics, requirements, validate_project
from scheduling.storage import Store


def stream_project():
    p = demo()
    p['groups'] = p['groups'][:2]
    p['streams'] = [dict(id='flow', name='Общий поток', group_ids=['g1', 'g2'])]
    p['settings']['require_stream_lectures'] = True
    p['plans'] = [dict(id='lecture-' + gid, group_id=gid, subject_id='sub1', count=1, stream_id='flow')
                  for gid in ('g1', 'g2')]
    p['plans'] += [dict(id='practice-' + gid, group_id=gid, subject_id='sub2', count=1)
                   for gid in ('g1', 'g2')]
    return p


def one_lesson():
    p = demo()
    p['groups'] = p['groups'][:1]
    p['plans'] = [dict(id='single', group_id='g1', subject_id='sub1', count=1)]
    p['settings'].update(days=[0], weights=dict(windows=0, balance=0, preferences=10, late=0, consecutive=0))
    p['teachers'][1].update(availability=None, preferred=['0:s3'], undesired=['0:s1'])
    p['subjects'][0]['room_ids'] = ['r2']
    return p


class StreamLogicTests(unittest.TestCase):
    def test_shared_lecture_is_one_event_with_full_capacity(self):
        p = stream_project()
        validate_project(p)
        reqs = requirements(p)
        self.assertEqual(len(reqs), 3)
        lecture = next(r for r in reqs if r.get('stream_id'))
        self.assertEqual(lesson_groups(lecture), ['g1', 'g2'])
        options = domains(p, reqs)[lecture['id']]
        self.assertEqual({c['room_id'] for c in options}, {'r2'})
        for algorithm in ('genetic', 'multiagent'):
            result = generate(p, algorithm, attempts=4, generations=1, time_limit=3)
            self.assertEqual(conflicts(p, result['lessons']), [])
            self.assertEqual(result['metrics']['group_lesson_count'], 4)
            self.assertEqual(result['metrics']['scheduled_events'], 3)
            self.assertEqual(sum(bool(l.get('stream_id')) for l in result['lessons']), 1)
            self.assertEqual(result['metrics']['average_daily'], .4)

    def test_second_group_collision_and_tampered_members_detected(self):
        p = stream_project()
        reqs = requirements(p)
        shared = next(r for r in reqs if r.get('stream_id'))
        other = next(r for r in reqs if r['group_id'] == 'g2' and not r.get('stream_id'))
        lecture = dict(shared, day=0, slot_id='s1', teacher_id='t2', room_id='r2', locked=False)
        practice = dict(other, day=0, slot_id='s1', teacher_id='t1', room_id='r1', locked=False)
        errors = conflicts(p, [lecture, practice], False)
        collision = next(e for e in errors if 'Конфликт группы' in e)
        self.assertIn(p['groups'][1]['name'], collision)
        self.assertIn(p['subjects'][0]['name'], collision)
        self.assertIn(p['subjects'][1]['name'], collision)
        self.assertIn(p['slots'][0]['start'], collision)
        self.assertNotIn(shared['id'], collision)
        self.assertNotIn(other['id'], collision)
        lecture['group_ids'] = ['g1']
        self.assertTrue(any('Состав групп' in e for e in conflicts(p, [lecture], False)))

    def test_capacity_counts_all_students(self):
        p = stream_project()
        shared = next(r for r in requirements(p) if r.get('stream_id'))
        lesson = dict(shared, day=0, slot_id='s1', teacher_id='t2', room_id='r1')
        self.assertTrue(any('53 студентов' in e for e in conflicts(p, [lesson], False)))

    def test_stream_requires_common_availability(self):
        p = stream_project()
        p['groups'][0]['availability'] = {'0': ['s1']}
        p['groups'][1]['availability'] = {'0': ['s2']}
        for algorithm in ('genetic', 'multiagent'):
            with self.assertRaisesRegex(CannotSchedule, 'нет подходящих'):
                generate(p, algorithm, time_limit=1)

    def test_invalid_stream_definitions_rejected(self):
        for mutation, message in [
            (lambda p: p['streams'][0].update(group_ids=['g1']), 'минимум две'),
            (lambda p: p['streams'][0].update(group_ids=['g1', 'missing']), 'отсутствующую группу'),
            (lambda p: p['plans'][1].update(count=2), 'одинаковую нагрузку'),
            (lambda p: p['plans'][0].pop('stream_id'), 'Лекция должна'),
            (lambda p: p['plans'][2].update(stream_id='flow'), 'для лекций')]:
            with self.subTest(message=message):
                p = stream_project()
                mutation(p)
                with self.assertRaisesRegex(Invalid, message):
                    validate_project(p)

    def test_conflicting_teacher_and_room_assignments_rejected(self):
        p = stream_project()
        substitute = copy.deepcopy(p['teachers'][1])
        substitute['id'] = 'substitute'
        p['teachers'].append(substitute)
        p['subjects'][0]['teacher_ids'].append('substitute')
        p['plans'][0]['teacher_ids'] = ['t2']
        p['plans'][1]['teacher_ids'] = ['substitute']
        with self.assertRaisesRegex(Invalid, 'нет общих'):
            validate_project(p)

    def test_stream_preserved_by_any_member_and_exported_once(self):
        p = stream_project()
        result = generate(p, attempts=4, generations=1, time_limit=3)
        old = next(l for l in result['lessons'] if l.get('stream_id'))
        new = generate(p, existing=result['lessons'], preserve_groups=['g2'], seed=8,
                       attempts=4, generations=1, time_limit=3)
        self.assertEqual(next(l for l in new['lessons'] if l.get('stream_id')), old)
        version = dict(result, project=p)
        group_rows = rows(version, 'group', 'g2')
        self.assertEqual(len(group_rows), 3)
        lecture_rows = [r for r in group_rows if r[5] == 'Лекция']
        self.assertEqual(len(lecture_rows), 1)
        self.assertIn('ИВТ-22', lecture_rows[0][3])
        self.assertEqual(len(rows(version, 'teacher', 't2')), 2)

    def test_teacher_daily_and_weekly_count_shared_event_once(self):
        p = stream_project()
        p['teachers'][1].update(max_daily=1, max_weekly=1)
        result = generate(p, attempts=4, generations=1, time_limit=3)
        self.assertEqual(conflicts(p, result['lessons']), [])
        self.assertEqual(sum(l['teacher_id'] == 't2' for l in result['lessons']), 1)
        for plan in p['plans'][:2]:
            plan['count'] = 2
        for algorithm in ('genetic', 'multiagent'):
            with self.assertRaises(CannotSchedule):
                generate(p, algorithm, attempts=4, generations=1, time_limit=.2)


class RuleAndPreferenceTests(unittest.TestCase):
    def test_saturday_is_used_when_allowed_and_available(self):
        p = one_lesson()
        p['teachers'][1].update(availability={'5': ['s1']}, preferred=[], undesired=[])
        for algorithm in ('genetic', 'multiagent'):
            with self.assertRaisesRegex(CannotSchedule, 'нет подходящих'):
                generate(p, algorithm, time_limit=1)
            p['settings']['days'] = [0, 5]
            result = generate(p, algorithm, attempts=4, generations=1, time_limit=2)
            self.assertEqual({l['day'] for l in result['lessons']}, {5})
            self.assertEqual(conflicts(p, result['lessons']), [])
            p['settings']['days'] = [0]

    def test_new_workday_does_not_override_hard_availability(self):
        p = one_lesson()
        p['settings']['days'] = [5]
        p['teachers'][1]['availability'] = {'0': ['s1']}
        with self.assertRaises(CannotSchedule):
            generate(p, time_limit=1)

    def test_preferred_time_wins_and_is_not_a_hard_requirement(self):
        for algorithm in ('genetic', 'multiagent'):
            p = one_lesson()
            result = generate(p, algorithm, attempts=4, generations=1, time_limit=2)
            self.assertEqual(result['lessons'][0]['slot_id'], 's3')
            self.assertEqual(result['metrics']['undesired'], 0)
            p['teachers'][1]['availability'] = {'0': ['s1']}
            result = generate(p, algorithm, attempts=4, generations=1, time_limit=2)
            self.assertEqual(result['metrics']['hard_conflicts'], 0)
            self.assertEqual(result['metrics']['undesired'], 1)

    def test_preference_weight_changes_penalty_exactly_once(self):
        p = one_lesson()
        req = requirements(p)[0]
        lesson = dict(req, day=0, slot_id='s1', teacher_id='t2', room_id='r2')
        first = metrics(p, [lesson])
        self.assertEqual(first['undesired'], 1)
        self.assertEqual(first['penalty'], 10)
        p['settings']['weights']['preferences'] = 0
        self.assertEqual(metrics(p, [lesson])['penalty'], 0)

    def test_conflicting_wishes_rejected(self):
        p = one_lesson()
        p['teachers'][1]['undesired'] = ['0:s3']
        with self.assertRaisesRegex(Invalid, 'одновременно'):
            validate_project(p)

    def test_transfer_change_changes_feasibility(self):
        p = demo()
        p['groups'] = p['groups'][:1]
        p['plans'] = [dict(id='a', group_id='g1', subject_id='sub1', count=1),
                      dict(id='b', group_id='g1', subject_id='sub2', count=1)]
        p['buildings'] = [dict(id='a', name='А'), dict(id='b', name='Б')]
        p['rooms'][0]['building_id'] = 'a'
        p['rooms'][1]['building_id'] = 'b'
        p['subjects'][0]['room_ids'] = ['r2']
        p['subjects'][1]['room_ids'] = ['r1']
        p['settings'].update(days=[0], transfer_minutes=0)
        p['groups'][0]['availability'] = {'0': ['s1', 's2']}
        for algorithm in ('genetic', 'multiagent'):
            result = generate(p, algorithm, attempts=4, generations=1, time_limit=2)
            p['settings']['transfer_minutes'] = 60
            self.assertTrue(any('перехода группы' in e for e in conflicts(p, result['lessons'])))
            with self.assertRaises(CannotSchedule):
                generate(p, algorithm, attempts=4, generations=1, time_limit=.2)
            p['groups'][0]['availability'] = {'0': ['s1', 's3']}
            result = generate(p, algorithm, attempts=4, generations=1, time_limit=2)
            self.assertEqual(conflicts(p, result['lessons']), [])
            p['groups'][0]['availability'] = {'0': ['s1', 's2']}
            p['settings']['transfer_minutes'] = 0


class HTTPRuleAuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.temp.name) / 'audit.sqlite3')
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), make_handler(self.store))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f'http://127.0.0.1:{self.server.server_port}/api/'

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.temp.cleanup()

    def request(self, path, body=None):
        req = Request(self.base + path, data=json.dumps(body).encode() if body is not None else None,
                      headers={'Content-Type': 'application/json'})
        with urlopen(req, timeout=10) as response:
            return json.load(response)

    def test_saved_rules_persist_and_old_version_is_marked(self):
        p = one_lesson()
        self.request('project', {'project': p})
        current = self.request('generate', {'time_limit': 2, 'attempts': 4, 'generations': 1})['state']['current']
        p['settings']['days'] = [5]
        p['teachers'][1].update(availability={'5': ['s2']}, preferred=['5:s2'], undesired=[])
        state = self.request('project', {'project': p})['state']
        self.assertTrue(state['current_outdated'])
        self.assertTrue(state['current_rule_errors'])
        self.assertEqual(state['current'], current)
        with self.assertRaises(HTTPError) as error:
            self.request('move', dict(current['lessons'][0], allow_soft=True))
        error.exception.close()
        rebuilt = self.request('generate', {'time_limit': 2, 'attempts': 4, 'generations': 1})['state']
        self.assertFalse(rebuilt['current_outdated'])
        self.assertEqual(rebuilt['current']['lessons'][0]['day'], 5)
        self.assertEqual(Store(self.store.path).state(), rebuilt)

    def test_shared_manual_move_updates_the_single_event_for_all_groups(self):
        p = stream_project()
        self.request('project', {'project': p})
        version = self.request('generate', {'time_limit': 2, 'attempts': 4, 'generations': 1})['state']['current']
        lecture = next(l for l in version['lessons'] if l.get('stream_id'))
        for day in p['settings']['days']:
            for slot in p['slots']:
                candidate = copy.deepcopy(version['lessons'])
                changed = next(l for l in candidate if l['id'] == lecture['id'])
                changed.update(day=day, slot_id=slot['id'])
                if (day, slot['id']) != (lecture['day'], lecture['slot_id']) and not conflicts(p, candidate):
                    saved = self.request('move', dict(lecture, day=day, slot_id=slot['id'], allow_soft=True))['state']['current']
                    self.assertEqual(len(saved['lessons']), 3)
                    self.assertEqual(next(l for l in saved['lessons'] if l['id'] == lecture['id'])['group_ids'], ['g1', 'g2'])
                    self.assertEqual(len(rows(saved, 'group', 'g2')), 3)
                    return
        self.fail('No valid shared lecture move found')


if __name__ == '__main__':
    unittest.main()

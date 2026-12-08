import copy
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from scheduling.demo import demo
from scheduling.engine import Cancelled, generate
from scheduling.jobs import GenerationJobs
from scheduling.model import Invalid, conflicts, requirements, validate_project
from scheduling.storage import Store
from scheduling.university import university_demo


class UniversityTests(unittest.TestCase):
    def test_faculty_references_and_legacy_projects(self):
        validate_project(demo())
        project = university_demo(1)
        validate_project(project)
        project['groups'][0]['department_id'] = 'd1'
        with self.assertRaisesRegex(Invalid, 'другому факультету'):
            validate_project(project)
        project['groups'][0]['department_id'] = 'missing'
        with self.assertRaisesRegex(Invalid, 'кафедра'):
            validate_project(project)

    def test_large_fixture_has_shared_resources(self):
        project = university_demo()
        self.assertEqual(len(project['faculties']), 6)
        self.assertEqual(len(project['groups']), 360)
        self.assertEqual(len(requirements(project)), 5400)
        common = [p for p in project['plans'] if p['subject_id'] == 's0-cohort0']
        self.assertEqual(len(common), 6)
        self.assertEqual(project['subjects'][0]['teacher_ids'], ['shared-0'])

    def test_cross_faculty_conflict_is_global(self):
        project = university_demo(1)
        reqs = requirements(project)
        first = next(r for r in reqs if r['group_id'] == 'f0-g0')
        second = next(r for r in reqs if r['group_id'] == 'f1-g0')
        lessons = [{**r, 'day': 0, 'slot_id': 's1', 'teacher_id': 'shared-0',
                    'room_id': 'r0-0', 'locked': False} for r in (first, second)]
        errors = conflicts(project, lessons, complete=False)
        self.assertTrue(any('Конфликт преподавателя' in e for e in errors))
        self.assertTrue(any('Конфликт аудитории' in e for e in errors))

    def test_travel_checked_for_group_and_teacher(self):
        project = university_demo(1)
        project['buildings'].append({'id': 'other', 'name': 'Другой корпус'})
        project['rooms'][1]['building_id'] = 'other'
        project['settings']['transfer_minutes'] = 20
        reqs = requirements(project)
        lessons = [{**reqs[i], 'day': 0, 'slot_id': f's{i+1}',
                    'teacher_id': 'shared-0', 'room_id': f'r0-{i}', 'locked': False}
                   for i in range(2)]
        errors = conflicts(project, lessons, complete=False)
        self.assertTrue(any('перехода группы' in e for e in errors))
        self.assertTrue(any('перехода преподавателя' in e for e in errors))
        project['settings']['transfer_minutes'] = 10
        self.assertFalse(any('перехода' in e for e in conflicts(project, lessons, False)))
        project['settings']['transfer_minutes'] = 20
        lessons[1]['room_id'] = 'r0-0'
        self.assertFalse(any('перехода' in e for e in conflicts(project, lessons, False)))

    def test_engine_respects_building_changes_and_shared_resources(self):
        project = university_demo(1)
        project['buildings'].append({'id': 'other', 'name': 'Другой корпус'})
        for room in project['rooms'][2:]:
            room['building_id'] = 'other'
        for algorithm in ('genetic', 'multiagent'):
            result = generate(project, algorithm, attempts=4, generations=1, time_limit=5)
            self.assertEqual(len(result['lessons']), 90)
            self.assertEqual(conflicts(project, result['lessons']), [])

    def test_engine_cancellation_during_search(self):
        event = threading.Event()
        def progress(**values):
            if values['stage'] == 'Индексирование ограничений':
                event.set()
        with self.assertRaises(Cancelled):
            generate(demo(), progress=progress, cancelled=event.is_set)


class JobTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.temp.name) / 'jobs.sqlite3')
        self.lock = threading.RLock()
        self.jobs = GenerationJobs(self.store, self.lock)

    def tearDown(self):
        self.temp.cleanup()

    def finish(self, job):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            status = self.jobs.status(job['id'])
            if status['status'] not in ('running', 'cancelling') and 'finished' in status:
                return status
            time.sleep(.01)
        self.fail('Background generation did not finish')

    def test_background_comparison_publishes_complete_versions(self):
        status = self.finish(self.jobs.start({'compare': True, 'time_limit': 3}))
        self.assertEqual(status['status'], 'complete', status)
        self.assertEqual(len(status['results']), 2)
        self.assertEqual(status['placed'], len(requirements(self.store.project())))
        self.assertEqual(status['total'], status['placed'])
        self.assertEqual(len(self.store.versions()), 2)
        self.assertNotIn('snapshot', status)
        for result in status['results']:
            self.assertNotIn('lessons', result['version'])
            version = self.store.version(result['version']['id'])
            self.assertEqual(conflicts(version['project'], version['lessons']), [])

    def test_cancel_and_reject_duplicate_job_without_saving(self):
        entered = threading.Event()
        def slow_generate(*args, **kwargs):
            entered.set()
            while not kwargs['cancelled']():
                time.sleep(.005)
            raise Cancelled('cancelled')
        with patch('scheduling.jobs.generate', side_effect=slow_generate):
            job = self.jobs.start({})
            self.assertTrue(entered.wait(2))
            with self.assertRaisesRegex(Invalid, 'уже выполняется'):
                self.jobs.start({})
            self.jobs.cancel(job['id'])
            self.assertEqual(self.finish(job)['status'], 'cancelled')
        self.assertEqual(self.store.versions(), [])

    def test_changed_project_does_not_publish_stale_result(self):
        entered, release = threading.Event(), threading.Event()
        result = generate(self.store.project(), attempts=4, generations=1, time_limit=3)
        def slow_generate(*args, **kwargs):
            entered.set()
            release.wait(3)
            return copy.deepcopy(result)
        with patch('scheduling.jobs.generate', side_effect=slow_generate):
            job = self.jobs.start({})
            self.assertTrue(entered.wait(2))
            project = self.store.project()
            project['groups'][0]['name'] = 'Изменённая группа'
            with self.lock:
                self.store.save_project(project)
            release.set()
            status = self.finish(job)
            self.assertEqual(status['status'], 'failed')
            self.assertIn('изменились', status['error'])
        self.assertEqual(self.store.versions(), [])

    def test_nonfinite_budget_rejected(self):
        for value in (float('nan'), float('inf')):
            with self.assertRaises(Invalid):
                self.jobs.start({'time_limit': value})


if __name__ == '__main__':
    unittest.main()

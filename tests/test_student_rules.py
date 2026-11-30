import copy
import unittest
from collections import Counter

from scheduling.demo import demo
from scheduling.engine import CannotSchedule, generate
from scheduling.exports import rows, ical_bytes
from scheduling.model import Invalid, conflicts, metrics, requirements, validate_project
from scheduling.student_rules import effective_days, meal_possible, weekly_workload


def simple_project(count=2):
    p = demo()
    p['groups'] = p['groups'][:1]
    p['plans'] = [dict(id='p', group_id='g1', subject_id='sub1', count=count)]
    p['subjects'][0].update(room_type='', equipment=[], teacher_ids=['t2', 't4'])
    p['teachers'].append(dict(id='t4', name='Другой преподаватель', max_daily=4, subject_ids=['sub1']))
    return p


def subgroup_project():
    p = simple_project()
    p['groups'][0]['subgroups'] = [dict(id='a', name='Первая', size=13), dict(id='b', name='Вторая', size=12)]
    p['plans'] = [dict(id='p-' + sid, group_id='g1', subject_id='sub1', subgroup_id=sid, count=1) for sid in ('a', 'b')]
    return p


class DistributionTests(unittest.TestCase):
    def test_every_workday_has_two_to_four_pairs(self):
        p = simple_project(13)
        p['settings'].update(require_all_days=True, min_group_daily=2, max_group_daily_hours=8, target_group_daily=3)
        for algorithm in ('genetic', 'multiagent'):
            result = generate(p, algorithm, attempts=4, generations=1, time_limit=3)
            counts = Counter(l['day'] for l in result['lessons'])
            self.assertEqual(set(counts), set(range(5)))
            self.assertTrue(all(2 <= count <= 4 for count in counts.values()))
            self.assertFalse(conflicts(p, result['lessons']))
            altered = copy.deepcopy(result['lessons'])
            sparse = next(d for d, count in counts.items() if count == 2)
            target = next(d for d, count in counts.items() if d != sparse and count < 4)
            lesson = next(l for l in altered if l['day'] == sparse)
            lesson.update(day=target, slot_id=next(s['id'] for s in p['slots'] if not any(l['day'] == target and l['slot_id'] == s['id'] for l in altered)))
            self.assertTrue(any('не менее 2' in e for e in conflicts(p, altered)))

    def test_insufficient_load_has_an_actionable_error(self):
        p = simple_project(9)
        p['settings'].update(require_all_days=True, min_group_daily=2)
        with self.assertRaisesRegex(CannotSchedule, 'увеличить учебную нагрузку'):
            generate(p, time_limit=1)
        p['settings']['require_all_days'] = False
        self.assertFalse(conflicts(p, generate(p, attempts=4, generations=1, time_limit=2)['lessons']))

    def test_building_required_when_enabled(self):
        p = simple_project()
        p['settings']['require_room_buildings'] = True
        with self.assertRaisesRegex(Invalid, 'укажите корпус'):
            validate_project(p)
        p['buildings'] = [dict(id='main', name='Главный')]
        for room in p['rooms']:
            room['building_id'] = 'main'
        validate_project(p)


class TravelWindowTests(unittest.TestCase):
    def test_only_minimal_trip_window_is_exempt(self):
        p = simple_project()
        p['buildings'] = [dict(id=b, name=b) for b in ('gast', 'bm')]
        p['rooms'][0]['building_id'] = 'gast'
        p['rooms'][1]['building_id'] = 'bm'
        p['settings'].update(transfer_minutes=60)
        first, second = requirements(p)
        lessons = [dict(first, day=0, slot_id='s3', teacher_id='t2', room_id='r1'),
                   dict(second, day=0, slot_id='s5', teacher_id='t2', room_id='r2')]
        result = metrics(p, lessons)
        self.assertEqual((result['student_windows'], result['student_transfer_windows'], result['student_total_windows']), (0, 1, 1))
        lessons[0]['slot_id'] = 's1'
        lessons[1]['slot_id'] = 's4'
        result = metrics(p, lessons)
        self.assertEqual((result['student_windows'], result['student_transfer_windows'], result['student_total_windows']), (1, 1, 2))
        lessons[1]['room_id'] = 'r1'
        result = metrics(p, lessons)
        self.assertEqual((result['student_windows'], result['student_transfer_windows']), (2, 0))


class SubgroupTests(unittest.TestCase):
    def test_parallel_subgroups_and_capacity(self):
        p = subgroup_project()
        p['rooms'][0]['capacity'] = 13
        p['rooms'][1]['capacity'] = 12
        first, second = requirements(p)
        lessons = [dict(first, day=0, slot_id='s1', teacher_id='t2', room_id='r1'),
                   dict(second, day=0, slot_id='s1', teacher_id='t4', room_id='r2')]
        self.assertFalse(conflicts(p, lessons))
        self.assertIn('Первая', rows(dict(project=p, lessons=lessons))[1][3])
        for algorithm in ('genetic', 'multiagent'):
            result = generate(p, algorithm, attempts=4, generations=1, time_limit=2)
            self.assertFalse(conflicts(p, result['lessons']))
        lessons[1]['subgroup_id'] = 'a'
        self.assertTrue(any('Состав групп' in e for e in conflicts(p, lessons)))

    def test_whole_group_blocks_both_subgroups(self):
        p = subgroup_project()
        p['plans'].append(dict(id='whole', group_id='g1', subject_id='sub2', count=1))
        reqs = requirements(p)
        lessons = [dict(reqs[0], day=0, slot_id='s1', teacher_id='t2', room_id='r2'),
                   dict(reqs[2], day=0, slot_id='s1', teacher_id='t1', room_id='r1')]
        self.assertTrue(any('Конфликт группы' in e for e in conflicts(p, lessons, complete=False)))
        p['settings'].update(days=[0, 1], max_group_daily_hours=2)
        for algorithm in ('genetic', 'multiagent'):
            result = generate(p, algorithm, attempts=4, generations=1, time_limit=3)
            self.assertFalse(conflicts(p, result['lessons']))

    def test_workload_is_per_student_and_includes_non_contact_hours(self):
        p = subgroup_project()
        p['plans'][0]['self_study_hours'] = 4
        p['plans'][1]['practice_hours'] = 1
        load = weekly_workload(p)
        self.assertEqual(load['g1::a']['total_hours'], 6)
        self.assertEqual(load['g1::b']['total_hours'], 3)
        p['settings']['max_group_weekly_hours'] = 5
        with self.assertRaisesRegex(Invalid, 'полная недельная нагрузка'):
            validate_project(p)
        p['settings']['max_group_weekly_hours'] = 6
        validate_project(p)

    def test_subgroup_validation_and_overlap(self):
        p = subgroup_project()
        p['groups'][0]['subgroups'][0]['size'] = 14
        with self.assertRaisesRegex(Invalid, 'Сумма'):
            validate_project(p)
        p = subgroup_project()
        p['plans'].append(dict(id='whole', group_id='g1', subject_id='sub1', count=1))
        with self.assertRaisesRegex(Invalid, 'одновременно'):
            validate_project(p)


class MealTests(unittest.TestCase):
    def test_trip_does_not_count_as_meal(self):
        settings = dict(meal_break_minutes=20, meal_window_start='12:30', meal_window_end='13:30')
        routes = {('bm', 'gast'): 60}
        intervals = [(660, 750, 'gast'), (810, 900, 'bm')]
        self.assertFalse(meal_possible(intervals, settings, 0, routes))
        settings['meal_window_end'] = '13:50'
        intervals[1] = (830, 920, 'bm')
        self.assertTrue(meal_possible(intervals, settings, 0, routes))

    def test_generation_leaves_a_continuous_meal_break(self):
        p = simple_project(3)
        p['slots'] = [dict(id=sid, name=sid, start=a, end=b) for sid, a, b in [
            ('s1', '11:30', '13:00'), ('s2', '13:10', '14:40'), ('s3', '14:50', '16:20'), ('s4', '17:00', '18:30')]]
        for teacher in p['teachers']:
            teacher.update(availability=None, preferred=[], undesired=[])
        p['subjects'][0]['teacher_ids'] = ['t2']
        p['settings'].update(days=[0], meal_break_minutes=20, meal_window_start='12:00', meal_window_end='16:00')
        bad = [dict(r, day=0, slot_id='s' + str(i+1), teacher_id='t2', room_id='r2') for i, r in enumerate(requirements(p))]
        self.assertTrue(any('питание' in e for e in conflicts(p, bad)))
        for algorithm in ('genetic', 'multiagent'):
            result = generate(p, algorithm, attempts=4, generations=1, time_limit=2)
            self.assertIn('s4', {l['slot_id'] for l in result['lessons']})
            self.assertFalse(conflicts(p, result['lessons']))


class CalendarTests(unittest.TestCase):
    def test_actual_dates_skip_holidays_without_week_parity(self):
        p = simple_project(1)
        p['settings'].update(days=[0], period_start='2026-10-05', period_end='2026-10-19', non_teaching_dates=['2026-10-12'])
        lesson = dict(requirements(p)[0], day=0, slot_id='s1', teacher_id='t2', room_id='r2')
        raw = ical_bytes(dict(id=1, project=p, lessons=[lesson])).decode()
        self.assertEqual(raw.count('BEGIN:VEVENT'), 2)
        self.assertIn('20261005T093000', raw)
        self.assertIn('20261019T093000', raw)
        self.assertNotIn('20261012T', raw)
        self.assertIn('TZID=Europe/Moscow', raw)
        self.assertTrue(all(len(line.encode()) <= 75 for line in raw.split('\r\n')))

    def test_cancelled_only_occurrence_disables_template_weekday(self):
        p = simple_project(1)
        p['settings'].update(days=[0, 1], period_start='2026-10-05', period_end='2026-10-06', non_teaching_dates=['2026-10-05'])
        self.assertEqual(effective_days(p), [1])
        result = generate(p, attempts=4, generations=1, time_limit=2)
        self.assertEqual({l['day'] for l in result['lessons']}, {1})
        p['settings']['non_teaching_dates'].append('2026-10-06')
        with self.assertRaisesRegex(Invalid, 'нет доступных'):
            validate_project(p)

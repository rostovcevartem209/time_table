import copy
import unittest

from scheduling.demo import demo
from scheduling.engine import CannotSchedule, generate
from scheduling.model import Invalid, conflicts, requirements, transfer_conflict, travel_times, validate_project


def campus_project():
    p = demo()
    p['buildings'] = [dict(id=b, name=b) for b in ('gast', 'lens', 'bm')]
    for room, building in zip(p['rooms'], ('gast', 'lens', 'bm')):
        room['building_id'] = building
    p['groups'] = p['groups'][:1]
    p['plans'] = [dict(id='p', group_id='g1', subject_id='sub1', count=2)]
    p['subjects'][0].update(room_ids=['r1', 'r2', 'r3'], room_type='', equipment=[])
    p['settings'].update(days=[0], transfer_minutes=0, max_group_daily_hours=8,
                         building_transfers=[dict(from_id='gast', to_id='lens', minutes=10),
                                             dict(from_id='gast', to_id='bm', minutes=60),
                                             dict(from_id='lens', to_id='bm', minutes=60)])
    return p


class CampusRulesTests(unittest.TestCase):
    def test_guap_slots(self):
        self.assertEqual([(s['start'], s['end']) for s in demo()['slots']], [
            ('09:30', '11:00'), ('11:10', '12:40'), ('13:00', '14:30'),
            ('15:10', '16:40'), ('17:00', '18:30'), ('18:40', '20:10'), ('20:20', '21:50')])

    def test_route_boundaries_and_symmetry(self):
        p = campus_project()
        routes = travel_times(p['settings'])
        for a, b, gap, expected in [('gast', 'lens', 10, False), ('gast', 'lens', 9, True),
                                     ('gast', 'bm', 40, True), ('lens', 'bm', 59, True),
                                     ('lens', 'bm', 60, False), ('bm', 'bm', 0, False)]:
            for origin, target in [(a, b), (b, a)]:
                self.assertEqual(transfer_conflict((0, 90, origin), (90 + gap, 180 + gap, target), 0, routes), expected)

    def test_actual_transfer_rejects_adjacent_bm_but_accepts_neighbor_and_window(self):
        p = campus_project()
        reqs = requirements(p)
        lessons = [dict(r, day=0, slot_id=sid, teacher_id='t2', room_id=rid)
                   for r, sid, rid in zip(reqs, ('s3', 's4'), ('r1', 'r2'))]
        self.assertFalse(conflicts(p, lessons))
        lessons[1]['room_id'] = 'r3'
        self.assertTrue(any('перехода' in e for e in conflicts(p, lessons)))
        lessons[1]['slot_id'] = 's5'
        self.assertFalse(conflicts(p, lessons))

    def test_both_algorithms_leave_a_window_for_bm(self):
        for algorithm in ('genetic', 'multiagent'):
            p = campus_project()
            p['slots'] = p['slots'][2:5]
            for t in p['teachers']:
                t.update(availability=None, preferred=[], undesired=[])
            p['subjects'][0]['room_ids'] = ['r1', 'r3']
            p['rooms'][0]['availability'] = {'0': ['s3']}
            p['rooms'][2]['availability'] = {'0': ['s4', 's5']}
            req = requirements(p)[0]
            locked = dict(req, day=0, slot_id='s3', teacher_id='t2', room_id='r1', locked=True)
            result = generate(p, algorithm, existing=[locked], attempts=4, generations=1, time_limit=3)
            self.assertEqual({l['slot_id'] for l in result['lessons']}, {'s3', 's5'})
            self.assertFalse(conflicts(p, result['lessons']))

    def test_daily_academic_hours_are_hard_for_both_algorithms(self):
        p = campus_project()
        p['settings'].update(days=[0, 1], max_group_daily_hours=2)
        for algorithm in ('genetic', 'multiagent'):
            result = generate(p, algorithm, attempts=4, generations=1, time_limit=3)
            self.assertEqual({l['day'] for l in result['lessons']}, {0, 1})
            lessons = copy.deepcopy(result['lessons'])
            lessons[1].update(day=lessons[0]['day'], slot_id='s5')
            self.assertTrue(any('академических' in e for e in conflicts(p, lessons)))
        p['settings']['days'] = [0]
        with self.assertRaises(CannotSchedule):
            generate(p, attempts=4, generations=1, time_limit=1)
        p['settings']['max_group_daily_hours'] = 0
        self.assertFalse(conflicts(p, generate(p, attempts=4, generations=1, time_limit=2)['lessons']))

    def test_invalid_routes_and_caps(self):
        for change in ('duplicate', 'unknown', 'negative', 'boolean', 'hours'):
            p = campus_project()
            if change == 'duplicate':
                p['settings']['building_transfers'].append(dict(from_id='lens', to_id='gast', minutes=10))
            elif change == 'unknown':
                p['settings']['building_transfers'][0]['from_id'] = 'missing'
            elif change == 'hours':
                p['settings']['max_group_daily_hours'] = True
            else:
                p['settings']['building_transfers'][0]['minutes'] = -1 if change == 'negative' else True
            with self.assertRaises(Invalid):
                validate_project(p)

    def test_guap_slot_validation(self):
        p = campus_project()
        p['settings']['guap_contact_rules'] = True
        validate_project(p)
        p['slots'][0]['end'] = '11:01'
        with self.assertRaisesRegex(Invalid, '90'):
            validate_project(p)
        p['slots'][0]['end'] = '11:00'
        p['slots'][1]['start'] = '11:04'
        p['slots'][1]['end'] = '12:34'
        with self.assertRaisesRegex(Invalid, '5 минут'):
            validate_project(p)

    def test_shared_lecture_daily_load_counts_each_member(self):
        from test_logic_audit import stream_project
        p = stream_project()
        p['settings'].update(days=[0, 1], max_group_daily_hours=2)
        for algorithm in ('genetic', 'multiagent'):
            result = generate(p, algorithm, attempts=4, generations=1, time_limit=3)
            self.assertFalse(conflicts(p, result['lessons']))
            for gid in ('g1', 'g2'):
                self.assertEqual(len({l['day'] for l in result['lessons'] if gid in l.get('group_ids',[l['group_id']])}), 2)

    def test_teacher_transfer_between_different_groups(self):
        p = campus_project()
        p['groups'].append(dict(p['groups'][0], id='g2', name='Другая группа'))
        p['plans'][0]['count'] = 1
        p['plans'].append(dict(id='p2', group_id='g2', subject_id='sub1', count=1))
        lessons = [dict(r, day=0, slot_id=sid, teacher_id='t2', room_id=rid)
                   for r, sid, rid in zip(requirements(p), ('s1', 's2'), ('r1', 'r3'))]
        errors = conflicts(p, lessons)
        self.assertTrue(any('перехода преподавателя' in e for e in errors))
        self.assertFalse(any('перехода группы' in e for e in errors))

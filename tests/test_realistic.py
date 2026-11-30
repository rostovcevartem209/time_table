import copy
import json
import unittest
from collections import Counter, defaultdict
from pathlib import Path

from scheduling.demo import demo
from scheduling.engine import domains, generate
from scheduling.model import Invalid, conflicts, requirements, validate_project
from scheduling.realistic import audit, realistic_university


def compact_project():
    project = realistic_university()
    groups = {g['id']: g for g in project['groups']}
    seen, selected = set(), []
    for stream in project['streams']:
        faculty = groups[stream['group_ids'][0]]['faculty_id']
        if faculty not in seen:
            seen.add(faculty)
            selected.append(stream)
    gids = {gid for stream in selected for gid in stream['group_ids']}
    project['groups'] = [g for g in project['groups'] if g['id'] in gids]
    project['plans'] = [p for p in project['plans'] if p['group_id'] in gids]
    project['streams'] = selected
    return project


class RealisticFixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.project = realistic_university()

    def test_scale_keeps_groups_and_distinct_curricula(self):
        project = self.project
        report = audit(project)
        self.assertEqual(report['groups'], 360)
        self.assertEqual(report['programs'], 28)
        self.assertEqual(report['curricula'], 112)
        self.assertEqual(report['lessons'], 5232)
        self.assertEqual(report['scheduled_events'], 4078)
        self.assertEqual(report['shared_lecture_events'], 523)
        self.assertEqual(set(report['programs_per_faculty'].values()), {4, 5})
        self.assertEqual(set(report['weekly_group_loads']), {13, 14, 15, 16})
        self.assertEqual(set(Counter(g['faculty_id'] for g in project['groups']).values()), {60})
        by_program = defaultdict(list)
        for curriculum in project['curricula']:
            by_program[curriculum['program_id']].append(frozenset(i['subject_id'] for i in curriculum['items']))
        for curricula in by_program.values():
            self.assertEqual(len(set(curricula)), 4)

    def test_no_unrelated_teacher_qualifications_or_hidden_overload(self):
        project = self.project
        subjects = {s['id']: s for s in project['subjects']}
        for teacher in project['teachers']:
            families = {subjects[sid]['family'] for sid in teacher['subject_ids']}
            self.assertEqual(families, {teacher['specialization']})
            self.assertLessEqual(len({subjects[sid]['name'] for sid in teacher['subject_ids']}), 3)
            self.assertLessEqual(teacher['planned_weekly_pairs'], teacher['planned_weekly_limit'])
            self.assertLessEqual(teacher['planned_weekly_limit'], 14)
        self.assertGreater(audit(project)['teachers_serving_multiple_faculties'], 0)

    def test_model_disclosure_and_complete_group_plans(self):
        project = self.project
        self.assertEqual(project['dataset']['kind'], 'modeled_with_public_sources')
        self.assertTrue(project['dataset']['modeled'])
        self.assertTrue(all(g['name'].startswith('М-') and g['synthetic'] for g in project['groups']))
        curricula = {c['id']: c for c in project['curricula']}
        loads = defaultdict(dict)
        for plan in project['plans']:
            loads[plan['group_id']][plan['subject_id']] = plan['count']
            self.assertEqual(len(plan['teacher_ids']), 1)
        for group in project['groups']:
            curriculum = curricula[group['curriculum_id']]
            self.assertEqual(loads[group['id']], {i['subject_id']: i['count'] for i in curriculum['items']})
            self.assertEqual(group['program_id'], curriculum['program_id'])
            self.assertEqual(group['semester'], group['course'] * 2 - 1)

    def test_published_fixture_matches_builder(self):
        path = Path(__file__).resolve().parents[1] / 'examples' / 'guap-six-faculties-realistic.json'
        self.assertEqual(json.loads(path.read_text(encoding='utf-8')), self.project)

    def test_small_university_from_scratch_both_algorithms(self):
        project = compact_project()
        for algorithm in ('genetic', 'multiagent'):
            result = generate(project, algorithm, attempts=4, generations=1, time_limit=10)
            self.assertFalse(result['reused_existing'])
            self.assertEqual(conflicts(project, result['lessons']), [])
            assigned = {p['plan_id']: p['teacher_ids'][0] for p in requirements(project)}
            self.assertTrue(all(l['teacher_id'] == assigned[l['plan_id']] for l in result['lessons']))


class ProgramValidationTests(unittest.TestCase):
    def setUp(self):
        self.project = copy.deepcopy(RealisticFixtureTests.project) if hasattr(RealisticFixtureTests, 'project') else realistic_university()

    def test_wrong_faculty_and_semester_rejected(self):
        project = self.project
        project['groups'][0]['program_id'] = 'software'
        with self.assertRaisesRegex(Invalid, 'другому факультету'):
            validate_project(project)
        project['groups'][0]['program_id'] = 'inst'
        project['groups'][0]['curriculum_id'] = 'inst-sem3'
        with self.assertRaisesRegex(Invalid, 'курсу группы'):
            validate_project(project)

    def test_missing_program_and_template_subject_rejected(self):
        project = self.project
        project['curricula'][0]['program_id'] = 'missing'
        with self.assertRaisesRegex(Invalid, 'отсутствующее направление'):
            validate_project(project)
        project['curricula'][0]['program_id'] = 'inst'
        project['curricula'][0]['items'][0]['subject_id'] = 'missing'
        with self.assertRaisesRegex(Invalid, 'отсутствующую дисциплину'):
            validate_project(project)

    def test_legacy_works_and_missing_plan_resource_rejected(self):
        validate_project(demo())
        self.project['plans'][0]['teacher_ids'] = ['missing']
        with self.assertRaisesRegex(Invalid, 'отсутствующий ресурс'):
            validate_project(self.project)


class PlanAssignmentTests(unittest.TestCase):
    def setUp(self):
        self.project = demo()
        plan = self.project['plans'][0]
        other = copy.deepcopy(self.project['teachers'][1])
        other.update(id='substitute', name='Квалифицированная замена')
        self.project['teachers'].append(other)
        self.project['subjects'][0]['teacher_ids'].append(other['id'])
        plan['teacher_ids'] = ['t2']
        plan['room_ids'] = ['r2']

    def test_plan_filters_domains_and_manual_moves(self):
        project = self.project
        validate_project(project)
        reqs = requirements(project)
        options = domains(project, reqs)[reqs[0]['id']]
        self.assertEqual({c['teacher_id'] for c in options}, {'t2'})
        self.assertEqual({c['room_id'] for c in options}, {'r2'})
        lesson = {**reqs[0], **options[0], 'locked': False}
        lesson['teacher_id'] = 'substitute'
        errors = conflicts(project, [lesson], False)
        self.assertTrue(any('не назначен' in e for e in errors))
        self.assertFalse(any('не может вести' in e for e in errors))
        lesson['teacher_id'] = 't2'
        lesson['room_id'] = 'r1'
        self.assertTrue(any('нагрузки этой группы' in e for e in conflicts(project, [lesson], False)))

    def test_plan_cannot_override_qualification(self):
        self.project['plans'][0]['teacher_ids'] = ['t1']
        with self.assertRaisesRegex(Invalid, 'не имеет квалификации'):
            validate_project(self.project)


if __name__ == '__main__':
    unittest.main()

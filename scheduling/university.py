"""Synthetic six-faculty dataset for university-scale verification."""
import argparse
import json
from pathlib import Path

from .demo import demo
from .model import validate_project


def university_demo(groups_per_faculty=60):
    if not 1 <= groups_per_faculty <= 100:
        raise ValueError('Укажите от 1 до 100 групп на факультет.')
    project = demo()
    for kind in ('groups', 'teachers', 'subjects', 'rooms', 'plans'):
        project[kind] = []
    project['faculties'] = [{'id': f'f{f}', 'name': f'Факультет {f + 1}'} for f in range(6)]
    project['departments'] = [
        {'id': f'd{f}', 'name': f'Кафедра {f + 1}', 'faculty_id': f'f{f}'} for f in range(6)]
    project['buildings'] = [{'id': 'main', 'name': 'Главный корпус'}]
    project['settings'].update(days=list(range(5)), target_group_daily=3, transfer_minutes=20)
    project['dataset'] = {
        'name': 'Модель университета с шестью факультетами',
        'scope': 'Синтетические группы, дисциплины и ресурсы для нагрузочной проверки.',
        'assumptions': '15 пар на группу. Общие преподаватели и аудитории связывают все шесть факультетов.'}
    names = ['Общая математика', 'Программирование', 'Физика', 'Иностранный язык', 'Проектная работа']
    for number in range(groups_per_faculty):
        shared_teacher = f'shared-{number}'
        project['teachers'].append(dict(id=shared_teacher, name=f'Общий преподаватель {number + 1}',
                                        subject_ids=['s0'], max_daily=4))
        for room in range(4):
            rid = f'r{number}-{room}'
            project['rooms'].append(dict(id=rid, name=f'Аудитория {number + 1}.{room + 1}',
                                         capacity=30, type='Учебная', equipment=[],
                                         building_id='main'))
        for faculty in range(6):
            gid = f'f{faculty}-g{number}'
            own_teacher = f't{faculty}-{number}'
            project['groups'].append(dict(id=gid, name=f'{faculty + 1}-{number + 1:02}',
                                          size=25, course=2, faculty_id=f'f{faculty}',
                                          department_id=f'd{faculty}', mode='Очная'))
            project['teachers'].append(dict(id=own_teacher, name=f'Преподаватель {faculty + 1}.{number + 1}',
                                            subject_ids=[f's{s}' for s in range(1, 5)], max_daily=4,
                                            department_id=f'd{faculty}'))
            for subject in range(5):
                project['plans'].append(dict(id=f'{gid}-p{subject}', group_id=gid,
                                             subject_id=f's{subject}', count=3))
        for subject, name in enumerate(names):
            sid = f's{subject}-cohort{number}'
            teacher_ids = ([shared_teacher] if subject == 0 else
                           [f't{f}-{number}' for f in range(6)])
            project['subjects'].append(dict(id=sid, name=name, kind='Практика', duration=90,
                                            weekly_count=3, teacher_ids=teacher_ids, equipment=[],
                                            room_ids=[f'r{number}-{r}' for r in range(4)]))
    for plan in project['plans']:
        number = int(plan['group_id'].split('-g')[1])
        plan['subject_id'] += f'-cohort{number}'
    for teacher in project['teachers']:
        number = int(teacher['id'].rsplit('-', 1)[1])
        teacher['subject_ids'] = [sid + f'-cohort{number}' for sid in teacher['subject_ids']]
    validate_project(project)
    return project


def main():
    parser = argparse.ArgumentParser(description='Создать учебный план шести факультетов для проверки.')
    parser.add_argument('--output', default='examples/university-six-faculties.json')
    parser.add_argument('--groups-per-faculty', type=int, default=60)
    args = parser.parse_args()
    project = university_demo(args.groups_per_faculty)
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open('x', encoding='utf-8') as file:
        json.dump(project, file, ensure_ascii=False, indent=2)
        file.write('\n')
    print(f'{len(project["groups"])} групп, {sum(p["count"] for p in project["plans"])} занятий.')


if __name__ == '__main__':
    main()

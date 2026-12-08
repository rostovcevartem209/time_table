"""Read-only suggestions for moving one event, including every group of a stream."""
import time

from .engine import domains
from .model import Invalid, index, metrics, requirements
from .student_rules import lesson_units


def suggest_moves(version, lesson_id, teacher_id=None, limit=8, seconds=8):
    p = version['project']
    lesson = next((row for row in version['lessons'] if row['id'] == lesson_id), None)
    if lesson is None:
        raise Invalid('Занятие не найдено.')
    if lesson.get('locked'):
        raise Invalid('Сначала снимите закрепление занятия.')
    teacher_id = teacher_id or lesson['teacher_id']
    if teacher_id not in index(p, 'teachers'):
        raise Invalid('Выберите преподавателя из списка.')
    req = next(row for row in requirements(p) if row['id'] == lesson_id)
    if req.get('teacher_ids') and teacher_id not in req['teacher_ids']:
        raise Invalid('Преподаватель не назначен на это занятие.')
    req = dict(req, teacher_ids=[teacher_id])
    deadline = time.perf_counter() + seconds
    choices = domains(p, [req], deadline=deadline)[lesson_id]
    rooms, groups, slots = (index(p, kind) for kind in ('rooms', 'groups', 'slots'))
    attendees = set(lesson_units(p, lesson, groups))
    occupied_groups, occupied_teachers, occupied_rooms = set(), set(), set()
    for row in version['lessons']:
        if row['id'] == lesson_id:
            continue
        when = row['day'], row['slot_id']
        if attendees.intersection(lesson_units(p, row, groups)):
            occupied_groups.add(when)
        occupied_teachers.add((*when, row['teacher_id']))
        occupied_rooms.add((*when, row['room_id']))
    # Try the original room first; equivalent rooms in the same building have
    # identical effects on quality once all mandatory checks have passed.
    choices.sort(key=lambda c: (c['day'], slots[c['slot_id']]['start'],
                               c['room_id'] != lesson['room_id'], rooms[c['room_id']]['name']))
    candidate = [dict(row) if row['id'] == lesson_id else row for row in version['lessons']]
    moved = next(row for row in candidate if row['id'] == lesson_id)
    baseline = version['metrics']
    best_by_time, checked_buildings = {}, set()
    complete = True
    for choice in choices:
        if time.perf_counter() >= deadline:
            complete = False
            break
        when = choice['day'], choice['slot_id']
        if when == (lesson['day'], lesson['slot_id']):
            continue
        if (when in occupied_groups or (*when, teacher_id) in occupied_teachers
                or (*when, choice['room_id']) in occupied_rooms):
            continue
        building_key = (*when, rooms[choice['room_id']].get('building_id'))
        if building_key in checked_buildings:
            continue
        moved.update(choice)
        result = metrics(p, candidate)
        if result['hard_conflicts']:
            continue
        checked_buildings.add(building_key)
        option = dict(choice, penalty_delta=round(result['penalty'] - baseline['penalty'], 2),
                      student_windows_delta=result['student_windows'] - baseline['student_windows'],
                      teacher_windows_delta=result['teacher_windows'] - baseline['teacher_windows'],
                      preferences_delta=result['undesired'] - baseline['undesired'])
        rank = (option['penalty_delta'], choice['room_id'] != lesson['room_id'])
        if when not in best_by_time or rank < best_by_time[when][0]:
            best_by_time[when] = rank, option
    options = [item[1] for item in best_by_time.values()]
    options.sort(key=lambda c: (c['penalty_delta'], c['room_id'] != lesson['room_id'],
                                c['day'], slots[c['slot_id']]['start']))
    return dict(options=options[:limit], total=len(options), complete=complete,
                version_id=version['id'])

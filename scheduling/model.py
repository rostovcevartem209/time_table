from datetime import date
from collections import defaultdict
import math
from .student_rules import student_units, lesson_units, weekly_workload, effective_days, gap_counts, meal_possible

DAYS = ['Понедельник', 'Вторник', 'Среда', 'Четверг', 'Пятница', 'Суббота', 'Воскресенье']
KINDS = ['Лекция', 'Практика', 'Лабораторная', 'Семинар', 'Другое']
MAX_WEEKLY_LESSONS = 12000
MAX_CATALOG_ROWS = 5000
MAX_SLOTS = 24

class Invalid(ValueError):
    pass

def minutes(value):
    try:
        h, m = map(int, value.split(':'))
        if not (0 <= h <= 23 and 0 <= m <= 59):
            raise ValueError()
        return h * 60 + m
    except (ValueError, AttributeError):
        raise Invalid('Время должно иметь формат ЧЧ:ММ.')

def index(project, kind):
    return {x['id']: x for x in project[kind]}

def validate_project(p):
    if not isinstance(p, dict):
        raise Invalid('Ожидается объект проекта.')
    for kind in ('faculties', 'departments', 'buildings', 'programs', 'curricula', 'streams', 'groups', 'teachers', 'subjects', 'rooms', 'slots', 'plans'):
        rows = p.get(kind, [] if kind in ('faculties', 'departments', 'buildings', 'programs', 'curricula', 'streams') else None)
        if not isinstance(rows, list):
            raise Invalid(f'Отсутствует список {kind}.')
        limit = {'slots': MAX_SLOTS, 'plans': MAX_WEEKLY_LESSONS}.get(kind, MAX_CATALOG_ROWS)
        if len(rows) > limit:
            raise Invalid(f'{kind}: поддерживается до {limit} записей.')
        seen = set()
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get('id'), str) or not row['id'].strip():
                raise Invalid(f'{kind}: каждой записи нужен строковый id.')
            if row['id'] in seen:
                raise Invalid(f'{kind}: повторяющийся id {row["id"]}.')
            seen.add(row['id'])
            if kind != 'plans' and (not isinstance(row.get('name'), str) or not row['name'].strip()):
                raise Invalid(f'{kind}: необходимо название.')
    def positive(row, key):
        if type(row.get(key)) is not int or row[key] <= 0:
            raise Invalid(f'{row.get("name", row["id"])}: {key} должно быть положительным целым числом.')
    def strings(row, key):
        if not isinstance(row.get(key), list) or any(not isinstance(x, str) for x in row[key]):
            raise Invalid(f'{row.get("name", row["id"])}: {key} должен быть списком строк.')
    for g in p['groups']:
        positive(g, 'size'); positive(g, 'course')
        subgroups = g.get('subgroups', [])
        if not isinstance(subgroups, list):
            raise Invalid('Подгруппы должны быть списком.')
        ids = set()
        for subgroup in subgroups:
            if not isinstance(subgroup, dict) or not isinstance(subgroup.get('id'), str) or not subgroup['id'].strip() or subgroup['id'] in ids:
                raise Invalid('Подгруппам нужны уникальные непустые id в пределах группы.')
            ids.add(subgroup['id'])
            if not isinstance(subgroup.get('name'), str) or not subgroup['name'].strip():
                raise Invalid('Укажите название подгруппы.')
            positive(subgroup, 'size')
        if subgroups and sum(s['size'] for s in subgroups) != g['size']:
            raise Invalid('Сумма студентов подгрупп должна совпадать с размером группы.')
    if len(student_units(p)) != sum(max(1, len(g.get('subgroups', []))) for g in p['groups']):
        raise Invalid('Идентификаторы групп и подгрупп пересекаются.')
    for r in p['rooms']:
        positive(r, 'capacity'); strings(r, 'equipment')
        if not isinstance(r.get('type'), str) or not r['type'].strip():
            raise Invalid('Укажите тип аудитории.')
    for s in p['subjects']:
        positive(s, 'duration'); positive(s, 'weekly_count'); strings(s, 'equipment'); strings(s, 'teacher_ids')
        if 'room_ids' in s:
            strings(s, 'room_ids')
        if s.get('kind') not in KINDS:
            raise Invalid('Неизвестный тип занятия.')
    for t in p['teachers']:
        positive(t, 'max_daily'); strings(t, 'subject_ids')
        if 'max_weekly' in t:
            positive(t, 'max_weekly')
    settings = p.get('settings', {})
    if not isinstance(settings, dict) or not isinstance(settings.get('weights'), dict):
        raise Invalid('Настройки и приоритеты должны быть объектами.')
    days = settings.get('days')
    if not isinstance(days, list) or not days or any(type(d) is not int or d not in range(7) for d in days) or len(set(days)) != len(days):
        raise Invalid('Выберите уникальные рабочие дни (0–6).')
    for key in ('period_start', 'period_end'):
        try:
            date.fromisoformat(settings[key])
        except (KeyError, ValueError, TypeError):
            raise Invalid('Укажите корректные даты периода.')
    if settings['period_start'] > settings['period_end']:
        raise Invalid('Начало периода позже окончания.')
    positive({'id': 'settings', **settings}, 'max_consecutive')
    target = settings.get('target_group_daily', 0)
    if type(target) is not int or not 0 <= target <= MAX_SLOTS:
        raise Invalid(f'Цель по парам группы в день должна быть целым числом от 0 до {MAX_SLOTS}.')
    travel = settings.get('transfer_minutes', 0)
    if type(travel) is not int or not 0 <= travel <= 240:
        raise Invalid('Время перехода между корпусами должно быть целым числом от 0 до 240 минут.')
    daily_hours = settings.get('max_group_daily_hours', 0)
    if type(daily_hours) is not int or not 0 <= daily_hours <= 24:
        raise Invalid('Максимум академических часов группы в день: целое число от 0 до 24.')
    for key, maximum in [('min_group_daily', MAX_SLOTS), ('max_group_weekly_hours', 168), ('meal_break_minutes', 120)]:
        if type(settings.get(key, 0)) is not int or not 0 <= settings.get(key, 0) <= maximum:
            raise Invalid(f'{key}: укажите целое число от 0 до {maximum}.')
    for key in ('require_all_days', 'require_room_buildings'):
        if type(settings.get(key, False)) is not bool:
            raise Invalid(f'{key}: ожидается логическое значение.')
    if settings.get('meal_break_minutes'):
        a, b = minutes(settings.get('meal_window_start', '12:00')), minutes(settings.get('meal_window_end', '16:00'))
        if b - a < settings['meal_break_minutes']:
            raise Invalid('Интервал для питания должен вмещать непрерывный перерыв.')
    exclusions = settings.get('non_teaching_dates', [])
    if not isinstance(exclusions, list) or any(not isinstance(v, str) for v in exclusions):
        raise Invalid('Нерабочие даты должны быть списком дат ГГГГ-ММ-ДД.')
    for value in exclusions:
        try:
            parsed = date.fromisoformat(value)
            if parsed.isoformat() != value:
                raise ValueError()
        except ValueError:
            raise Invalid('Некорректная нерабочая дата: ' + value)
        if not settings['period_start'] <= value <= settings['period_end']:
            raise Invalid('Нерабочая дата находится за пределами учебного периода.')
    if len(set(exclusions)) != len(exclusions):
        raise Invalid('Нерабочая дата продублирована.')
    if not effective_days(p):
        raise Invalid('В учебном периоде нет доступных рабочих дат.')
    routes = settings.get('building_transfers', [])
    if not isinstance(routes, list):
        raise Invalid('Переходы между корпусами должны быть списком.')
    building_ids = {b['id'] for b in p.get('buildings', [])}
    seen_routes = set()
    for route in routes:
        if not isinstance(route, dict):
            raise Invalid('Некорректный маршрут между корпусами.')
        a, b, value = route.get('from_id'), route.get('to_id'), route.get('minutes')
        if not isinstance(a, str) or not isinstance(b, str) or a not in building_ids or b not in building_ids or a == b:
            raise Invalid('Маршрут должен связывать два разных существующих корпуса.')
        pair = tuple(sorted((a, b)))
        if pair in seen_routes:
            raise Invalid('Повторный маршрут между корпусами (направления считаются одинаковыми).')
        seen_routes.add(pair)
        if type(value) is not int or not 0 <= value <= 240:
            raise Invalid('Время маршрута: целое число от 0 до 240 минут.')
    if type(settings.get('require_stream_lectures', False)) is not bool:
        raise Invalid('Правило лекций потоков должно быть логическим значением.')
    if type(settings.get('guap_contact_rules', False)) is not bool:
        raise Invalid('Правило сетки ГУАП должно быть логическим значением.')
    for key in ('windows', 'balance', 'preferences', 'late', 'consecutive'):
        v = settings.get('weights', {}).get(key)
        if type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v <= 10:
            raise Invalid('Приоритеты должны быть числами от 0 до 10.')
    ordered = sorted(p['slots'], key=lambda s: minutes(s.get('start')))
    for i, slot in enumerate(ordered):
        if minutes(slot.get('end')) <= minutes(slot.get('start')):
            raise Invalid('Окончание пары должно быть позже начала.')
        if i and minutes(ordered[i-1]['end']) > minutes(slot['start']):
            raise Invalid('Временные слоты пересекаются.')
        if settings.get('guap_contact_rules'):
            if minutes(slot['end']) - minutes(slot['start']) > 90:
                raise Invalid('Сетка ГУАП: занятие не должно превышать 90 минут.')
            if i and minutes(slot['start']) - minutes(ordered[i-1]['end']) < 5:
                raise Invalid('Сетка ГУАП: перерыв между занятиями должен быть не менее 5 минут.')
    subjects, teachers, groups, slots, rooms = (index(p, k) for k in ('subjects', 'teachers', 'groups', 'slots', 'rooms'))
    faculties = {r['id'] for r in p.get('faculties', [])}
    departments = {r['id']: r for r in p.get('departments', [])}
    buildings = {r['id'] for r in p.get('buildings', [])}
    programs = {r['id']: r for r in p.get('programs', [])}
    curricula = {r['id']: r for r in p.get('curricula', [])}
    for row in p.get('departments', []):
        if row.get('faculty_id') not in faculties:
            raise Invalid('Кафедра ссылается на отсутствующий факультет.')
    for row in p['groups'] + p['teachers'] + p['subjects']:
        if row.get('faculty_id') and row['faculty_id'] not in faculties:
            raise Invalid('Указан отсутствующий факультет.')
        if row.get('department_id') and row['department_id'] not in departments:
            raise Invalid('Указана отсутствующая кафедра.')
        department = departments.get(row.get('department_id'), {})
        if row.get('faculty_id') and department and row['faculty_id'] != department['faculty_id']:
            raise Invalid('Кафедра относится к другому факультету.')
    for program in programs.values():
        if program.get('faculty_id') not in faculties:
            raise Invalid('Направление ссылается на отсутствующий факультет.')
        if program.get('department_id') and program['department_id'] not in departments:
            raise Invalid('Направление ссылается на отсутствующую кафедру.')
        department = departments.get(program.get('department_id'))
        if department and department['faculty_id'] != program['faculty_id']:
            raise Invalid('Кафедра направления относится к другому факультету.')
    for curriculum in curricula.values():
        if curriculum.get('program_id') not in programs:
            raise Invalid('Учебный план направления ссылается на отсутствующее направление.')
        if type(curriculum.get('semester')) is not int or not 1 <= curriculum['semester'] <= 12:
            raise Invalid('Семестр учебного плана направления должен быть от 1 до 12.')
        if 'items' in curriculum:
            if not isinstance(curriculum['items'], list):
                raise Invalid('Позиции учебного плана направления должны быть списком.')
            seen_subjects = set()
            for item in curriculum['items']:
                if not isinstance(item, dict) or item.get('subject_id') not in subjects:
                    raise Invalid('Учебный план направления ссылается на отсутствующую дисциплину.')
                positive({'id': curriculum['id'], **item}, 'count')
                if item['subject_id'] in seen_subjects:
                    raise Invalid('Дисциплина продублирована в учебном плане направления.')
                seen_subjects.add(item['subject_id'])
    for group in p['groups']:
        program = programs.get(group.get('program_id'))
        curriculum = curricula.get(group.get('curriculum_id'))
        if group.get('program_id') and not program:
            raise Invalid('Группа ссылается на отсутствующее направление.')
        if program and group.get('faculty_id') and group['faculty_id'] != program['faculty_id']:
            raise Invalid('Направление группы относится к другому факультету.')
        if group.get('curriculum_id') and not curriculum:
            raise Invalid('У группы указан отсутствующий учебный план направления.')
        if curriculum and (curriculum['program_id'] != group.get('program_id') or
                           (curriculum['semester'] + 1) // 2 != group['course']):
            raise Invalid('Учебный план не соответствует направлению или курсу группы.')
        if group.get('semester') is not None:
            if type(group['semester']) is not int or not 1 <= group['semester'] <= 12 or (group['semester'] + 1) // 2 != group['course']:
                raise Invalid('Семестр не соответствует курсу группы.')
            if curriculum and group['semester'] != curriculum['semester']:
                raise Invalid('Семестр группы не соответствует учебному плану направления.')
    for row in p['rooms']:
        if row.get('building_id') and row['building_id'] not in buildings:
            raise Invalid('Указан отсутствующий корпус.')
        if settings.get('require_room_buildings') and not row.get('building_id'):
            raise Invalid(f'Аудитория {row["name"]}: укажите корпус для проверки переходов.')
    for t in p['teachers']:
        if any(x not in subjects for x in t['subject_ids']):
            raise Invalid(f'{t["name"]}: неизвестная дисциплина.')
    for s in p['subjects']:
        if any(x not in teachers for x in s['teacher_ids']):
            raise Invalid(f'{s["name"]}: неизвестный преподаватель.')
        if any(x not in rooms for x in s.get('room_ids', [])):
            raise Invalid(f'{s["name"]}: неизвестная аудитория.')
    streams = {s['id']: s for s in p.get('streams', [])}
    for stream in streams.values():
        strings(stream, 'group_ids')
        if len(stream['group_ids']) < 2 or len(set(stream['group_ids'])) != len(stream['group_ids']):
            raise Invalid('Поток должен содержать минимум две разные группы.')
        if any(gid not in groups for gid in stream['group_ids']):
            raise Invalid('Поток ссылается на отсутствующую группу.')
        if len({groups[gid]['course'] for gid in stream['group_ids']}) != 1:
            raise Invalid('Группы потока должны учиться на одном курсе.')
        if stream.get('program_id') and (stream['program_id'] not in programs or
                any(groups[gid].get('program_id') != stream['program_id'] for gid in stream['group_ids'])):
            raise Invalid('Направление потока не соответствует его группам.')
        if stream.get('semester') is not None and any(groups[gid].get('semester') != stream['semester'] for gid in stream['group_ids']):
            raise Invalid('Семестр потока не соответствует его группам.')
    pairs = set()
    stream_plans = defaultdict(list)
    for plan in p['plans']:
        if plan.get('group_id') not in groups or plan.get('subject_id') not in subjects:
            raise Invalid('Учебный план ссылается на отсутствующую группу или дисциплину.')
        positive(plan, 'count')
        for key in ('self_study_hours', 'practice_hours'):
            if type(plan.get(key, 0)) is not int or not 0 <= plan.get(key, 0) <= 168:
                raise Invalid('Самостоятельная работа и внешняя практика: целое число академических часов в неделю от 0 до 168.')
        subgroup = plan.get('subgroup_id')
        if 'subgroup_id' in plan and not isinstance(subgroup, str):
            raise Invalid('Идентификатор подгруппы должен быть строкой.')
        if subgroup and subgroup not in {s['id'] for s in groups[plan['group_id']].get('subgroups', [])}:
            raise Invalid('Учебная нагрузка ссылается на отсутствующую подгруппу.')
        for key, catalog in (('teacher_ids', teachers), ('room_ids', rooms)):
            if key in plan:
                strings(plan, key)
                if any(value not in catalog for value in plan[key]):
                    raise Invalid('Учебная нагрузка ссылается на отсутствующий ресурс.')
        subject = subjects[plan['subject_id']]
        if settings.get('require_stream_lectures') and subject['kind'] == 'Лекция' and not plan.get('stream_id'):
            raise Invalid('Лекция должна быть назначена потоку, а не отдельной группе.')
        if plan.get('stream_id'):
            if subgroup:
                raise Invalid('Общая лекция потока предназначена целым группам.')
            if plan['stream_id'] not in streams or plan['group_id'] not in streams[plan['stream_id']]['group_ids']:
                raise Invalid('Поток учебной нагрузки отсутствует или не содержит группу.')
            if subject['kind'] != 'Лекция':
                raise Invalid('Объединение в поток предусмотрено для лекций; практики остаются групповыми.')
            stream_plans[plan['stream_id'], plan['subject_id']].append(plan)
        for tid in plan.get('teacher_ids', []):
            if subject['id'] not in teachers[tid]['subject_ids'] or (subject['teacher_ids'] and tid not in subject['teacher_ids']):
                raise Invalid('Преподаватель учебного плана не имеет квалификации по дисциплине.')
        pair = (plan['group_id'], plan['subject_id'], subgroup or '')
        if pair in pairs:
            raise Invalid('Для группы и дисциплины уже существует учебный план.')
        if any(a == pair[0] and b == pair[1] and (not c or not pair[2]) for a, b, c in pairs):
            raise Invalid('Нельзя одновременно назначить одну дисциплину всей группе и её подгруппе.')
        pairs.add(pair)
    for (stream_id, subject_id), rows in stream_plans.items():
        stream = streams[stream_id]
        if {row['group_id'] for row in rows} != set(stream['group_ids']) or len({row['count'] for row in rows}) != 1:
            raise Invalid('Лекция потока должна иметь одинаковую нагрузку у всех групп потока.')
        for key in ('teacher_ids', 'room_ids'):
            restricted = [set(row[key]) for row in rows if row.get(key)]
            if restricted and not set.intersection(*restricted):
                raise Invalid('У лекции потока нет общих допустимых преподавателей или аудиторий.')
    if sum(plan['count'] for plan in p['plans']) > MAX_WEEKLY_LESSONS:
        raise Invalid(f'Поддерживается до {MAX_WEEKLY_LESSONS} занятий в неделю во всём учебном плане.')
    weekly_limit = settings.get('max_group_weekly_hours', 0)
    for load in weekly_workload(p).values():
        if weekly_limit and load['contact_minutes'] + 45 * (load['self_study_hours'] + load['practice_hours']) > weekly_limit * 45:
            raise Invalid(f'{load["name"]}: полная недельная нагрузка превышает предел {weekly_limit} академических часов.')
    for kind in ('teachers', 'rooms', 'groups'):
        for row in p[kind]:
            availability = row.get('availability')
            if availability is not None:
                if not isinstance(availability, dict):
                    raise Invalid('Доступность должна быть объектом: день → список id слотов.')
                for d, values in availability.items():
                    if str(d) not in [str(n) for n in range(7)] or not isinstance(values, list) or any(not isinstance(v, str) or v not in slots for v in values):
                        raise Invalid('Некорректный день или слот в доступности.')
            for key in ('preferred', 'undesired'):
                if key in row:
                    strings(row, key)
                    valid = {f'{d}:{s}' for d in range(7) for s in slots}
                    if any(v not in valid for v in row[key]):
                        raise Invalid('Пожелания должны иметь формат день:id_слота.')
            if set(row.get('preferred', [])).intersection(row.get('undesired', [])):
                raise Invalid('Пара не может быть одновременно предпочтительной и нежелательной.')
    reqs = requirements(p)
    if len({r['id'] for r in reqs}) != len(reqs):
        raise Invalid('Идентификаторы занятий потока пересекаются с учебной нагрузкой группы.')
    return p

def available(row, day, slot):
    a = row.get('availability')
    return a is None or slot in a.get(str(day), [])

def travel_times(settings):
    """Symmetric route overrides; unknown pairs use the legacy fallback."""
    return {tuple(sorted((r['from_id'], r['to_id']))): r['minutes']
            for r in settings.get('building_transfers', [])}

def transfer_conflict(first, second, transfer, routes=None):
    """Intervals are (start minute, end minute, building ID)."""
    if not first[2] or not second[2] or first[2] == second[2]:
        return False
    transfer = (routes or {}).get(tuple(sorted((first[2], second[2]))), transfer)
    gap = max(first[0], second[0]) - min(first[1], second[1])
    return 0 <= gap < transfer

def lesson_groups(lesson):
    return lesson.get('group_ids', [lesson['group_id']])


def requirements(p):
    """One physical event per stream lecture; individual plans retain student contact hours."""
    result, shared = [], defaultdict(list)
    for plan in p['plans']:
        if plan.get('stream_id'):
            shared[plan['stream_id'], plan['subject_id']].append(plan)
        else:
            result.extend({'id': f'{plan["id"]}:{n}', 'plan_id': plan['id'], 'group_id': plan['group_id'], 'subject_id': plan['subject_id'],
                           **{key: plan[key] for key in ('teacher_ids', 'room_ids', 'subgroup_id') if key in plan}}
                          for n in range(plan['count']))
    streams = {s['id']: s for s in p.get('streams', [])}
    for (stream_id, sid), rows in shared.items():
        gids = list(streams[stream_id]['group_ids'])
        pid = f'@stream:{stream_id}:{sid}'
        base = dict(plan_id=pid, plan_ids=[r['id'] for r in rows], stream_id=stream_id,
                    group_id=gids[0], group_ids=gids, subject_id=sid)
        for key in ('teacher_ids', 'room_ids'):
            restricted = [set(row[key]) for row in rows if row.get(key)]
            if restricted:
                base[key] = sorted(set.intersection(*restricted))
        result.extend(dict(base, id=f'{pid}:{n}') for n in range(rows[0]['count']))
    return result

def eligible(p, req, day, slot_id, teacher_id, room_id):
    indexes = tuple(index(p, kind) for kind in ('groups', 'subjects', 'teachers', 'rooms', 'slots'))
    return _eligibility_errors(p, indexes, req, day, slot_id, teacher_id, room_id)

def _eligibility_errors(p, indexes, req, day, slot_id, teacher_id, room_id):
    groups, subjects, teachers, rooms, slots = indexes
    errors = []
    if day not in effective_days(p) or slot_id not in slots:
        errors.append('Выбран нерабочий день или неизвестный слот.')
    if req.get('group_id') not in groups or req.get('subject_id') not in subjects:
        return ['Неизвестная группа или дисциплина.']
    if teacher_id not in teachers or room_id not in rooms:
        return ['Неизвестный преподаватель или аудитория.']
    g, s, t, r = groups[req['group_id']], subjects[req['subject_id']], teachers[teacher_id], rooms[room_id]
    if s['id'] not in t['subject_ids'] or (s['teacher_ids'] and t['id'] not in s['teacher_ids']):
        errors.append(f'Преподаватель {t["name"]} не может вести «{s["name"]}».')
    if req.get('teacher_ids') and teacher_id not in req['teacher_ids']:
        errors.append('Преподаватель не назначен на эту дисциплину у данной группы в учебной нагрузке.')
    if req.get('room_ids') and room_id not in req['room_ids']:
        errors.append('Аудитория не входит в список допустимых для учебной нагрузки этой группы.')
    units = student_units(p)
    required_size = sum(units[uid]['size'] for uid in lesson_units(p, req, groups))
    if r['capacity'] < required_size:
        errors.append(f'Аудитория {r["name"]}: {r["capacity"]} мест для группы/потока из {required_size} студентов.')
    if s.get('room_ids') and room_id not in s['room_ids']:
        errors.append(f'Аудитория {r["name"]} не входит в список допустимых для «{s["name"]}».')
    if s.get('room_type') and s['room_type'] != r['type']:
        errors.append(f'Нужна аудитория типа «{s["room_type"]}».')
    if not set(s['equipment']).issubset(r['equipment']):
        errors.append('В аудитории отсутствует необходимое оборудование.')
    if slot_id in slots and minutes(slots[slot_id]['end']) - minutes(slots[slot_id]['start']) < s['duration']:
        errors.append('Продолжительность занятия превышает длительность слота.')
    for row, label in (*((groups[gid], 'Группа') for gid in lesson_groups(req)), (t, 'Преподаватель'), (r, 'Аудитория')):
        if not available(row, day, slot_id):
            errors.append(f'{label} {row["name"]} недоступна/недоступен в это время.')
    return errors

def conflicts(p, lessons, complete=True):
    reqs = {r['id']: r for r in requirements(p)}
    errors, seen, occupancy, daily, weekly = [], set(), {}, {}, defaultdict(int)
    indexes = tuple(index(p, kind) for kind in ('groups', 'subjects', 'teachers', 'rooms', 'slots'))
    teachers, rooms, slots = indexes[2:]
    travel = p['settings'].get('transfer_minutes', 0)
    routes = travel_times(p['settings'])
    group_minutes = defaultdict(int)
    units = student_units(p)
    unit_days = defaultdict(set)
    itineraries = defaultdict(list)
    def lesson_title(lid):
        req = reqs[lid]
        subject = indexes[1][req['subject_id']]
        audience = ', '.join(indexes[0][gid]['name'] for gid in lesson_groups(req))
        if req.get('subgroup_id'):
            audience = ', '.join(units[uid]['name'] for uid in lesson_units(p, req, indexes[0]))
        return f'«{subject["name"]}» ({subject["kind"]}; {audience})'

    for l in lessons:
        lid = l.get('id')
        if lid not in reqs:
            errors.append('Занятие отсутствует в учебном плане.'); continue
        if lid in seen:
            errors.append('Занятие продублировано.')
        seen.add(lid)
        req = reqs[lid]
        if any(l.get(k) != req[k] for k in ('group_id', 'subject_id', 'plan_id')):
            errors.append('Группа/дисциплина занятия не соответствует учебному плану.'); continue
        if lesson_groups(l) != lesson_groups(req) or l.get('stream_id') != req.get('stream_id') or l.get('subgroup_id') != req.get('subgroup_id'):
            errors.append('Состав групп или поток занятия не соответствует учебному плану.'); continue
        errors.extend(_eligibility_errors(p, indexes, req, l.get('day'), l.get('slot_id'), l.get('teacher_id'), l.get('room_id')))
        attendees = lesson_units(p, req, indexes[0])
        resources = [('group_id', uid, 'группы') for uid in attendees]
        resources += [('teacher_id', l.get('teacher_id'), 'преподавателя'), ('room_id', l.get('room_id'), 'аудитории')]
        for field, entity, label in resources:
            key = (field, entity, l.get('day'), l.get('slot_id'))
            if key in occupancy:
                resource = (units if field == 'group_id' else teachers if field == 'teacher_id' else rooms)
                name = resource.get(entity, {}).get('name', 'Неизвестный ресурс')
                slot = slots.get(l.get('slot_id'), {})
                when = f'{slot.get("name", "Выбранная пара")} {slot.get("start", "")}–{slot.get("end", "")}'
                errors.append(f'Конфликт {label}: {name}, {when}. Одновременно назначены '
                              f'{lesson_title(occupancy[key])} и {lesson_title(lid)}.')
            occupancy[key] = lid
        key = (l.get('teacher_id'), l.get('day'))
        daily[key] = daily.get(key, 0) + 1
        weekly[l.get('teacher_id')] += 1
        for uid in attendees:
            group_minutes[uid, l.get('day')] += indexes[1][req['subject_id']]['duration']
            unit_days[uid, l.get('day')].add(l.get('slot_id'))
        slot, room = slots.get(l.get('slot_id')), rooms.get(l.get('room_id'))
        if (travel or routes or p['settings'].get('meal_break_minutes')) and slot and room:
            interval = (minutes(slot['start']), minutes(slot['end']), room.get('building_id'))
            for field, entity, _ in resources:
                if field != 'room_id':
                    itineraries[field, entity, l.get('day')].append(interval)
    for (tid, day), count in daily.items():
        if tid in teachers and count > teachers[tid]['max_daily']:
            errors.append(f'{teachers[tid]["name"]}: превышен максимум занятий в день ({count}).')
    for tid, count in weekly.items():
        if tid in teachers and teachers[tid].get('max_weekly') and count > teachers[tid]['max_weekly']:
            errors.append(f'{teachers[tid]["name"]}: превышен максимум занятий в неделю ({count}).')
    for (field, entity, day), intervals in itineraries.items():
        ordered = sorted((interval for interval in intervals if interval[2]), key=lambda interval: interval[:2])
        for first, second in zip(ordered, ordered[1:]):
            if transfer_conflict(first, second, travel, routes):
                label = 'группы' if field == 'group_id' else 'преподавателя'
                name = units[entity]['name'] if field == 'group_id' else teachers.get(entity, {}).get('name', 'Неизвестный преподаватель')
                errors.append(f'Недостаточно времени для перехода {label} {name} между корпусами, день {day + 1}.')
        if not meal_possible(intervals, p['settings'], travel, routes):
            name = units[entity]['name'] if field == 'group_id' else teachers.get(entity, {}).get('name', entity)
            errors.append(f'{name}: нет непрерывного перерыва на питание, день {day + 1}; время дороги не считается отдыхом.')
    maximum = p['settings'].get('max_group_daily_hours', 0) * 45
    for (gid, day), duration in group_minutes.items():
        if maximum and duration > maximum:
            errors.append(f'{units[gid]["name"]}: превышен максимум академических часов в день ({duration / 45:g}).')
    if complete:
        active = {uid for req in reqs.values() for uid in lesson_units(p, req, indexes[0])}
        minimum = max(p['settings'].get('min_group_daily', 0), int(p['settings'].get('require_all_days', False)))
        for uid in active:
            for day in effective_days(p):
                count = len(unit_days[uid, day])
                if minimum and count < minimum and (count or p['settings'].get('require_all_days')):
                    errors.append(f'{units[uid]["name"]}: требуется не менее {minimum} пар в день {day + 1}, назначено {count}.')
    if complete and seen != set(reqs):
        errors.append(f'Не размещено занятий: {len(set(reqs) - seen)}.')
    return list(dict.fromkeys(errors))

def group_day_penalty(count, target, include_empty=False):
    return (count - target) ** 2 if count or include_empty else 0


def metrics(p, lessons):
    slots = sorted(p['slots'], key=lambda s: minutes(s['start']))
    positions = {s['id']: i for i, s in enumerate(slots)}
    intervals = [(minutes(s['start']), minutes(s['end'])) for s in slots]
    rooms, groups = index(p, 'rooms'), index(p, 'groups')
    units = student_units(p)
    routes = travel_times(p['settings'])
    travel = p['settings'].get('transfer_minutes', 0)
    working_days = effective_days(p)
    windows = {'group_id': 0, 'teacher_id': 0}
    required_windows = dict.fromkeys(windows, 0)
    total_windows = dict.fromkeys(windows, 0)
    consecutive = excess = balance = undesired = late = group_load_penalty = empty_days = 0
    target = p['settings'].get('target_group_daily', 0)
    active_units = {u for r in requirements(p) for u in lesson_units(p, r, groups)}
    for field in windows:
        occupied, itineraries = defaultdict(set), defaultdict(list)
        for lesson in lessons:
            if lesson['slot_id'] in positions:
                slot_index = positions[lesson['slot_id']]
                for entity in lesson_units(p, lesson, groups) if field == 'group_id' else [lesson[field]]:
                    occupied[entity, lesson['day']].add(slot_index)
                    itineraries[entity, lesson['day']].append((*intervals[slot_index], rooms.get(lesson['room_id'], {}).get('building_id')))
        entities = [u for uid, u in units.items() if uid in active_units] if field == 'group_id' else p['teachers']
        for entity in entities:
            counts = []
            for day in working_days:
                pos = sorted(occupied.get((entity['id'], day), ()))
                counts.append(len(pos))
                if field == 'group_id' and not pos:
                    empty_days += 1
                total, required = gap_counts(itineraries[entity['id'], day], intervals, travel, routes)
                total_windows[field] += total
                required_windows[field] += required
                windows[field] += total - required
                run, prev = 0, -2
                for n in pos:
                    run = run + 1 if n == prev + 1 else 1
                    consecutive = max(consecutive, run)
                    excess += int(run > p['settings']['max_consecutive'])
                    prev = n
            if field == 'group_id' and target:
                group_load_penalty += sum(group_day_penalty(n, target, p['settings'].get('require_all_days', False)) for n in counts)
            else:
                mean = sum(counts) / max(1, len(counts))
                balance += sum(abs(n - mean) for n in counts)
    ts = index(p, 'teachers')
    for lesson in lessons:
        teacher = ts.get(lesson['teacher_id'], {})
        key = f'{lesson["day"]}:{lesson["slot_id"]}'
        undesired += int(key in teacher.get('undesired', []) or bool(teacher.get('preferred') and key not in teacher['preferred']))
        late += max(0, positions.get(lesson['slot_id'], 0) - 2)
    w = p['settings']['weights']
    penalty = (w['windows'] * sum(windows.values()) + w['balance'] * (balance + group_load_penalty)
               + w['preferences'] * undesired + w['late'] * late + w['consecutive'] * excess)
    hard = conflicts(p, lessons)
    total = max(1, sum(plan['count'] for plan in p['plans']))
    return {'score': round(100 / (1 + penalty / (total * 10)), 1) if not hard else 0,
            'penalty': round(penalty, 2), 'hard_conflicts': len(hard), 'errors': hard,
            'student_windows': windows['group_id'], 'teacher_windows': windows['teacher_id'],
            'student_transfer_windows': required_windows['group_id'], 'teacher_transfer_windows': required_windows['teacher_id'],
            'student_total_windows': total_windows['group_id'], 'teacher_total_windows': total_windows['teacher_id'],
            'empty_student_days': empty_days, 'undesired': undesired, 'balance': round(balance, 2), 'group_load_penalty': group_load_penalty,
            'max_consecutive': consecutive, 'overloaded_runs': excess,
            'average_daily': round(sum(len(lesson_units(p, l, groups)) for l in lessons) / max(1, len(units) * len(working_days)), 2),
            'scheduled_events': len(lessons), 'group_lesson_count': sum(len(lesson_groups(l)) for l in lessons),
            'room_utilization': round(100 * len(lessons) / max(1, len(p['rooms']) * len(working_days) * len(slots)), 1)}

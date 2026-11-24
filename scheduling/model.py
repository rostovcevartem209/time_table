from datetime import date
from collections import defaultdict
import math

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
    for kind in ('faculties', 'departments', 'buildings', 'programs', 'curricula', 'groups', 'teachers', 'subjects', 'rooms', 'slots', 'plans'):
        rows = p.get(kind, [] if kind in ('faculties', 'departments', 'buildings', 'programs', 'curricula') else None)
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
    settings = p.get('settings', {})
    if not isinstance(settings, dict) or not isinstance(settings.get('weights'), dict):
        raise Invalid('Настройки и приоритеты должны быть объектами.')
    days = settings.get('days')
    if not isinstance(days, list) or not days or len(set(days)) != len(days) or any(type(d) is not int or d not in range(7) for d in days):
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
    for t in p['teachers']:
        if any(x not in subjects for x in t['subject_ids']):
            raise Invalid(f'{t["name"]}: неизвестная дисциплина.')
    for s in p['subjects']:
        if any(x not in teachers for x in s['teacher_ids']):
            raise Invalid(f'{s["name"]}: неизвестный преподаватель.')
        if any(x not in rooms for x in s.get('room_ids', [])):
            raise Invalid(f'{s["name"]}: неизвестная аудитория.')
    pairs = set()
    for plan in p['plans']:
        if plan.get('group_id') not in groups or plan.get('subject_id') not in subjects:
            raise Invalid('Учебный план ссылается на отсутствующую группу или дисциплину.')
        positive(plan, 'count')
        for key, catalog in (('teacher_ids', teachers), ('room_ids', rooms)):
            if key in plan:
                strings(plan, key)
                if any(value not in catalog for value in plan[key]):
                    raise Invalid('Учебная нагрузка ссылается на отсутствующий ресурс.')
        subject = subjects[plan['subject_id']]
        for tid in plan.get('teacher_ids', []):
            if subject['id'] not in teachers[tid]['subject_ids'] or (subject['teacher_ids'] and tid not in subject['teacher_ids']):
                raise Invalid('Преподаватель учебного плана не имеет квалификации по дисциплине.')
        pair = (plan['group_id'], plan['subject_id'])
        if pair in pairs:
            raise Invalid('Для группы и дисциплины уже существует учебный план.')
        pairs.add(pair)
    if sum(plan['count'] for plan in p['plans']) > MAX_WEEKLY_LESSONS:
        raise Invalid(f'Поддерживается до {MAX_WEEKLY_LESSONS} занятий в неделю во всём учебном плане.')
    for kind in ('teachers', 'rooms', 'groups'):
        for row in p[kind]:
            availability = row.get('availability')
            if availability is not None:
                if not isinstance(availability, dict):
                    raise Invalid('Доступность должна быть объектом: день → список id слотов.')
                for d, values in availability.items():
                    if str(d) not in [str(n) for n in range(7)] or not isinstance(values, list) or any(v not in slots for v in values):
                        raise Invalid('Некорректный день или слот в доступности.')
            for key in ('preferred', 'undesired'):
                if key in row:
                    strings(row, key)
                    valid = {f'{d}:{s}' for d in range(7) for s in slots}
                    if any(v not in valid for v in row[key]):
                        raise Invalid('Пожелания должны иметь формат день:id_слота.')
    return p

def available(row, day, slot):
    a = row.get('availability')
    return a is None or slot in a.get(str(day), [])

def transfer_conflict(first, second, transfer):
    """Intervals are (start minute, end minute, building ID)."""
    if not transfer or not first[2] or not second[2] or first[2] == second[2]:
        return False
    gap = max(first[0], second[0]) - min(first[1], second[1])
    return 0 <= gap < transfer

def requirements(p):
    return [{'id': f'{plan["id"]}:{n}', 'plan_id': plan['id'], 'group_id': plan['group_id'], 'subject_id': plan['subject_id'],
             **{key: plan[key] for key in ('teacher_ids', 'room_ids') if key in plan}}
            for plan in p['plans'] for n in range(plan['count'])]

def eligible(p, req, day, slot_id, teacher_id, room_id):
    indexes = tuple(index(p, kind) for kind in ('groups', 'subjects', 'teachers', 'rooms', 'slots'))
    return _eligibility_errors(p, indexes, req, day, slot_id, teacher_id, room_id)

def _eligibility_errors(p, indexes, req, day, slot_id, teacher_id, room_id):
    groups, subjects, teachers, rooms, slots = indexes
    errors = []
    if day not in p['settings']['days'] or slot_id not in slots:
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
    if r['capacity'] < g['size']:
        errors.append(f'Аудитория {r["name"]}: {r["capacity"]} мест для группы из {g["size"]} студентов.')
    if s.get('room_ids') and room_id not in s['room_ids']:
        errors.append(f'Аудитория {r["name"]} не входит в список допустимых для «{s["name"]}».')
    if s.get('room_type') and s['room_type'] != r['type']:
        errors.append(f'Нужна аудитория типа «{s["room_type"]}».')
    if not set(s['equipment']).issubset(r['equipment']):
        errors.append('В аудитории отсутствует необходимое оборудование.')
    if slot_id in slots and minutes(slots[slot_id]['end']) - minutes(slots[slot_id]['start']) < s['duration']:
        errors.append('Продолжительность занятия превышает длительность слота.')
    for row, label in ((g, 'Группа'), (t, 'Преподаватель'), (r, 'Аудитория')):
        if not available(row, day, slot_id):
            errors.append(f'{label} {row["name"]} недоступна/недоступен в это время.')
    return errors

def conflicts(p, lessons, complete=True):
    reqs = {r['id']: r for r in requirements(p)}
    errors, seen, occupancy, daily = [], set(), {}, {}
    indexes = tuple(index(p, kind) for kind in ('groups', 'subjects', 'teachers', 'rooms', 'slots'))
    teachers, rooms, slots = indexes[2:]
    travel = p['settings'].get('transfer_minutes', 0)
    itineraries = defaultdict(list)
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
        errors.extend(_eligibility_errors(p, indexes, req, l.get('day'), l.get('slot_id'), l.get('teacher_id'), l.get('room_id')))
        for field, label in (('group_id', 'группы'), ('teacher_id', 'преподавателя'), ('room_id', 'аудитории')):
            key = (field, l.get(field), l.get('day'), l.get('slot_id'))
            if key in occupancy:
                errors.append(f'Конфликт {label}: одновременно назначены занятия {occupancy[key]} и {lid}.')
            occupancy[key] = lid
        key = (l.get('teacher_id'), l.get('day'))
        daily[key] = daily.get(key, 0) + 1
        slot, room = slots.get(l.get('slot_id')), rooms.get(l.get('room_id'))
        if travel and slot and room:
            interval = (minutes(slot['start']), minutes(slot['end']), room.get('building_id'))
            for field in ('group_id', 'teacher_id'):
                itineraries[field, l.get(field), l.get('day')].append(interval)
    for (tid, day), count in daily.items():
        if tid in teachers and count > teachers[tid]['max_daily']:
            errors.append(f'{teachers[tid]["name"]}: превышен максимум занятий в день ({count}).')
    for (field, entity, day), intervals in itineraries.items():
        ordered = sorted((interval for interval in intervals if interval[2]), key=lambda interval: interval[:2])
        for first, second in zip(ordered, ordered[1:]):
            if transfer_conflict(first, second, travel):
                label = 'группы' if field == 'group_id' else 'преподавателя'
                errors.append(f'Недостаточно времени для перехода {label} {entity} между корпусами, день {day + 1}.')
    if complete and seen != set(reqs):
        errors.append(f'Не размещено занятий: {len(set(reqs) - seen)}.')
    return list(dict.fromkeys(errors))

def group_day_penalty(count, target):
    return (count - target) ** 2 if count else 0

def metrics(p, lessons):
    slots = sorted(p['slots'], key=lambda s: minutes(s['start']))
    positions = {s['id']: i for i, s in enumerate(slots)}
    windows = {'group_id': 0, 'teacher_id': 0}
    consecutive, excess, balance, undesired, late, group_load_penalty = 0, 0, 0, 0, 0, 0
    target = p['settings'].get('target_group_daily', 0)
    for field in windows:
        occupied = defaultdict(set)
        for lesson in lessons:
            if lesson['slot_id'] in positions:
                occupied[lesson[field], lesson['day']].add(positions[lesson['slot_id']])
        entities = p['groups'] if field == 'group_id' else p['teachers']
        for entity in entities:
            counts = []
            for day in p['settings']['days']:
                pos = sorted(occupied.get((entity['id'], day), ()))
                counts.append(len(pos))
                if pos:
                    windows[field] += pos[-1] - pos[0] + 1 - len(pos)
                run = 0; prev = -2
                for n in pos:
                    run = run + 1 if n == prev + 1 else 1
                    consecutive = max(consecutive, run)
                    excess += int(run > p['settings']['max_consecutive'])
                    prev = n
            if field == 'group_id' and target:
                group_load_penalty += sum(group_day_penalty(n, target) for n in counts)
            else:
                mean = sum(counts) / len(counts)
                balance += sum(abs(n - mean) for n in counts)
    ts = index(p, 'teachers')
    for l in lessons:
        t = ts.get(l['teacher_id'], {})
        key = f'{l["day"]}:{l["slot_id"]}'
        undesired += int(key in t.get('undesired', []) or bool(t.get('preferred') and key not in t['preferred']))
        late += max(0, positions.get(l['slot_id'], 0) - 2)
    w = p['settings']['weights']
    penalty = (w['windows'] * sum(windows.values()) + w['balance'] * (balance + group_load_penalty)
               + w['preferences'] * undesired + w['late'] * late + w['consecutive'] * excess)
    hard = conflicts(p, lessons)
    total = max(1, sum(plan['count'] for plan in p['plans']))
    return {'score': round(100 / (1 + penalty / (total * 10)), 1) if not hard else 0,
            'penalty': round(penalty, 2), 'hard_conflicts': len(hard), 'errors': hard,
            'student_windows': windows['group_id'], 'teacher_windows': windows['teacher_id'],
            'undesired': undesired, 'balance': round(balance, 2), 'group_load_penalty': group_load_penalty,
            'max_consecutive': consecutive,
            'overloaded_runs': excess, 'average_daily': round(len(lessons) / max(1, len(p['groups']) * len(p['settings']['days'])), 2),
            'room_utilization': round(100 * len(lessons) / max(1, len(p['rooms']) * len(p['settings']['days']) * len(slots)), 1)}

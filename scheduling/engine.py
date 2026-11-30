"""Генетический поиск с декодированием и агентный аукцион ресурсов.

Все размещения проходят жёсткие ограничения. Ограниченный поиск не является
доказательством несовместимости, если исчерпан бюджет поиска.
"""
import random
import time
import math
from collections import Counter, defaultdict
from .student_rules import student_units, lesson_units, effective_days, gap_counts, meal_possible
from .model import Invalid, requirements, available, conflicts, group_day_penalty, metrics, index, minutes, transfer_conflict, travel_times, validate_project, lesson_groups

class CannotSchedule(Invalid):
    pass

class Cancelled(Invalid):
    pass

def domains(p, reqs, deadline=float('inf'), cancelled=lambda: False):
    result = {}
    cache = {}
    groups, subjects = index(p, 'groups'), index(p, 'subjects')
    units = student_units(p)
    working_days = effective_days(p)
    slot_lengths = {s['id']: minutes(s['end']) - minutes(s['start']) for s in p['slots']}
    for req in reqs:
        key = (tuple(lesson_units(p, req, groups)), req['subject_id'], tuple(req.get('teacher_ids', [])), tuple(req.get('room_ids', [])))
        if key in cache:
            result[req['id']] = cache[key]
            continue
        members = [groups[gid] for gid in lesson_groups(req)]
        required_size = sum(units[uid]['size'] for uid in lesson_units(p, req, groups))
        subject = subjects[req['subject_id']]
        daily_limit = p['settings'].get('max_group_daily_hours', 0) * 45
        if daily_limit and subject['duration'] > daily_limit:
            result[req['id']] = []
            cache[key] = []
            continue
        teachers = [t for t in p['teachers'] if subject['id'] in t['subject_ids'] and (not subject['teacher_ids'] or t['id'] in subject['teacher_ids'])
                    and (not req.get('teacher_ids') or t['id'] in req['teacher_ids'])]
        allowed_rooms = set(subject.get('room_ids', ()))
        equipment = set(subject['equipment'])
        rooms = [r for r in p['rooms'] if r['capacity'] >= required_size
                 and (not req.get('room_ids') or r['id'] in req['room_ids'])
                 and (not allowed_rooms or r['id'] in allowed_rooms)
                 and (not subject.get('room_type') or subject['room_type'] == r['type'])
                 and equipment.issubset(r['equipment'])]
        candidates = []
        for day in working_days:
            for slot in p['slots']:
                if cancelled():
                    raise Cancelled('Построение отменено.')
                if time.perf_counter() >= deadline:
                    raise CannotSchedule('Истёк бюджет времени при подборе допустимых назначений. Увеличьте время генерации.')
                if not all(available(g, day, slot['id']) for g in members) or slot_lengths[slot['id']] < subject['duration']:
                    continue
                for teacher in teachers:
                    if not available(teacher, day, slot['id']):
                        continue
                    for room in rooms:
                        if len(candidates) % 256 == 0 and (cancelled() or time.perf_counter() >= deadline):
                            if cancelled():
                                raise Cancelled('Построение отменено.')
                            raise CannotSchedule('Истёк бюджет подбора назначений. Увеличьте время генерации.')
                        if available(room, day, slot['id']):
                            candidates.append({'day': day, 'slot_id': slot['id'], 'teacher_id': teacher['id'], 'room_id': room['id']})
        result[req['id']] = candidates
        cache[key] = candidates
    return result

def generate(p, algorithm='genetic', existing=None, preserve_groups=None, preserve_teachers=None,
             attempts=12, generations=12, seed=42, time_limit=15, progress=None, cancelled=None):
    progress = progress or (lambda **values: None)
    cancelled = cancelled or (lambda: False)
    if cancelled():
        raise Cancelled('Построение отменено.')
    validate_project(p)
    if not isinstance(time_limit, (int, float)) or not math.isfinite(time_limit) or time_limit <= 0:
        raise Invalid('Время поиска должно быть конечным положительным числом.')
    for values, kind in ((preserve_groups, 'groups'), (preserve_teachers, 'teachers')):
        if values is not None and (not isinstance(values, list) or any(not isinstance(v, str) or v not in index(p, kind) for v in values)):
            raise Invalid('Выбраны неизвестные группы или преподаватели для сохранения занятий.')
    if algorithm not in ('genetic', 'multiagent'):
        raise Invalid('Неизвестный алгоритм.')
    if not p['plans']:
        raise CannotSchedule('Учебный план пуст. Добавьте занятия для групп.')
    start = time.perf_counter()
    deadline = start + time_limit
    rng = random.Random(seed)
    reqs = requirements(p)
    reqmap = {r['id']: r for r in reqs}
    units = student_units(p)
    working_days = effective_days(p)
    req_units = {r['id']: lesson_units(p, r) for r in reqs}
    def attendees(row):
        return req_units[row['id']]
    minimum_daily = max(p['settings'].get('min_group_daily', 0), int(p['settings'].get('require_all_days', False)))
    every_day = p['settings'].get('require_all_days', False)
    meal_enabled = bool(p['settings'].get('meal_break_minutes'))
    locks = []
    for l in existing or []:
        if l.get('locked') or set(lesson_groups(l)).intersection(preserve_groups or []) or l['teacher_id'] in (preserve_teachers or []):
            if l['id'] not in reqmap:
                raise CannotSchedule('Закреплённое занятие отсутствует в актуальном учебном плане.')
            locks.append(dict(l))
    errors = conflicts(p, locks, complete=False)
    if errors:
        raise CannotSchedule('Закреплённые занятия несовместимы: ' + ' '.join(errors))
    progress(stage='Подбор ресурсов', placed=0, total=len(reqs))
    ds = domains(p, reqs, deadline, cancelled)
    groups, subjects = index(p, 'groups'), index(p, 'subjects')
    demand_by_group = Counter()
    minutes_by_group = Counter()
    plans_by_group = defaultdict(dict)
    for r in reqs:
        if not ds[r['id']]:
            raise CannotSchedule(f'Для группы {groups[r["group_id"]]["name"]}, дисциплины «{subjects[r["subject_id"]]["name"]}» нет подходящих назначений. Проверьте квалификацию, доступность, вместимость, оборудование и длительность пары.')
        for gid in attendees(r):
            demand_by_group[gid] += 1
            minutes_by_group[gid] += subjects[r['subject_id']]['duration']
            plans_by_group[gid][r['plan_id']] = ds[r['id']]
    for gid, plans in plans_by_group.items():
        if every_day and demand_by_group[gid] < minimum_daily * len(working_days):
            raise CannotSchedule(f'{units[gid]["name"]}: для {len(working_days)} дней по {minimum_daily} пары нужно увеличить учебную нагрузку.')
        possible = {(c['day'], c['slot_id']) for options in plans.values() for c in options}
        daily_minutes = p['settings'].get('max_group_daily_hours', 0) * 45
        if daily_minutes and minutes_by_group[gid] > daily_minutes * len({day for day, _ in possible}):
            raise CannotSchedule(f'Для группы {units[gid]["name"]} недельная нагрузка не помещается в доступные дни с заданным пределом академических часов.')
        if every_day and any(sum(d == day for d, _ in possible) < minimum_daily for day in working_days):
            raise CannotSchedule(f'{units[gid]["name"]}: доступность ресурсов не позволяет назначить минимум пар в каждый рабочий день.')
        if demand_by_group[gid] > len(possible):
            raise CannotSchedule(f'Для группы {units[gid]["name"]} требуется {demand_by_group[gid]} занятий, доступно только {len(possible)} подходящих временных слотов.')
    forced_teacher_demand = Counter()
    forced_teacher_slots = defaultdict(set)
    for req in reqs:
        options = ds[req['id']]
        tids = {c['teacher_id'] for c in options}
        if len(tids) == 1:
            tid = next(iter(tids))
            forced_teacher_demand[tid] += 1
            forced_teacher_slots[tid].update((c['day'], c['slot_id']) for c in options)
    for teacher in p['teachers']:
        tid = teacher['id']
        days = Counter(day for day, _ in forced_teacher_slots[tid])
        capacity = min(teacher.get('max_weekly', len(reqs)), sum(min(n, teacher['max_daily']) for n in days.values()))
        if forced_teacher_demand[tid] > capacity:
            raise CannotSchedule(f'Преподавателю {teacher["name"]} назначено {forced_teacher_demand[tid]} обязательных занятий, доступно не более {capacity} с учётом дневного/недельного лимита и доступности.')
    locked_ids = {lesson['id'] for lesson in locks}
    remaining = [r for r in reqs if r['id'] not in locked_ids]
    remaining_by_plan = defaultdict(list)
    for r in remaining:
        remaining_by_plan[r['plan_id']].append(r)
    plan_options = {pid: ds[rows[0]['id']] for pid, rows in remaining_by_plan.items()}
    all_options = {pid: (1 << len(options)) - 1 for pid, options in plan_options.items()}
    options_per_time = {pid: len(options) / len({(c['day'], c['slot_id']) for c in options})
                        for pid, options in plan_options.items()}
    # Each bit represents one assignment. Reserving a resource blocks all
    # affected assignments without scanning every plan's options again.
    blocked_by_resource = defaultdict(dict)
    slot_intervals = {s['id']: (minutes(s['start']), minutes(s['end'])) for s in p['slots']}
    buildings = {r['id']: r.get('building_id') for r in p['rooms']}
    travel = p['settings'].get('transfer_minutes', 0)
    routes = travel_times(p['settings'])
    used_buildings = {b for b in buildings.values() if b}
    travel_neighbors = {}
    def neighbors(slot, building):
        key = slot, building
        if key not in travel_neighbors:
            travel_neighbors[key] = [(sid, bid) for sid, interval in slot_intervals.items() for bid in used_buildings
                                     if transfer_conflict((*slot_intervals[slot], building), (*interval, bid), travel, routes)]
        return travel_neighbors[key]
    group_limit = p['settings'].get('max_group_daily_hours', 0) * 45
    durations = {subjects[r['subject_id']]['duration'] for r in reqs}
    progress(stage='Индексирование ограничений', placed=0, total=len(reqs))
    for pid, options in plan_options.items():
        if cancelled():
            raise Cancelled('Построение отменено.')
        if time.perf_counter() >= deadline:
            raise CannotSchedule('Истёк бюджет индексирования ограничений. Увеличьте время генерации.')
        gids = attendees(remaining_by_plan[pid][0])
        masks = defaultdict(int)
        for i, option in enumerate(options):
            if i % 256 == 0:
                if cancelled():
                    raise Cancelled('Построение отменено.')
                if time.perf_counter() >= deadline:
                    raise CannotSchedule('Истёк бюджет индексирования ограничений.')
            day, slot = option['day'], option['slot_id']
            teacher, room = option['teacher_id'], option['room_id']
            bit = 1 << i
            for resource in ([('group', gid, day, slot) for gid in gids] +
                             [('teacher', teacher, day, slot), ('room', room, day, slot), ('daily', teacher, day), ('weekly', teacher)]):
                masks[resource] |= bit
            if minimum_daily:
                for gid in gids:
                    masks['coverage', gid, day] |= bit
            if group_limit:
                for gid in gids:
                    masks['group_duration', gid, day, subjects[remaining_by_plan[pid][0]['subject_id']]['duration']] |= bit
            if buildings[room]:
                for field, entity in [*(('group', gid) for gid in gids), ('teacher', teacher)]:
                    masks['travel_at', field, entity, day, slot, buildings[room]] |= bit
        for resource, mask in masks.items():
            blocked_by_resource[resource][pid] = mask

    def candidates(pid, mask):
        options = plan_options[pid]
        while mask:
            bit = mask & -mask
            yield options[bit.bit_length() - 1]
            mask ^= bit

    teachers = index(p, 'teachers')
    limits = {tid: teacher['max_daily'] for tid, teacher in teachers.items()}
    weekly_limits = {tid: teacher.get('max_weekly', len(reqs) + 1) for tid, teacher in teachers.items()}
    weights = p['settings']['weights']
    target = p['settings'].get('target_group_daily', 0)
    preferred_max = {}
    if target:
        for gid, total in demand_by_group.items():
            # For a fixed number of teaching days, an even split minimizes
            # the sum of squared deviations from the daily target.
            splits = []
            for days in ([len(working_days)] if every_day else range(1, min(total, len(working_days)) + 1)):
                low, extra = divmod(total, days)
                high = low + bool(extra)
                cost = (days - extra) * group_day_penalty(low, target) + extra * group_day_penalty(high, target)
                splits.append((cost, days, high))
            preferred_max[gid] = min(splits)[2]
    positions = {s['id']: i for i, s in enumerate(sorted(p['slots'], key=lambda s: minutes(s['start'])))}
    checked = 0
    evaluations = 0
    transfer_cache = {}
    slot_ranges = list(slot_intervals.values())
    best_partial = []
    blocked_request = None
    restarts = repairs = dead_ends = 0

    def construct(genome, agent=False, fixed=()):
        nonlocal checked, best_partial, blocked_request, dead_ends
        placed = [dict(lesson) for lesson in (*locks, *fixed)]
        fixed_ids = {lesson['id'] for lesson in placed}
        base_count = len(placed)
        group_positions = defaultdict(set)
        teacher_positions = defaultdict(set)
        daily = Counter()
        attendance_blocks = set()
        day_itineraries = defaultdict(dict)
        gap_delta_cache = defaultdict(dict)
        meal_cache = defaultdict(dict)
        student_total = Counter()
        group_daily_minutes = Counter()
        weekly = Counter()
        feasible = all_options.copy()
        active_blocks = defaultdict(dict)

        def block(resource, add, mapping=None):
            for pid, mask in (blocked_by_resource.get(resource, {}) if mapping is None else mapping).items():
                if add:
                    active_blocks[pid][resource] = mask
                    feasible[pid] &= ~mask
                else:
                    del active_blocks[pid][resource]
                    mask = all_options[pid]
                    for blocked in active_blocks[pid].values():
                        mask &= ~blocked
                    feasible[pid] = mask

        def reserve(lesson, add=True):
            day, slot = lesson['day'], lesson['slot_id']
            gids, teacher, room = attendees(lesson), lesson['teacher_id'], lesson['room_id']
            for gid in gids:
                student_total[gid] += 1 if add else -1
            if meal_enabled or routes or travel:
                interval = (*slot_intervals[slot], buildings[room])
                for field, entity in [*(('group', gid) for gid in gids), ('teacher', teacher)]:
                    gap_delta_cache.pop((field, entity, day), None)
                    meal_cache.pop((field, entity, day), None)
                    if add:
                        day_itineraries[field, entity, day][lesson['id']] = interval
                    else:
                        del day_itineraries[field, entity, day][lesson['id']]
            if group_limit:
                duration = subjects[lesson['subject_id']]['duration']
                for gid in gids:
                    before = group_daily_minutes[gid, day]
                    after = before + (duration if add else -duration)
                    group_daily_minutes[gid, day] = after
                    for candidate_duration in durations:
                        was_blocked = before + candidate_duration > group_limit
                        is_blocked = after + candidate_duration > group_limit
                        if was_blocked != is_blocked:
                            block(('group_duration', gid, day, candidate_duration), is_blocked)
            had_maximum = daily[teacher, day] == limits[teacher]
            had_weekly_maximum = weekly[teacher] == weekly_limits[teacher]
            for same in [*(group_positions[gid, day] for gid in gids), teacher_positions[teacher, day]]:
                if add:
                    same.add(positions[slot])
                else:
                    same.remove(positions[slot])
            if add:
                daily[teacher, day] += 1
                weekly[teacher] += 1
            else:
                daily[teacher, day] -= 1
                weekly[teacher] -= 1
            for resource in [*(('group', gid, day, slot) for gid in gids), ('teacher', teacher, day, slot), ('room', room, day, slot)]:
                block(resource, add)
            if (travel or routes) and buildings[room]:
                for field, entity in [*(('group', gid) for gid in gids), ('teacher', teacher)]:
                    key = ('transfer', field, entity, day, slot, buildings[room])
                    if key not in transfer_cache:
                        combined = defaultdict(int)
                        for other_slot, other_building in neighbors(slot, buildings[room]):
                            for pid, mask in blocked_by_resource.get(('travel_at', field, entity, day, other_slot, other_building), {}).items():
                                combined[pid] |= mask
                        transfer_cache[key] = dict(combined)
                    block(key, add, transfer_cache[key])
            if minimum_daily:
                for gid in gids:
                    counts = {d: len(group_positions[gid, d]) for d in working_days}
                    deficit = sum(max(0, minimum_daily - n) for n in counts.values() if every_day or n)
                    remaining_count = demand_by_group[gid] - student_total[gid]
                    for d, n in counts.items():
                        resource = ('coverage', gid, d)
                        blocked = ((n >= minimum_daily and remaining_count <= deficit) or
                                   (not every_day and n == 0 and remaining_count < minimum_daily))
                        if blocked != (resource in attendance_blocks):
                            block(resource, blocked)
                            if blocked:
                                attendance_blocks.add(resource)
                            else:
                                attendance_blocks.remove(resource)
            has_maximum = daily[teacher, day] == limits[teacher]
            if had_maximum != has_maximum:
                block(('daily', teacher, day), has_maximum)
            has_weekly_maximum = weekly[teacher] == weekly_limits[teacher]
            if had_weekly_maximum != has_weekly_maximum:
                block(('weekly', teacher), has_weekly_maximum)

        for lesson in placed:
            reserve(lesson)
        todo = {pid: sorted((r for r in rows if r['id'] not in fixed_ids),
                            key=lambda r: genome[r['id']][0], reverse=True)
                for pid, rows in remaining_by_plan.items()}
        demand = Counter(gid for rows in todo.values() for r in rows for gid in attendees(r))

        def bid(r, candidate):
            day, slot, tid = candidate['day'], candidate['slot_id'], candidate['teacher_id']
            teacher = teachers[tid]
            key = f'{day}:{slot}'
            pref = key in teacher.get('undesired', []) or (teacher.get('preferred') and key not in teacher['preferred'])
            position = positions[slot]
            group_load, windows = 0, 0
            def gap_change(same, field, entity):
                if not same:
                    return 0
                if travel or routes:
                    cache = gap_delta_cache[field, entity, day]
                    destination = buildings[candidate['room_id']]
                    if (slot, destination) not in cache:
                        current = list(day_itineraries[field, entity, day].values())
                        before, required_before = gap_counts(current, slot_ranges, travel, routes)
                        after, required_after = gap_counts([*current, (*slot_intervals[slot], destination)], slot_ranges, travel, routes)
                        cache[slot, destination] = (after - required_after) - (before - required_before)
                    return cache[slot, destination]
                before = max(same) - min(same) + 1 - len(same)
                return max(max(same), position) - min(min(same), position) + 1 - (len(same) + 1) - before
            for gid in attendees(r):
                same = group_positions.get((gid, day), ())
                count = len(same)
                load = count
                if target:
                    load = group_day_penalty(count + 1, target, every_day) - group_day_penalty(count, target, every_day)
                    if count >= preferred_max[gid]:
                        load += (target - 1) ** 2 + 1
                group_load += load
                windows += gap_change(same, 'group', gid)
            windows += gap_change(teacher_positions.get((tid, day), ()), 'teacher', tid)
            return (weights['balance'] * group_load + weights['late'] * max(0, position - 2)
                    + weights['preferences'] * bool(pref) + weights['windows'] * windows)

        def meal_fits(r, candidate):
            if not meal_enabled:
                return True
            day, tid = candidate['day'], candidate['teacher_id']
            interval = (*slot_intervals[candidate['slot_id']], buildings[candidate['room_id']])
            for field, entity in [*(('group', gid) for gid in attendees(r)), ('teacher', tid)]:
                cache = meal_cache[field, entity, day]
                key = candidate['slot_id'], interval[2]
                if key not in cache:
                    cache[key] = meal_possible([*day_itineraries[field, entity, day].values(), interval], p['settings'], travel, routes)
                if not cache[key]:
                    return False
            return True

        def select_lesson():
            nonlocal blocked_request
            if minimum_daily and any(sum(max(0, minimum_daily - len(group_positions[gid, d])) for d in working_days if every_day or group_positions[gid, d]) > demand_by_group[gid] - student_total[gid] for gid in demand_by_group):
                return None
            proposals = []
            group_proposals = {}
            # Shared lectures need the intersection of several groups' free
            # days. Place them before private practice fragments that could
            # exhaust a member's daily allowance independently.
            shared_pending = any(rows and len(attendees(rows[-1])) > 1 for rows in todo.values())
            for pid, lessons in todo.items():
                if not lessons:
                    continue
                # Repetitions of one plan position have identical placement options.
                r = lessons[-1]
                rid = r['id']
                mask = feasible[pid]
                if not mask:
                    blocked_request = r
                    return None
                if shared_pending and len(attendees(r)) == 1:
                    continue
                # Room alternatives should not make a lesson with only a few
                # free teaching times appear less constrained than it is.
                entry = (mask.bit_count() / options_per_time[pid], genome[rid][0], r, mask)
                if not agent:
                    proposals.append(entry)
                else:
                    for gid in attendees(r):
                        if gid not in group_proposals or entry[:2] < group_proposals[gid][:2]:
                            group_proposals[gid] = entry
            if not agent:
                return min(proposals, key=lambda entry: (min(entry[0] / demand[gid] for gid in attendees(entry[2])), entry[1]))
            urgency = min(entry[0] / demand[gid] for gid, entry in group_proposals.items())
            tied = (entry for gid, entry in group_proposals.items() if entry[0] / demand[gid] == urgency)
            return min(tied, key=lambda entry: (
                min(bid(entry[2], c) for c in candidates(entry[2]['plan_id'], entry[3])), entry[1]))

        # An explicit stack allows paths longer than Python's recursion limit.
        stack = []
        total = len(locks) + len(remaining)
        max_nodes = max(3000, 2 * len(remaining))
        nodes = 0
        peak, last_advance = base_count, 0
        stall_limit = max(100, min(800, len(remaining) // 3))
        def remember_partial():
            nonlocal best_partial
            if len(placed) > len(best_partial):
                best_partial = [dict(l) for l in placed]
        while len(placed) < total:
            if cancelled():
                raise Cancelled('Построение отменено.')
            if nodes % 50 == 0:
                progress(stage='Размещение занятий', placed=len(placed), total=total, evaluations=evaluations)
            if len(placed) > peak:
                peak, last_advance = len(placed), nodes
            if nodes >= max_nodes or nodes - last_advance >= stall_limit or time.perf_counter() >= deadline:
                remember_partial()
                return None
            nodes += 1
            choice = select_lesson()
            if choice is None:
                dead_ends += 1
                remember_partial()
            if choice is not None:
                _, _, r, mask = choice
                noise = genome[r['id']][1]
                options = sorted((c for c in candidates(r['plan_id'], mask) if meal_fits(r, c)),
                                 key=lambda candidate: bid(r, candidate) + noise * rng.random() * 8)
                if not options:
                    blocked_request = r
                    dead_ends += 1
                    remember_partial()
                todo[r['plan_id']].pop()
                for gid in attendees(r):
                    demand[gid] -= 1
                stack.append((r, iter(options)))
            while stack:
                if cancelled():
                    raise Cancelled('Построение отменено.')
                if time.perf_counter() >= deadline:
                    return None
                r, options = stack[-1]
                if len(placed) == base_count + len(stack):
                    reserve(placed.pop(), False)
                candidate = next(options, None)
                if candidate is None:
                    todo[r['plan_id']].append(r)
                    for gid in attendees(r):
                        demand[gid] += 1
                    stack.pop()
                    continue
                checked += 1
                lesson = {**r, **candidate, 'locked': False}
                placed.append(lesson)
                reserve(lesson)
                break
            else:
                return None
        return placed

    best = None
    population = []
    def evaluate(genome, agent=False, fixed=()):
        nonlocal evaluations, best
        lessons = construct(genome, agent, fixed)
        evaluations += 1
        if lessons is None: return None
        stats = metrics(p, lessons)
        if stats['hard_conflicts']:
            return None
        candidate = (stats['penalty'], genome, lessons, stats)
        if best is None or candidate[0] < best[0]: best = candidate
        return candidate
    attempts = max(4, min(40, int(attempts)))
    generations = max(1, min(80, int(generations)))
    completed_generations = 0
    reference = None
    def repair_fixed():
        nonlocal repairs
        repairs += 1
        free = [l for l in best_partial if l['id'] not in locked_ids]
        release = set()
        if blocked_request:
            affected_units = set(attendees(blocked_request))
            options = ds[blocked_request['id']]
            tids = {c['teacher_id'] for c in options}
            sampled = rng.sample(options, min(8, len(options)))
            room_times = {(c['room_id'], c['day'], c['slot_id']) for c in sampled}
            release.update(l['id'] for l in free if affected_units.intersection(attendees(l))
                           or l['teacher_id'] in tids or (l['room_id'], l['day'], l['slot_id']) in room_times)
        fraction = min(.4, .025 * (1 + repairs % 12))
        release.update(l['id'] for l in rng.sample(free, min(len(free), max(8, int(len(free) * fraction)))))
        progress(stage='Перестановка занятий после тупика', repairs=repairs, restarts=restarts, dead_ends=dead_ends)
        return [l for l in free if l['id'] not in release]

    def fresh_attempt(agent=False):
        nonlocal restarts
        restarts += 1
        genes = {r['id']: (rng.random(), rng.random()) for r in remaining}
        fixed = repair_fixed() if best_partial and restarts % 4 else ()
        progress(stage='Новая попытка поиска', restarts=restarts, repairs=repairs, dead_ends=dead_ends)
        return evaluate(genes, agent, fixed)
    if existing and len(existing) == len(reqs) and not conflicts(p, existing):
        # Start from a complete solution and rebuild a small unlocked part
        # before attempting a full search.
        reference = [dict(lesson) for lesson in existing]
        stats = metrics(p, reference)
        genes = {r['id']: (rng.random(), rng.random()) for r in remaining}
        best = (stats['penalty'], genes, reference, stats)
        if remaining:
            for _ in range(2):
                if time.perf_counter() >= deadline:
                    break
                chosen = rng.sample(remaining, min(32, len(remaining)))
                rebuild = {row['id'] for row in chosen}
                fixed = [l for l in best[2] if l['id'] not in locked_ids and l['id'] not in rebuild]
                candidate = evaluate(genes, algorithm == 'multiagent', fixed)
                if candidate:
                    population.append(candidate)
    for _ in range(attempts):
        if time.perf_counter() >= deadline: break
        candidate = fresh_attempt(algorithm == 'multiagent')
        if candidate: population.append(candidate)
    # Failed partial schedules are useful search state: reopen their conflict
    # neighborhood, with periodic full restarts. Never accept them as results.
    while best is None and time.perf_counter() < deadline:
        candidate = fresh_attempt(algorithm == 'multiagent')
        if candidate:
            population.append(candidate)
    if algorithm == 'genetic':
        for _ in range(generations):
            if not population or time.perf_counter() >= deadline: break
            population.sort(key=lambda c: c[0])
            elites = population[:max(2, len(population)//3)]
            offspring = elites[:2]
            while len(offspring) < attempts and time.perf_counter() < deadline:
                a, b = rng.choice(elites)[1], rng.choice(elites)[1]
                child = {}
                for r in remaining:
                    rid = r['id']
                    child[rid] = rng.choice((a[rid], b[rid]))
                    if rng.random() < .2: child[rid] = (rng.random(), rng.random())
                candidate = evaluate(child)
                if candidate: offspring.append(candidate)
            population = offspring
            completed_generations += 1
    else:
        # Independent bidding rounds adapt proposal order and placement preferences.
        for _ in range(generations * attempts):
            if time.perf_counter() >= deadline: break
            fresh_attempt(True)
            completed_generations += 1
    if best is None:
        raise CannotSchedule('Не удалось найти полное расписание в пределах бюджета поиска. Это не доказательство невозможности: проверьте общие ресурсы и закрепления, увеличьте время или измените seed.')
    _, _, lessons, stats = best
    return {'lessons': lessons, 'metrics': stats, 'algorithm': algorithm,
            'elapsed': round(time.perf_counter() - start, 3), 'checked': checked,
            'evaluations': evaluations, 'rounds': completed_generations, 'seed': seed,
            'reused_existing': lessons is reference,
            'restarts': restarts, 'repairs': repairs, 'dead_ends': dead_ends,
            'time_limited': time.perf_counter() >= deadline}

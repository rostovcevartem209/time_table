"""Генетический поиск с декодированием и агентный аукцион ресурсов.

Все размещения проходят жёсткие ограничения. Ограниченный поиск не является
доказательством несовместимости, если исчерпан бюджет поиска.
"""
import random
import time
from collections import Counter, defaultdict
from .model import Invalid, requirements, available, conflicts, group_day_penalty, metrics, index, minutes, transfer_conflict, validate_project

class CannotSchedule(Invalid):
    pass

class Cancelled(Invalid):
    pass

def domains(p, reqs, deadline=float('inf'), cancelled=lambda: False):
    result = {}
    cache = {}
    groups, subjects = index(p, 'groups'), index(p, 'subjects')
    slot_lengths = {s['id']: minutes(s['end']) - minutes(s['start']) for s in p['slots']}
    for req in reqs:
        key = (req['group_id'], req['subject_id'])
        if key in cache:
            result[req['id']] = cache[key]
            continue
        group, subject = groups[req['group_id']], subjects[req['subject_id']]
        teachers = [t for t in p['teachers'] if subject['id'] in t['subject_ids'] and (not subject['teacher_ids'] or t['id'] in subject['teacher_ids'])
                    and (not req.get('teacher_ids') or t['id'] in req['teacher_ids'])]
        allowed_rooms = set(subject.get('room_ids', ()))
        equipment = set(subject['equipment'])
        rooms = [r for r in p['rooms'] if r['capacity'] >= group['size']
                 and (not req.get('room_ids') or r['id'] in req['room_ids'])
                 and (not allowed_rooms or r['id'] in allowed_rooms)
                 and (not subject.get('room_type') or subject['room_type'] == r['type'])
                 and equipment.issubset(r['equipment'])]
        candidates = []
        for day in p['settings']['days']:
            for slot in p['slots']:
                if cancelled():
                    raise Cancelled('Построение отменено.')
                if time.perf_counter() >= deadline:
                    raise CannotSchedule('Истёк бюджет времени при подборе допустимых назначений. Увеличьте время генерации.')
                if not available(group, day, slot['id']) or slot_lengths[slot['id']] < subject['duration']:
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
    if algorithm not in ('genetic', 'multiagent'):
        raise Invalid('Неизвестный алгоритм.')
    if not p['plans']:
        raise CannotSchedule('Учебный план пуст. Добавьте занятия для групп.')
    start = time.perf_counter()
    deadline = start + time_limit
    rng = random.Random(seed)
    reqs = requirements(p)
    reqmap = {r['id']: r for r in reqs}
    locks = []
    for l in existing or []:
        if l.get('locked') or l['group_id'] in (preserve_groups or []) or l['teacher_id'] in (preserve_teachers or []):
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
    plans_by_group = defaultdict(dict)
    for r in reqs:
        if not ds[r['id']]:
            raise CannotSchedule(f'Для группы {groups[r["group_id"]]["name"]}, дисциплины «{subjects[r["subject_id"]]["name"]}» нет подходящих назначений. Проверьте квалификацию, доступность, вместимость, оборудование и длительность пары.')
        gid = r['group_id']
        demand_by_group[gid] += 1
        plans_by_group[gid][r['plan_id']] = ds[r['id']]
    for gid, plans in plans_by_group.items():
        possible = {(c['day'], c['slot_id']) for options in plans.values() for c in options}
        if demand_by_group[gid] > len(possible):
            raise CannotSchedule(f'Для группы {groups[gid]["name"]} требуется {demand_by_group[gid]} занятий, доступно только {len(possible)} подходящих временных слотов.')
    locked_ids = {lesson['id'] for lesson in locks}
    remaining = [r for r in reqs if r['id'] not in locked_ids]
    remaining_by_plan = defaultdict(list)
    for r in remaining:
        remaining_by_plan[r['plan_id']].append(r)
    plan_options = {pid: ds[rows[0]['id']] for pid, rows in remaining_by_plan.items()}
    all_options = {pid: (1 << len(options)) - 1 for pid, options in plan_options.items()}
    # Each bit represents one assignment. Reserving a resource blocks all
    # affected assignments without scanning every plan's options again.
    blocked_by_resource = defaultdict(dict)
    slot_intervals = {s['id']: (minutes(s['start']), minutes(s['end'])) for s in p['slots']}
    buildings = {r['id']: r.get('building_id') for r in p['rooms']}
    travel = p['settings'].get('transfer_minutes', 0)
    transfer_blocks = {}
    if travel:
        for sid, interval in slot_intervals.items():
            for building in set(buildings.values()) - {None, ''}:
                transfer_blocks[sid, building] = [
                    (other_sid, other_building)
                    for other_sid, other_interval in slot_intervals.items()
                    for other_building in set(buildings.values()) - {None, ''}
                    if transfer_conflict((*interval, building), (*other_interval, other_building), travel)]
    progress(stage='Индексирование ограничений', placed=0, total=len(reqs))
    for pid, options in plan_options.items():
        if cancelled():
            raise Cancelled('Построение отменено.')
        if time.perf_counter() >= deadline:
            raise CannotSchedule('Истёк бюджет индексирования ограничений. Увеличьте время генерации.')
        gid = remaining_by_plan[pid][0]['group_id']
        masks = defaultdict(int)
        for i, option in enumerate(options):
            day, slot = option['day'], option['slot_id']
            teacher, room = option['teacher_id'], option['room_id']
            bit = 1 << i
            for resource in (('group', gid, day, slot), ('teacher', teacher, day, slot),
                             ('room', room, day, slot), ('daily', teacher, day)):
                masks[resource] |= bit
            for anchor_slot, anchor_building in transfer_blocks.get((slot, buildings[room]), ()):
                for field, entity in (('group', gid), ('teacher', teacher)):
                    masks['transfer', field, entity, day, anchor_slot, anchor_building] |= bit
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
    weights = p['settings']['weights']
    target = p['settings'].get('target_group_daily', 0)
    preferred_max = {}
    if target:
        for gid, total in demand_by_group.items():
            # For a fixed number of teaching days, an even split minimizes
            # the sum of squared deviations from the daily target.
            splits = []
            for days in range(1, min(total, len(p['settings']['days'])) + 1):
                low, extra = divmod(total, days)
                high = low + bool(extra)
                cost = (days - extra) * group_day_penalty(low, target) + extra * group_day_penalty(high, target)
                splits.append((cost, days, high))
            preferred_max[gid] = min(splits)[2]
    positions = {s['id']: i for i, s in enumerate(sorted(p['slots'], key=lambda s: minutes(s['start'])))}
    checked = 0
    evaluations = 0

    def construct(genome, agent=False, fixed=()):
        nonlocal checked
        placed = [dict(lesson) for lesson in (*locks, *fixed)]
        fixed_ids = {lesson['id'] for lesson in placed}
        base_count = len(placed)
        group_positions = defaultdict(set)
        daily = Counter()
        feasible = all_options.copy()
        active_blocks = defaultdict(dict)

        def block(resource, add):
            for pid, mask in blocked_by_resource.get(resource, {}).items():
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
            group, teacher, room = lesson['group_id'], lesson['teacher_id'], lesson['room_id']
            same = group_positions[group, day]
            had_maximum = daily[teacher, day] == limits[teacher]
            if add:
                same.add(positions[slot])
                daily[teacher, day] += 1
            else:
                same.remove(positions[slot])
                daily[teacher, day] -= 1
            for resource in (('group', group, day, slot), ('teacher', teacher, day, slot),
                             ('room', room, day, slot)):
                block(resource, add)
            if travel and buildings[room]:
                for field, entity in (('group', group), ('teacher', teacher)):
                    block(('transfer', field, entity, day, slot, buildings[room]), add)
            has_maximum = daily[teacher, day] == limits[teacher]
            if had_maximum != has_maximum:
                block(('daily', teacher, day), has_maximum)

        for lesson in placed:
            reserve(lesson)
        todo = {pid: sorted((r for r in rows if r['id'] not in fixed_ids),
                            key=lambda r: genome[r['id']][0], reverse=True)
                for pid, rows in remaining_by_plan.items()}
        demand = Counter(r['group_id'] for rows in todo.values() for r in rows)

        def bid(r, candidate):
            day, slot, tid = candidate['day'], candidate['slot_id'], candidate['teacher_id']
            same = group_positions.get((r['group_id'], day), ())
            teacher = teachers[tid]
            key = f'{day}:{slot}'
            pref = key in teacher.get('undesired', []) or (teacher.get('preferred') and key not in teacher['preferred'])
            position = positions[slot]
            distance = min((abs(position - other) for other in same), default=0)
            count = len(same)
            group_load = count
            if target:
                group_load = group_day_penalty(count + 1, target) - group_day_penalty(count, target)
                if count >= preferred_max[r['group_id']]:
                    group_load += (target - 1) ** 2 + 1
            return (weights['balance'] * group_load + weights['late'] * max(0, position - 2)
                    + weights['preferences'] * bool(pref) + weights['windows'] * max(0, distance - 1))

        def select_lesson():
            proposals = []
            group_proposals = {}
            for pid, lessons in todo.items():
                if not lessons:
                    continue
                # Repetitions of one plan position have identical placement options.
                r = lessons[-1]
                rid, gid = r['id'], r['group_id']
                mask = feasible[pid]
                if not mask:
                    return None
                entry = (mask.bit_count(), genome[rid][0], r, mask)
                if not agent:
                    proposals.append(entry)
                elif gid not in group_proposals or entry[:2] < group_proposals[gid][:2]:
                    group_proposals[gid] = entry
            if not agent:
                return min(proposals, key=lambda entry: (entry[0] / demand[entry[2]['group_id']], entry[1]))
            urgency = min(entry[0] / demand[gid] for gid, entry in group_proposals.items())
            tied = (entry for gid, entry in group_proposals.items() if entry[0] / demand[gid] == urgency)
            return min(tied, key=lambda entry: (
                min(bid(entry[2], c) for c in candidates(entry[2]['plan_id'], entry[3])), entry[1]))

        # An explicit stack allows paths longer than Python's recursion limit.
        stack = []
        total = len(locks) + len(remaining)
        max_nodes = max(3000, 2 * len(remaining))
        nodes = 0
        while len(placed) < total:
            if cancelled():
                raise Cancelled('Построение отменено.')
            if nodes % 50 == 0:
                progress(stage='Размещение занятий', placed=len(placed), total=total, evaluations=evaluations)
            if nodes >= max_nodes or time.perf_counter() >= deadline:
                return None
            nodes += 1
            choice = select_lesson()
            if choice is not None:
                _, _, r, mask = choice
                noise = genome[r['id']][1]
                options = sorted(candidates(r['plan_id'], mask),
                                 key=lambda candidate: bid(r, candidate) + noise * rng.random() * 8)
                todo[r['plan_id']].pop()
                demand[r['group_id']] -= 1
                stack.append((r, iter(options)))
            while stack:
                r, options = stack[-1]
                if len(placed) == base_count + len(stack):
                    reserve(placed.pop(), False)
                candidate = next(options, None)
                if candidate is None:
                    todo[r['plan_id']].append(r)
                    demand[r['group_id']] += 1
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
        candidate = (stats['penalty'], genome, lessons, stats)
        if best is None or candidate[0] < best[0]: best = candidate
        return candidate
    attempts = max(4, min(40, int(attempts)))
    generations = max(1, min(80, int(generations)))
    completed_generations = 0
    reference = None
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
        genes = {r['id']: (rng.random(), rng.random()) for r in remaining}
        candidate = evaluate(genes, algorithm == 'multiagent')
        if candidate: population.append(candidate)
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
            genes = {r['id']: (rng.random(), rng.random()) for r in remaining}
            evaluate(genes, True)
            completed_generations += 1
    if best is None:
        raise CannotSchedule('Не удалось найти полное расписание в пределах бюджета поиска. Это не доказательство невозможности: проверьте общие ресурсы и закрепления, увеличьте время или измените seed.')
    _, _, lessons, stats = best
    return {'lessons': lessons, 'metrics': stats, 'algorithm': algorithm,
            'elapsed': round(time.perf_counter() - start, 3), 'checked': checked,
            'evaluations': evaluations, 'rounds': completed_generations, 'seed': seed,
            'reused_existing': lessons is reference,
            'time_limited': time.perf_counter() >= deadline}

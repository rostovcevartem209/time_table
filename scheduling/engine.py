"""Генетический поиск с декодированием и агентный аукцион ресурсов.

Все размещения проходят жёсткие ограничения. Ограниченный поиск не является
доказательством несовместимости, если исчерпан бюджет поиска.
"""
import random
import time
from .model import Invalid, requirements, available, conflicts, metrics, index, minutes, validate_project

class CannotSchedule(Invalid):
    pass

def domains(p, reqs):
    result = {}
    cache = {}
    groups, subjects = index(p, 'groups'), index(p, 'subjects')
    for req in reqs:
        key = (req['group_id'], req['subject_id'])
        if key in cache:
            result[req['id']] = cache[key]
            continue
        group, subject = groups[req['group_id']], subjects[req['subject_id']]
        teachers = [t for t in p['teachers'] if subject['id'] in t['subject_ids'] and (not subject['teacher_ids'] or t['id'] in subject['teacher_ids'])]
        rooms = [r for r in p['rooms'] if r['capacity'] >= group['size'] and (not subject.get('room_type') or subject['room_type'] == r['type']) and set(subject['equipment']).issubset(r['equipment'])]
        candidates = []
        for day in p['settings']['days']:
            for slot in p['slots']:
                if not available(group, day, slot['id']) or minutes(slot['end']) - minutes(slot['start']) < subject['duration']:
                    continue
                for teacher in teachers:
                    if not available(teacher, day, slot['id']):
                        continue
                    for room in rooms:
                        if available(room, day, slot['id']):
                            candidates.append({'day': day, 'slot_id': slot['id'], 'teacher_id': teacher['id'], 'room_id': room['id']})
        result[req['id']] = candidates
        cache[key] = candidates
    return result

def generate(p, algorithm='genetic', existing=None, preserve_groups=None, preserve_teachers=None,
             attempts=12, generations=12, seed=42, time_limit=15):
    validate_project(p)
    if algorithm not in ('genetic', 'multiagent'):
        raise Invalid('Неизвестный алгоритм.')
    if not p['plans']:
        raise CannotSchedule('Учебный план пуст. Добавьте занятия для групп.')
    start = time.perf_counter()
    deadline = start + time_limit
    rng = random.Random(seed)
    reqs = requirements(p)
    if len(reqs) > 250:
        raise Invalid('Для локальной версии поддерживается до 250 занятий в неделю.')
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
    ds = domains(p, reqs)
    groups, subjects = index(p, 'groups'), index(p, 'subjects')
    for r in reqs:
        if not ds[r['id']]:
            raise CannotSchedule(f'Для группы {groups[r["group_id"]]["name"]}, дисциплины «{subjects[r["subject_id"]]["name"]} нет подходящих назначений. Проверьте квалификацию, доступность, вместимость, оборудование и длительность пары.')
    for g in p['groups']:
        own = [r for r in reqs if r['group_id'] == g['id']]
        possible = {(c['day'], c['slot_id']) for r in own for c in ds[r['id']]}
        if len(own) > len(possible):
            raise CannotSchedule(f'Для группы {g["name"]} требуется {len(own)} занятий, доступно только {len(possible)} подходящих временных слотов.')
    remaining = [r for r in reqs if r['id'] not in {l['id'] for l in locks}]
    teachers = index(p, 'teachers')
    positions = {s['id']: i for i, s in enumerate(sorted(p['slots'], key=lambda s: minutes(s['start'])))}
    checked = 0
    evaluations = 0
    def construct(genome, agent=False):
        nonlocal checked
        placed = [dict(l) for l in locks]
        used = set()
        daily = {}
        def reserve(l, add=True):
            for f in ('group_id', 'teacher_id', 'room_id'):
                key = (f, l[f], l['day'], l['slot_id'])
                if add: used.add(key)
                else: used.remove(key)
            key = (l['teacher_id'], l['day'])
            daily[key] = daily.get(key, 0) + (1 if add else -1)
        for l in placed: reserve(l)
        def fits(r, c):
            return daily.get((c['teacher_id'], c['day']), 0) < teachers[c['teacher_id']]['max_daily'] and all(
                (f, r[f] if f == 'group_id' else c[f], c['day'], c['slot_id']) not in used
                for f in ('group_id', 'teacher_id', 'room_id'))
        nodes = 0
        def bid(r, c):
            w = p['settings']['weights']
            same = [l for l in placed if l['group_id'] == r['group_id'] and l['day'] == c['day']]
            teacher = teachers[c['teacher_id']]
            key = f'{c["day"]}:{c["slot_id"]}'
            pref = key in teacher.get('undesired', []) or (teacher.get('preferred') and key not in teacher['preferred'])
            distances = min((abs(positions[c['slot_id']] - positions[l['slot_id']]) for l in same), default=0)
            return w['balance'] * len(same) + w['late'] * max(0, positions[c['slot_id']] - 2) + w['preferences'] * bool(pref) + w['windows'] * max(0, distances - 1)
        def search(todo):
            nonlocal nodes, checked
            if not todo: return True
            if nodes >= 3000 or time.perf_counter() >= deadline: return False
            nodes += 1
            proposals = []
            # Each group agent proposes its most constrained outstanding lesson.
            group_proposals = {}
            for r in todo:
                options = [c for c in ds[r['id']] if fits(r, c)]
                if not options: return False
                entry = (len(options), genome[r['id']][0], r, options)
                if agent:
                    gid = r['group_id']
                    if gid not in group_proposals or entry[:2] < group_proposals[gid][:2]: group_proposals[gid] = entry
                else: proposals.append(entry)
            if agent:
                proposals = list(group_proposals.values())
                # Resource auction: scarcity per remaining group demand determines
                # urgency; the cheapest feasible placement breaks equal bids.
                demand = {gid: sum(r['group_id'] == gid for r in todo) for gid in group_proposals}
                winner = min(proposals, key=lambda x: (x[0] / demand[x[2]['group_id']], min(bid(x[2], c) for c in x[3]), x[1]))
            else:
                winner = min(proposals, key=lambda x: x[:2])
            _, _, r, options = winner
            # Negotiator awards scarce resources; rejected bids try another placement.
            noise = genome[r['id']][1]
            options.sort(key=lambda c: (bid(r, c) + noise * rng.random() * 8))
            for c in options:
                checked += 1
                l = {**r, **c, 'locked': False}
                placed.append(l); reserve(l)
                if search([x for x in todo if x['id'] != r['id']]): return True
                reserve(l, False); placed.pop()
            return False
        return placed if search(remaining) else None
    best = None
    population = []
    def evaluate(genome, agent=False):
        nonlocal evaluations, best
        lessons = construct(genome, agent)
        evaluations += 1
        if lessons is None: return None
        stats = metrics(p, lessons)
        candidate = (stats['penalty'], genome, lessons, stats)
        if best is None or candidate[0] < best[0]: best = candidate
        return candidate
    attempts = max(4, min(40, int(attempts)))
    generations = max(1, min(80, int(generations)))
    completed_generations = 0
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
            'time_limited': time.perf_counter() >= deadline}

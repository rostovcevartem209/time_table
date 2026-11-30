"""Student attendance units, calendar exclusions and non-contact workload."""
from collections import defaultdict
from datetime import date, timedelta


def student_units(project):
    result = {}
    for group in project['groups']:
        for subgroup in group.get('subgroups') or [group]:
            uid = f'{group["id"]}::{subgroup["id"]}' if group.get('subgroups') else group['id']
            result[uid] = dict(id=uid, group_id=group['id'], size=subgroup['size'],
                               name=group['name'] + (' / ' + subgroup['name'] if group.get('subgroups') else ''))
    return result


def lesson_units(project, lesson, groups=None):
    groups = groups if groups is not None else {g['id']: g for g in project['groups']}
    result = []
    for gid in lesson.get('group_ids', [lesson['group_id']]):
        subgroups = groups[gid].get('subgroups') or []
        if subgroups:
            result.extend(f'{gid}::{s["id"]}' for s in subgroups
                          if not lesson.get('subgroup_id') or s['id'] == lesson['subgroup_id'])
        else:
            result.append(gid)
    return result


def teaching_dates(project):
    settings = project['settings']
    current, end = date.fromisoformat(settings['period_start']), date.fromisoformat(settings['period_end'])
    excluded = set(settings.get('non_teaching_dates', []))
    while current <= end:
        if current.weekday() in settings['days'] and current.isoformat() not in excluded:
            yield current
        if current == end:
            break
        current += timedelta(days=1)


def effective_days(project):
    settings = project['settings']
    start, end = date.fromisoformat(settings['period_start']), date.fromisoformat(settings['period_end'])
    excluded = set(settings.get('non_teaching_dates', []))
    result = []
    for day in settings['days']:
        offset = (day - start.weekday()) % 7
        if offset > (end - start).days:
            continue
        actual = start + timedelta(days=offset)
        while actual <= end and actual.isoformat() in excluded:
            if (end - actual).days < 7:
                actual = None
                break
            actual += timedelta(days=7)
        if actual is not None and actual <= end:
            result.append(day)
    return result


def weekly_workload(project):
    units = student_units(project)
    groups = {g['id']: g for g in project['groups']}
    subjects = {s['id']: s for s in project['subjects']}
    result = {uid: dict(contact_minutes=0, self_study_hours=0, practice_hours=0) for uid in units}
    for plan in project['plans']:
        for uid in lesson_units(project, plan, groups):
            result[uid]['contact_minutes'] += subjects[plan['subject_id']]['duration'] * plan['count']
            for key in ('self_study_hours', 'practice_hours'):
                result[uid][key] += plan.get(key, 0)
    for uid, row in result.items():
        row.update(name=units[uid]['name'], group_id=units[uid]['group_id'],
                   contact_hours=round(row['contact_minutes'] / 45, 2),
                   total_hours=round(row['contact_minutes'] / 45 + row['self_study_hours'] + row['practice_hours'], 2))
    return result


def route_minutes(first, second, fallback, routes):
    if not first or not second or first == second:
        return 0
    return routes.get(tuple(sorted((first, second))), fallback)


def gap_counts(intervals, slots, fallback, routes):
    """Minimum number of whole empty slots needed for each campus trip.

    Windows beyond this minimum remain avoidable. Unknown campuses grant no
    travel exemption. Equal-time subgroup meetings are handled per unit.
    """
    ordered = sorted(intervals, key=lambda x: x[:2])
    total = required = 0
    for first, second in zip(ordered, ordered[1:]):
        between = [s for s in slots if first[1] <= s[0] and s[1] <= second[0]]
        total += len(between)
        travel = route_minutes(first[2], second[2], fallback, routes)
        if not travel or not between:
            continue
        # Could the same journey fit with fewer vacant pairs? Slide a gap
        # of k empty pairs across this interval, including its boundaries.
        starts = [first[1]] + [s[1] for s in between]
        ends = [s[0] for s in between] + [second[0]]
        minimum = next((k for k in range(len(between) + 1)
                        if any(ends[i + k] - starts[i] >= travel
                               for i in range(len(starts) - k))), len(between))
        required += minimum
    return total, required


def meal_possible(intervals, settings, fallback=0, routes=None):
    duration = settings.get('meal_break_minutes', 0)
    if not duration or not intervals:
        return True
    def minute(value):
        h, m = map(int, value.split(':'))
        return 60 * h + m
    start = minute(settings.get('meal_window_start', '12:00'))
    end = minute(settings.get('meal_window_end', '16:00'))
    ordered = sorted(intervals, key=lambda x: x[:2])
    boundaries = [(0, 0, None), *ordered, (1440, 1440, None)]
    for first, second in zip(boundaries, boundaries[1:]):
        travel = route_minutes(first[2], second[2], fallback, routes or {})
        a, b = first[1], second[0]
        # A continuous journey can occur before OR after a continuous meal.
        if (min(b - travel, end) - max(a, start) >= duration or
                min(b, end) - max(a + travel, start) >= duration):
            return True
    return False


def schedule_occurrences(project, lessons):
    by_day = defaultdict(list)
    for lesson in lessons:
        by_day[lesson['day']].append(lesson)
    for actual in teaching_dates(project):
        for lesson in by_day[actual.weekday()]:
            yield actual, lesson

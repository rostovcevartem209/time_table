"""Reproducible GUAP-inspired fixture. Published names, explicitly modeled staffing/load."""
import argparse
import hashlib
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

from .demo import demo
from .model import validate_project

CHECKED = '2026-11-24'
ROOT_URL = 'https://guap.ru/sveden/education/year-files?id='
FACULTIES = [
    ('i1', 'Институт аэрокосмических приборов и систем', 'bm', 'i01'),
    ('i2', 'Институт радиотехники и инфокоммуникационных технологий', 'bm', 'i02'),
    ('i3', 'Институт киберфизических систем', 'bm', 'i03'),
    ('i4', 'Институт информационных технологий и программирования', 'bm', 'i04'),
    ('f6', 'Гуманитарный факультет', 'gast', 'f06'),
    ('i8', 'Институт технологий предпринимательства и права', 'lens', 'i08'),
]
# Each row has twelve published discipline names, grouped here into modeled courses 2–4.
# The public program card confirms the names, not this semester placement or contact hours.
PROFILES = [
    ('inst', 'i1', '12.03.01', 'Приборостроение', 'Авиационные приборы и измерительно-вычислительные комплексы', 7091, 'Приборостроение', 'Измерительная лаборатория',
     ['Метрология', 'Механика', 'Материаловедение', 'Электротехника',
      'Электроника', 'Схемотехника', 'Физические основы получения информации', 'Основы автоматического управления',
      'Авиационные приборы и измерительно-вычислительные комплексы', 'Контроль и диагностика измерительно-вычислительных комплексов', 'Комплексирование информационно-измерительных устройств', 'Надежность авиационных приборов и ИВК']),
    ('nav', 'i1', '24.03.02', 'Системы управления движением и навигация', 'Приборы и системы ориентации, стабилизации и навигации', 7102, 'Навигация', 'Измерительная лаборатория',
     ['Метрология, стандартизация и сертификация', 'Материаловедение', 'Алгоритмизация и программирование', 'Инженерная графика и системы автоматизированного проектирования',
      'Гироскопические приборы и системы', 'Аэродинамика и динамика полета', 'Микропроцессорная техника в приборах, системах и комплексах', 'Надежность приборов и систем',
      'Инерциальные навигационные системы', 'Автоматизированные системы навигации и управления', 'Интеллектуальные системы', 'Испытание и техническое обслуживание приборов и систем ориентации, стабилизации и навигации']),
    ('radio', 'i2', '11.03.01', 'Радиотехника', 'Радиотехнические системы и их эксплуатация', 7112, 'Радиотехника', 'Радиотехническая лаборатория',
     ['Основы радиотехники', 'Радиотехнические цепи и сигналы', 'Основы спектрального анализа', 'Схемотехника аналоговых электронных устройств',
      'Статистическая радиотехника', 'Современные системы связи', 'Основы радиоавтоматики', 'Теория и техника СВЧ-тракта',
      'Радиолокационные системы дистанционного зондирования', 'Спутниковые системы навигации', 'Помехоустойчивость радиотехнических систем', 'Теория и практика эксплуатации радиотехнических систем']),
    ('telecom', 'i2', '11.03.02', 'Инфокоммуникационные технологии и системы связи', 'Коммуникационные технологии Интернета вещей', 7123, 'Инфокоммуникации', 'Сетевая лаборатория',
     ['Дискретная математика', 'Архитектура ЭВМ', 'Алгоритмы и структуры данных', 'Общая теория связи',
      'Интернет вещей', 'Базы данных', 'Моделирование инфокоммуникационных систем', 'Криптографические методы защиты информации',
      'Кибербезопасность в Интернете вещей', 'Надежность инфокоммуникационных систем', 'Компьютерное проектирование информационных систем', 'Основы помехоустойчивого кодирования']),
    ('robot', 'i3', '15.03.06', 'Мехатроника и робототехника', 'Цифровой инжиниринг робототехнических комплексов', 7135, 'Робототехника', 'Робототехническая лаборатория',
     ['Теоретическая механика', 'Прикладная механика', 'Электрический привод', 'Теория автоматического управления',
      'Программирование микроконтроллеров', 'Моделирование робототехнических систем', 'Информационные устройства и системы в робототехнике', 'Промышленная электроника',
      'Мобильная робототехника', 'Промышленная робототехника', 'Системы технического зрения', 'Управление роботами и робототехническими системами']),
    ('security', 'i3', '10.03.01', 'Информационная безопасность', 'Безопасность компьютерных систем', 7150, 'Информационная безопасность', 'Лаборатория защиты информации',
     ['Основы информационной безопасности', 'Дискретная математика', 'Архитектура ЭВМ', 'Математические основы криптологии',
      'Защита в операционных системах', 'Криптографические протоколы', 'Основы построения защищённых компьютерных сетей', 'Программно-аппаратные средства защиты информации',
      'Методы оценки безопасности компьютерных систем', 'Комплексная защита объектов информатизации', 'Администрирование средств защиты информации в компьютерных системах и сетях', 'Организационное и правовое обеспечение информационной безопасности']),
    ('ivt', 'i4', '09.03.01', 'Информатика и вычислительная техника', 'Компьютерные технологии, системы и сети', 7106, 'Вычислительные системы', 'Компьютерный класс',
     ['Алгоритмы и структуры данных', 'Дискретная математика', 'Организация ЭВМ и вычислительных систем', 'Теория автоматов',
      'Базы данных', 'Операционные системы', 'Сети ЭВМ и телекоммуникации', 'Схемотехника',
      'Защита информации', 'Системное программное обеспечение', 'Микроконтроллерные системы', 'Открытые системы']),
    ('software', 'i4', '09.03.04', 'Программная инженерия', 'Проектирование программных систем', 7146, 'Программная инженерия', 'Компьютерный класс',
     ['Алгоритмы и структуры данных', 'Дискретная математика', 'Объектно-ориентированное программирование', 'Архитектура ЭВМ и систем',
      'Операционные системы', 'Компьютерная графика', 'Вычислительная математика', 'Компьютерное моделирование',
      'Защита информации', 'Администрирование вычислительных сетей', 'Интеллектуальный анализ данных на основе методов машинного обучения', 'Обработка экспериментальных данных']),
    ('pr', 'f6', '42.03.01', 'Реклама и связи с общественностью', 'Реклама и связи с общественностью в коммерческой сфере', 7158, 'Реклама и коммуникации', 'Медиалаборатория',
     ['Основы теории коммуникации', 'Основы интегрированных коммуникаций (рекламы и связей с общественностью)', 'Деловые коммуникации', 'Маркетинг в профессиональной деятельности',
      'Организация связей с общественностью', 'Дизайн в рекламе', 'Маркетинговые исследования и ситуационный анализ', 'Интернет-маркетинг',
      'Антикризисные коммуникации', 'Медиаменеджмент', 'Организация рекламных и PR-агентств', 'Планирование и проведение коммуникационных кампаний']),
    ('hotel', 'f6', '43.03.03', 'Гостиничное дело', 'Организация гостиничных услуг', 7212, 'Гостиничное дело', 'Учебная гостиничная лаборатория',
     ['Организация гостиничной деятельности', 'Деловые коммуникации', 'Межкультурные коммуникации в гостеприимстве', 'Менеджмент в профессиональной деятельности',
      'Маркетинг в профессиональной деятельности', 'Документационное обеспечение в индустрии туризма и гостеприимства', 'Бухгалтерский учет и аудит', 'Интернет-маркетинг',
      'Инновации в гостиничном деле', 'Бизнес-планирование в профессиональной деятельности', 'Методы исследовательской деятельности', 'Логистика в сервисе']),
    ('econ', 'i8', '38.03.01', 'Экономика', 'Экономика предприятий и организаций', 7168, 'Экономика', 'Компьютерный класс',
     ['Бухгалтерский учет', 'Корпоративные финансы', 'Денежно-кредитные отношения организации', 'Информационные технологии в профессиональной деятельности',
      'Инвестиции', 'Комплексный экономический анализ финансово-хозяйственной деятельности', 'Макроэкономическое планирование и прогнозирование', 'Информационные системы экономики на предприятии',
      'Анализ финансовой отчётности', 'Бюджетирование на предприятии', 'Иностранные инвестиции', 'Информационные системы финансов и бухгалтерского учета']),
    ('law', 'i8', '40.03.01', 'Юриспруденция', 'Гражданское право', 7198, 'Право', 'Зал учебных судебных заседаний',
     ['Конституционное право', 'Административное право', 'Гражданское право', 'История государства и права России',
      'Гражданский процесс', 'Международное право', 'Налоговое право', 'Земельное право',
      'Арбитражный процесс', 'Жилищное право', 'Исполнительное производство', 'Банкротство юридических лиц']),
]
GROUP_LABELS = dict(inst='ПРБ', nav='НАВ', radio='РТ', telecom='ИКТ', robot='МР', security='ИБ',
                    ivt='ИВТ', software='ПИ', pr='РСО', hotel='ГД', econ='ЭК', law='ЮР')

FAMILIES = {
    'math': 'Математика', 'physics': 'Физика', 'language': 'Иностранные языки',
    'history': 'История и философия', 'sport': 'Физическая культура',
    'safety': 'Безопасность жизнедеятельности', 'intro': 'Базовая информатика',
    'inst': 'Приборостроение', 'nav': 'Навигация', 'radio': 'Радиотехника',
    'telecom': 'Инфокоммуникации', 'robot': 'Робототехника', 'security': 'Информационная безопасность',
    'ivt': 'Вычислительные системы', 'software': 'Программная инженерия',
    'pr': 'Реклама и коммуникации', 'hotel': 'Гостиничное дело', 'econ': 'Экономика', 'law': 'Право',
    'programming': 'Программирование', 'electronics': 'Электротехника и схемотехника',
    'mechanics': 'Механика', 'graphics': 'Инженерная графика',
}
ROOMS = {
    'Лекционная': ['Проектор'], 'Семинарская': ['Доска'],
    'Компьютерный класс': ['Компьютеры'], 'Лингафонная': ['Аудиосистема'],
    'Физическая лаборатория': ['Физические стенды'],
    'Электротехническая лаборатория': ['Электротехнические стенды'],
    'Измерительная лаборатория': ['Измерительные стенды'],
    'Радиотехническая лаборатория': ['Осциллографы'],
    'Сетевая лаборатория': ['Сетевые стенды', 'Компьютеры'],
    'Робототехническая лаборатория': ['Робототехнические стенды', 'Компьютеры'],
    'Лаборатория защиты информации': ['Стенды защиты информации', 'Компьютеры'],
    'Медиалаборатория': ['Медиастанции', 'Компьютеры'],
    'Учебная гостиничная лаборатория': ['Учебная стойка приёма'],
    'Зал учебных судебных заседаний': ['Учебный судебный зал'], 'Спортивный зал': ['Спортивное оборудование'],
}


def stable_number(text):
    return int(hashlib.sha256(text.encode()).hexdigest()[:12], 16)


def teaching_area(title, family, room):
    """A navigation/robotics department is not a license to teach all its foundations."""
    if title.startswith(('Дискретная математика', 'Вычислительная математика', 'Математические основы')):
        return 'math', 'Семинарская'
    if title.startswith(('Алгоритмы', 'Алгоритмизация', 'Объектно-ориентированное программирование', 'Основы программирования')):
        return 'programming', 'Компьютерный класс'
    if title.startswith(('Теоретическая механика', 'Прикладная механика', 'Механика')):
        return 'mechanics', 'Семинарская'
    if title.startswith(('Электротехника', 'Электроника', 'Электрический привод', 'Схемотехника', 'Промышленная электроника')):
        return 'electronics', 'Электротехническая лаборатория'
    if title.startswith('Инженерная графика'):
        return 'graphics', 'Компьютерный класс'
    if title.startswith(('Бухгалтерский учет', 'Корпоративные финансы', 'Денежно-кредитные')):
        return 'econ', 'Компьютерный класс'
    return family, room


def realistic_university(groups_per_faculty=60):
    """Keep all six units. Even values allow two profiles with equal cohort sizes."""
    if groups_per_faculty < 8 or groups_per_faculty > 100 or groups_per_faculty % 2:
        raise ValueError('Нужно чётное число от 8 до 100 групп на подразделение.')
    project = demo()
    for kind in ('groups', 'teachers', 'subjects', 'rooms', 'plans'):
        project[kind] = []
    project['faculties'] = [dict(id=fid, name=name, source_url=f'https://new.guap.ru/{slug}/edu')
                            for fid, name, _, slug in FACULTIES]
    project['buildings'] = [dict(id=bid, name=name, source_url='https://guap.ru/sveden/common') for bid, name in
                            [('bm', 'Большая Морская, 67'), ('gast', 'Гастелло, 15'), ('lens', 'Ленсовета, 14')]]
    project['departments'] = [dict(id='dept-' + family, name='Модельная кафедра: ' + title,
                                  faculty_id=next((p[1] for p in PROFILES if p[0] == family), 'f6' if family in ('language', 'history', 'sport') else 'i4'),
                                  synthetic=True) for family, title in FAMILIES.items()]
    project['programs'], project['curricula'] = [], []
    project['settings'].update(days=list(range(5)), period_start='2026-09-01', period_end='2026-12-31',
                               target_group_daily=3, transfer_minutes=45)
    project['settings']['weights']['balance'] = 10
    project['dataset'] = dict(
        name='ГУАП: шесть подразделений, реалистичная учебная модель', kind='modeled_with_public_sources',
        checked_at=CHECKED, sources=[f'https://new.guap.ru/{p[3]}/edu' for p in FACULTIES] +
        [ROOT_URL + str(p[5]) for p in PROFILES] + ['https://guap.ru/sveden/common'],
        verified=['Названия шести подразделений и двенадцати направлений/профилей.',
                  'Названия профильных дисциплин из карточек программ приёма 2026 года.', 'Названия трёх корпусов.'],
        modeled=['Все группы, преподаватели, кафедры, номера аудиторий, вместимость, оснащение и доступность.',
                 'Распределение дисциплин по осенним семестрам 1, 3, 5 и 7, виды занятий и недельные количества.',
                 'Применение перечней дисциплин 2026 года к модельным старшим курсам, без утверждения исторических планов.',
                 'Закрепление преподавателя за нагрузкой группы, не более 14 пар в неделю и трёх близких дисциплин.',
                 'Группы преимущественно в домашнем корпусе; 45 минут на переход между корпусами — модельное единое значение.'],
        limitations=['Повторяемая пятидневная неделя; совместные лекционные потоки, подгруппы и чередование недель не моделируются.',
                     'Практики, самостоятельная работа и ВКР не превращены в обычные аудиторные пары.',
                     'Это не официальное расписание и не утверждённые учебные планы ГУАП.'],
        scope='360 модельных групп при стандартном размере. Общие кафедры обслуживают разные подразделения; профильные занятия различаются.')
    subjects = {}
    source_by_subject = defaultdict(set)
    def subject(name, family, kind, room_type, source):
        key = (name, family, kind, room_type)
        if key not in subjects:
            sid = 'sub-' + hashlib.sha256('|'.join(key).encode()).hexdigest()[:14]
            subjects[key] = dict(id=sid, name=name, family=family, kind=kind, duration=90,
                                 weekly_count=1, teacher_ids=[], room_type=room_type,
                                 equipment=ROOMS[room_type], department_id='dept-' + family)
        row = subjects[key]
        source_by_subject[row['id']].add(source)
        return row['id']

    # Build curriculum templates before allocating teachers/rooms. Thus staffing cannot change the demand.
    for pid, fid, code, name, profile, source_id, _, lab, titles in PROFILES:
        source = ROOT_URL + str(source_id)
        program = dict(id=pid, name=code + ' — ' + name, code=code, profile=profile,
                       faculty_id=fid, department_id='dept-' + pid, source_url=source)
        project['programs'].append(program)
        home = next(f[2] for f in FACULTIES if f[0] == fid)
        for course in range(1, 5):
            items = []
            def add(title, family, kinds):
                for kind, count, room_type in kinds:
                    items.append(dict(subject_id=subject(title, family, kind, room_type, source), count=count))
            def lp(title, family, room='Семинарская', practical=1):
                family, room = teaching_area(title, family, room)
                practical_kind = ('Семинар' if family in ('history', 'law') else
                                  'Практика' if family in ('pr', 'hotel', 'econ') or room in ('Семинарская', 'Лингафонная')
                                  else 'Лабораторная')
                add(title, family, [('Лекция', 1, 'Лекционная'),
                                    (practical_kind, practical, room)])
            if course == 1:
                if fid in ('i1', 'i2', 'i3', 'i4'):
                    lp('Математика. Математический анализ', 'math', practical=2)
                    lp('Математика. Аналитическая геометрия и линейная алгебра', 'math')
                    lp('Физика', 'physics', 'Физическая лаборатория')
                    lp('Основы программирования' if pid in ('ivt', 'software', 'security') else 'Информатика', 'intro', 'Компьютерный класс')
                else:
                    lp('Математика' if fid == 'f6' else 'Математика. Аналитическая геометрия и линейная алгебра', 'math')
                    lp('Информатика', 'intro', 'Компьютерный класс')
                    lp(titles[0], pid, practical=2)
                    add('Основы российской государственности', 'history', [('Семинар', 2, 'Семинарская')])
                add('Иностранный язык', 'language', [('Практика', 2, 'Лингафонная')])
                lp('История России', 'history')
                add('Физическая культура', 'sport', [('Практика', 2, 'Спортивный зал')])
            else:
                # Four distinct professional courses per semester, not one generic subject list.
                for position, title in enumerate(titles[(course - 2) * 4:(course - 1) * 4]):
                    # In humanities/economics, seminars dominate and only selected workshops need a specialist room.
                    room = lab if fid not in ('f6', 'i8') or position == 3 else 'Семинарская'
                    # A first-year introduction may continue, but all other topics advance by course.
                    lp(title, 'math' if title == 'Дискретная математика' else pid, room,
                       practical=2 if course == 2 else 1)
                if course == 2:
                    add('Иностранный язык', 'language', [('Практика', 2, 'Лингафонная')])
                    add('Прикладная физическая культура (элективный модуль)', 'sport', [('Практика', 2, 'Спортивный зал')])
                elif course == 3:
                    lp('Философия', 'history')
                    add('Прикладная физическая культура (элективный модуль)', 'sport', [('Практика', 2, 'Спортивный зал')])
                    # More professional contact hours in the middle of training.
                    # Extra practical work for two professional disciplines.
                    items[3]['count'] = 2
                    items[7]['count'] = 2
                else:
                    lp('Безопасность жизнедеятельности', 'safety')
                    add('Проектная деятельность', pid, [('Практика', 3, lab)])
            semester = course * 2 - 1
            curriculum_id = f'{pid}-sem{semester}'
            project['curricula'].append(dict(id=curriculum_id, name=f'{code} · {course} курс · семестр {semester}',
                                             program_id=pid, semester=semester, items=items,
                                             source_url=source, allocation='modeled'))
            per_profile = groups_per_faculty // 2
            count = per_profile // 4 + (course <= per_profile % 4)
            for number in range(1, count + 1):
                gid = f'm-{pid}-{course}-{number:02}'
                project['groups'].append(dict(id=gid, name=f'М-{GROUP_LABELS[pid]}-{27-course}-{number:02}',
                                              size=20 + stable_number(gid) % 11, course=course,
                                              faculty_id=fid, department_id='dept-' + pid, program_id=pid,
                                              curriculum_id=curriculum_id, semester=semester, home_building_id=home,
                                              mode='Очная', synthetic=True))
                for position, item in enumerate(items):
                    project['plans'].append(dict(id=f'{gid}-p{position}', group_id=gid, **item,
                                                 curriculum_id=curriculum_id, allocation='modeled'))
    project['subjects'] = list(subjects.values())
    for row in project['subjects']:
        row['source_urls'] = sorted(source_by_subject[row['id']])
    subject_index = {s['id']: s for s in project['subjects']}
    groups = {g['id']: g for g in project['groups']}

    # Allocate plausible shared room pools by building/type; no room is dedicated to one group.
    room_demand = Counter()
    for plan in project['plans']:
        room_demand[groups[plan['group_id']]['home_building_id'], subject_index[plan['subject_id']]['room_type']] += plan['count']
    room_pools = {}
    for (building, room_type), demand in sorted(room_demand.items()):
        # About 65% theoretical use; enough reserve for availability and group sizes.
        number = max(3, math.ceil(demand / (30 * .65)))
        pool = []
        for n in range(number):
            rid = f'room-{building}-{stable_number(room_type) % 100000}-{n+1:02}'
            capacity = (60 + 20 * (n % 4)) if room_type == 'Лекционная' else 30 + 2 * (n % 3)
            row = dict(id=rid, name=f'М-{building.upper()}-{room_type}-{n+1:02}', capacity=capacity,
                       type=room_type, equipment=ROOMS[room_type], building_id=building, synthetic=True)
            # One early pair is unavailable in some rooms; this is independent of any generated solution.
            if n % 7 == 0:
                row['availability'] = {str(day): [s['id'] for s in project['slots'] if not (day == n % 5 and s['id'] == 's1')]
                                       for day in range(5)}
            project['rooms'].append(row)
            pool.append(rid)
        room_pools[building, room_type] = pool

    teams = defaultdict(list)
    teacher_load = Counter()
    teacher_topics = defaultdict(set)
    # Interleave faculties before allocating common teachers, producing real shared-resource contention.
    ordered_plans = sorted(project['plans'], key=lambda r: (subject_index[r['subject_id']]['family'],
                           groups[r['group_id']]['course'], r['id'].rsplit('-', 1)[-1],
                           int(groups[r['group_id']]['id'].rsplit('-', 1)[-1]), groups[r['group_id']]['faculty_id']))
    for plan in ordered_plans:
        group, sub = groups[plan['group_id']], subject_index[plan['subject_id']]
        building, family = group['home_building_id'], sub['family']
        key = building, family
        available = [t for t in teams[key] if teacher_load[t['id']] + plan['count'] <= t['planned_weekly_limit']
                     and (sub['name'] in teacher_topics[t['id']] or len(teacher_topics[t['id']]) < 3)]
        if not available:
            number = len(teams[key]) + 1
            tid = f'teacher-{building}-{family}-{number:03}'
            part_time = number % 6 == 0
            days = [0, 2, 4] if part_time else list(range(5))
            slots = project['slots'][1:5] if part_time else project['slots'][:5]
            teacher = dict(id=tid, name=f'{FAMILIES[family]} · {building.upper()}-{number:03} (модель)',
                           subject_ids=[], max_daily=4, department_id='dept-' + family,
                           specialization=family, synthetic=True, employment='Совместитель' if part_time else 'Основной',
                           planned_weekly_limit=6 if part_time else 14,
                           availability={str(d): [s['id'] for s in slots] for d in days},
                           preferred=[f'{d}:{s["id"]}' for d in days for s in slots[:3]], undesired=[])
            project['teachers'].append(teacher)
            teams[key].append(teacher)
        else:
            teacher = min(available, key=lambda t: (teacher_load[t['id']], t['id']))
        tid = teacher['id']
        teacher_load[tid] += plan['count']
        teacher_topics[tid].add(sub['name'])
        if sub['id'] not in teacher['subject_ids']:
            teacher['subject_ids'].append(sub['id'])
            sub['teacher_ids'].append(tid)
        plan['teacher_ids'] = [tid]
        pool = room_pools[building, sub['room_type']]
        offset = stable_number(group['id'] + sub['room_type']) % len(pool)
        # Neighboring overlapping pools avoid enumerating every room in a large building.
        plan['room_ids'] = [pool[(offset + n) % len(pool)] for n in range(min(6, len(pool)))]
    for teacher in project['teachers']:
        teacher['planned_weekly_pairs'] = teacher_load[teacher['id']]
    validate_project(project)
    return project


def audit(project):
    """Summarize the input, independent of solver success."""
    subjects = {s['id']: s for s in project['subjects']}
    teachers = {t['id']: t for t in project['teachers']}
    groups = {g['id']: g for g in project['groups']}
    loads, teacher_loads = Counter(), Counter()
    faculties_by_teacher = defaultdict(set)
    for plan in project['plans']:
        loads[plan['group_id']] += plan['count']
        for tid in plan['teacher_ids']:
            teacher = teachers[tid]
            assert teacher['specialization'] == subjects[plan['subject_id']]['family']
            teacher_loads[tid] += plan['count']
            faculties_by_teacher[tid].add(groups[plan['group_id']]['faculty_id'])
    assert all(teacher_loads[tid] <= t['planned_weekly_limit'] for tid, t in teachers.items())
    return dict(faculties=len(project['faculties']), programs=len(project['programs']),
                curricula=len(project['curricula']), groups=len(groups), teachers=len(teachers),
                subject_records=len(subjects), disciplines=len({s['name'] for s in subjects.values()}),
                rooms=len(project['rooms']), lessons=sum(loads.values()),
                weekly_group_loads=dict(sorted(Counter(loads.values()).items())),
                teachers_serving_multiple_faculties=sum(len(f) > 1 for f in faculties_by_teacher.values()),
                max_assigned_teacher_weekly_pairs=max(teacher_loads.values()),
                kinds=sorted({s['kind'] for s in subjects.values()}))


def main():
    parser = argparse.ArgumentParser(description='Подготовить реалистичную учебную модель шести подразделений ГУАП.')
    parser.add_argument('--output', default='examples/guap-six-faculties-realistic.json')
    parser.add_argument('--groups-per-faculty', type=int, default=60)
    args = parser.parse_args()
    project = realistic_university(args.groups_per_faculty)
    path = Path(args.output)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x', encoding='utf-8') as file:
        json.dump(project, file, ensure_ascii=False, indent=2)
        file.write('\n')
    print(json.dumps(audit(project), ensure_ascii=True))


if __name__ == '__main__':
    main()

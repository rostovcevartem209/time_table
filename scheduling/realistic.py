"""Reproducible GUAP-inspired fixture. Published names, explicitly modeled staffing/load."""
import argparse
import hashlib
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

from .demo import demo
from .model import validate_project, requirements, lesson_groups

CHECKED = '2026-11-30'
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

# Names/program affiliations are public; these additional professional semester examples are modeled.
PUBLISHED_PROFILE_IDS = {p[0] for p in PROFILES}
EXTRA_PROFILES = [
    ('aerocs', 'i1', '09.03.01', 'Информатика и вычислительная техника', 'Программирование, аналитика данных и цифровая трансформация систем', 'Компьютерный класс',
     ['Алгоритмы и структуры данных', 'Дискретная математика', 'Архитектура вычислительных систем', 'Объектно-ориентированное программирование', 'Базы данных', 'Операционные системы', 'Анализ данных', 'Компьютерное моделирование', 'Встроенные системы', 'Цифровые двойники', 'Проектирование программных систем', 'Защита информации']),
    ('transport', 'i1', '23.03.01', 'Технология транспортных процессов', 'Организация перевозок и управление в единой транспортной системе', 'Компьютерный класс',
     ['Транспортные системы', 'Теория транспортных процессов', 'Грузоведение', 'Транспортная логистика', 'Организация перевозок', 'Управление цепями поставок', 'Моделирование транспортных потоков', 'Экономика транспорта', 'Интеллектуальные транспортные системы', 'Планирование перевозок', 'Безопасность транспортных процессов', 'Управление транспортными предприятиями']),
    ('analysis', 'i1', '27.03.03', 'Системный анализ и управление', 'Теория и математические методы системного анализа и управления', 'Компьютерный класс',
     ['Системный анализ', 'Исследование операций', 'Теория принятия решений', 'Математическое моделирование', 'Теория управления', 'Оптимизация систем', 'Имитационное моделирование', 'Анализ сложных систем', 'Управление проектами', 'Системная инженерия', 'Интеллектуальные системы управления', 'Моделирование рисков']),
    ('electronic', 'i2', '11.03.04', 'Электроника и наноэлектроника', 'Промышленная электроника', 'Электротехническая лаборатория',
     ['Физические основы электроники', 'Электротехника', 'Схемотехника', 'Материаловедение', 'Полупроводниковые приборы', 'Аналоговая электроника', 'Цифровая электроника', 'Микропроцессорная техника', 'Силовая электроника', 'Промышленная электроника', 'Проектирование электронных устройств', 'Микроэлектроника']),
    ('opto', 'i2', '12.03.02', 'Оптотехника', 'Оптико-электронные приборы и комплексы', 'Оптическая лаборатория',
     ['Геометрическая оптика', 'Волновая оптика', 'Оптические материалы', 'Теория оптических систем', 'Оптоэлектроника', 'Оптические измерения', 'Лазерные источники', 'Приёмники оптического излучения', 'Оптико-электронные системы', 'Проектирование оптических приборов', 'Обработка оптических сигналов', 'Оптические технологии']),
    ('medical', 'i2', '12.03.04', 'Биотехнические системы и технологии', 'Биотехнические и медицинские аппараты и системы', 'Биотехническая лаборатория',
     ['Анатомия и физиология', 'Биофизика', 'Электротехника', 'Биомедицинские сигналы', 'Медицинские измерительные системы', 'Медицинская электроника', 'Обработка биомедицинских сигналов', 'Биотехнические системы', 'Диагностические системы', 'Медицинские аппараты', 'Проектирование медицинской техники', 'Безопасность медицинской техники']),
    ('energy', 'i3', '13.03.02', 'Электроэнергетика и электротехника', 'Цифровая энергетика', 'Электротехническая лаборатория',
     ['Электротехника', 'Электрические машины', 'Теоретические основы электротехники', 'Электрические измерения', 'Электрический привод', 'Электроснабжение', 'Силовая электроника', 'Электроэнергетические системы', 'Релейная защита', 'Цифровые подстанции', 'Автоматизация энергосистем', 'Возобновляемая энергетика']),
    ('automation', 'i3', '15.03.04', 'Автоматизация технологических процессов и производств', 'Автоматизация технологических процессов и производств', 'Робототехническая лаборатория',
     ['Теория автоматического управления', 'Технологические процессы', 'Датчики и измерительные системы', 'Электротехника', 'Промышленные контроллеры', 'Автоматизация производств', 'Промышленные сети', 'Моделирование технологических процессов', 'Проектирование систем автоматизации', 'SCADA-системы', 'Управление производственными системами', 'Промышленный интернет вещей']),
    ('control', 'i3', '27.03.04', 'Управление в технических системах', 'Управление и информатика в технических системах', 'Робототехническая лаборатория',
     ['Теория автоматического управления', 'Теория сигналов', 'Моделирование динамических систем', 'Электротехника', 'Цифровые системы управления', 'Идентификация систем', 'Оптимальное управление', 'Микроконтроллерные системы', 'Адаптивное управление', 'Интеллектуальные системы управления', 'Проектирование систем управления', 'Диагностика технических систем']),
    ('infosys', 'i4', '09.03.02', 'Информационные системы и технологии', 'Информационные системы и технологии в бизнесе', 'Компьютерный класс',
     ['Алгоритмы и структуры данных', 'Дискретная математика', 'Объектно-ориентированное программирование', 'Архитектура информационных систем', 'Базы данных', 'Моделирование информационных систем', 'Веб-технологии', 'Информационные сети', 'Проектирование информационных систем', 'Корпоративные информационные системы', 'Защита информации', 'Управление ИТ-проектами']),
    ('applied', 'i4', '09.03.03', 'Прикладная информатика', 'Прикладной искусственный интеллект и наука о данных', 'Компьютерный класс',
     ['Алгоритмы и структуры данных', 'Дискретная математика', 'Объектно-ориентированное программирование', 'Базы данных', 'Анализ данных', 'Машинное обучение', 'Информационные системы', 'Моделирование бизнес-процессов', 'Интеллектуальные информационные системы', 'Инженерия данных', 'Разработка прикладных систем', 'Управление ИТ-проектами']),
    ('culture', 'f6', '51.03.01', 'Культурология', 'Цифровые проекты в креативных индустриях', 'Медиалаборатория',
     ['Теория культуры', 'История мировой культуры', 'История искусств', 'Социология культуры', 'Культурная политика', 'Менеджмент культуры', 'Цифровая культура', 'Медиакультура', 'Проектирование культурных событий', 'Креативные индустрии', 'Культурное наследие', 'Межкультурные коммуникации']),
    ('tourism', 'f6', '43.03.02', 'Туризм', 'Технологии и организация туроператорских и турагентских услуг', 'Учебная гостиничная лаборатория',
     ['Туристские ресурсы', 'География туризма', 'Организация туристской деятельности', 'Менеджмент туризма', 'Туроператорская деятельность', 'Турагентская деятельность', 'Технологии формирования турпродукта', 'Маркетинг туризма', 'Управление туристскими проектами', 'Международный туризм', 'Безопасность туристских услуг', 'Цифровые технологии в туризме']),
    ('management', 'i8', '38.03.02', 'Менеджмент', 'Управление IT-проектами', 'Компьютерный класс',
     ['Теория менеджмента', 'Организационное поведение', 'Экономика организации', 'Маркетинг', 'Управление проектами', 'Управление персоналом', 'Управленческий учёт', 'Моделирование бизнес-процессов', 'Стратегический менеджмент', 'Управление ИТ-проектами', 'Управление рисками', 'Инновационный менеджмент']),
    ('business', 'i8', '38.03.05', 'Бизнес-информатика', 'Управление информационными ресурсами', 'Компьютерный класс',
     ['Теория систем', 'Дискретная математика', 'Экономика организации', 'Основы бизнес-информатики', 'Моделирование бизнес-процессов', 'Базы данных', 'Архитектура предприятия', 'Корпоративные информационные системы', 'Управление информационными ресурсами', 'Электронный бизнес', 'Управление ИТ-сервисами', 'Проектирование бизнес-систем']),
    ('businessit', 'i8', '09.03.03', 'Прикладная информатика', 'Интеллектуальные информационные системы и технологии', 'Компьютерный класс',
     ['Алгоритмы и структуры данных', 'Дискретная математика', 'Информационные технологии', 'Экономика организации', 'Базы данных', 'Разработка прикладных систем', 'Анализ бизнес-данных', 'Моделирование бизнес-процессов', 'Интеллектуальные информационные системы', 'Корпоративные приложения', 'Информационные системы управления', 'Управление ИТ-проектами']),
]
for pid, fid, code, name, profile, lab, titles in EXTRA_PROFILES:
    PROFILES.append((pid, fid, code, name, profile, None, name, lab, titles))
    GROUP_LABELS[pid] = {'aerocs':'АКС', 'transport':'ТП', 'analysis':'СА', 'electronic':'ЭН', 'opto':'ОПТ', 'medical':'БТС',
                         'energy':'ЭЭ', 'automation':'АТ', 'control':'УТС', 'infosys':'ИСТ', 'applied':'ПИН', 'culture':'КЛТ',
                         'tourism':'ТУР', 'management':'МЕН', 'business':'БИ', 'businessit':'ПИЭ'}[pid]


def profile_source(profile):
    return ROOT_URL + str(profile[5]) if profile[5] else next(f'https://new.guap.ru/{f[3]}/edu' for f in FACULTIES if f[0] == profile[1])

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
FAMILIES.update({p[0]: p[6] for p in PROFILES if p[0] not in FAMILIES})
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
ROOMS.update({'Оптическая лаборатория': ['Оптические стенды'], 'Биотехническая лаборатория': ['Биомедицинские стенды']})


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
    """4–5 programs per unit; every active cohort has at least two lecture groups."""
    if type(groups_per_faculty) is not int or not 40 <= groups_per_faculty <= 100:
        raise ValueError('Нужно от 40 до 100 групп на подразделение для потоков четырёх курсов.')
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
    project['programs'], project['curricula'], project['streams'] = [], [], []
    project['settings'].update(days=list(range(5)), period_start='2026-09-01', period_end='2026-12-31',
                               target_group_daily=3, transfer_minutes=60, require_stream_lectures=True,
                               max_group_daily_hours=8, guap_contact_rules=True,
                               require_all_days=True, min_group_daily=2, require_room_buildings=True,
                               meal_break_minutes=20, meal_window_start='12:00', meal_window_end='16:00',
                               max_group_weekly_hours=48, non_teaching_dates=[],
                               building_transfers=[dict(from_id='gast', to_id='lens', minutes=10),
                                                   dict(from_id='gast', to_id='bm', minutes=60),
                                                   dict(from_id='lens', to_id='bm', minutes=60)])
    project['settings']['weights']['balance'] = 10
    project['dataset'] = dict(
        name='ГУАП: шесть подразделений, реалистичная учебная модель', kind='modeled_with_public_sources',
        checked_at=CHECKED, sources=[f'https://new.guap.ru/{p[3]}/edu' for p in FACULTIES] +
        sorted({profile_source(p) for p in PROFILES}) + ['https://guap.ru/sveden/common'],
        verified=['Названия шести подразделений и направлений/профилей по 4–5 на подразделение.',
                  'Для исходных 12 программ названия профильных дисциплин из карточек приёма 2026 года.', 'Названия трёх корпусов.'],
        modeled=['Все группы, преподаватели, кафедры, номера аудиторий, вместимость, оснащение и доступность.',
                 'Распределение дисциплин по осенним семестрам 1, 3, 5 и 7, виды занятий и недельные количества.',
                 'Применение перечней дисциплин 2026 года к модельным старшим курсам, без утверждения исторических планов.',
                 'Закрепление преподавателя за нагрузкой группы, не более 14 пар в неделю и трёх близких дисциплин.',
                 'Группы преимущественно в домашнем корпусе; переходы по данным пользователя: Гастелло–Ленсовета 10 минут, до Большой Морской 60 минут.',
                 'Дневной предел 8 академических часов (4 пары), минимум 2 пары в каждый рабочий день, перерыв на питание 20 минут в интервале 12:00–16:00 — правила модели.',
                 'Самостоятельная работа: по одному академическому часу на каждую пару; полная недельная нагрузка 39–48 часов. Это модельные значения, не утверждённый учебный план.'],
        limitations=['Потоки объединяют группы одного направления и семестра; практики остаются групповыми. В этом наборе подгруппы не заданы; их можно настроить отдельно. Чередование недель не используется.',
                     'Практики, самостоятельная работа и ВКР не превращены в обычные аудиторные пары.',
                     'Это не официальное расписание и не утверждённые учебные планы ГУАП.'],
        scope='360 модельных групп при стандартном размере. Общие кафедры обслуживают разные подразделения; профильные занятия различаются.')
    project['dataset']['modeled'] += ['Дисциплины новых направлений — модельные профильные примеры, а не извлечение утверждённых планов.',
                                    'Для туризма официальный источник указывает очно-заочную форму; здесь моделируется учебная неделя, не календарь этой формы.',
                                    'Общие лекции потока назначаются единственным событием; пожелания преподавателей разнообразны и остаются мягкими.']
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
        source = profile_source(next(p for p in PROFILES if p[0] == pid))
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
            faculty_profiles = [p[0] for p in PROFILES if p[1] == fid]
            per_profile = groups_per_faculty // len(faculty_profiles) + (faculty_profiles.index(pid) < groups_per_faculty % len(faculty_profiles))
            count = per_profile // 4 + (course <= per_profile % 4)
            for number in range(1, count + 1):
                gid = f'm-{pid}-{course}-{number:02}'
                project['groups'].append(dict(id=gid, name=f'М-{GROUP_LABELS[pid]}-{27-course}-{number:02}',
                                              size=20 + stable_number(gid) % 11, course=course,
                                              faculty_id=fid, department_id='dept-' + pid, program_id=pid,
                                              curriculum_id=curriculum_id, semester=semester, home_building_id=home,
                                              mode='Очно-заочная (модель недели)' if pid == 'tourism' else 'Очная', synthetic=True))
                for position, item in enumerate(items):
                    project['plans'].append(dict(id=f'{gid}-p{position}', group_id=gid, **item,
                                                 curriculum_id=curriculum_id, allocation='modeled'))
    project['subjects'] = list(subjects.values())
    for row in project['subjects']:
        row['source_urls'] = sorted(source_by_subject[row['id']])
        row['discipline_origin'] = 'public_or_modeled_core' if row['family'] in PUBLISHED_PROFILE_IDS else 'modeled'
    subject_index = {s['id']: s for s in project['subjects']}
    groups = {g['id']: g for g in project['groups']}
    cohorts = defaultdict(list)
    for group in project['groups']:
        cohorts[group['program_id'], group['semester']].append(group['id'])
    for (pid, semester), gids in cohorts.items():
        stream_id = f'stream-{pid}-{semester}'
        project['streams'].append(dict(id=stream_id, name=f'Поток {GROUP_LABELS[pid]} · семестр {semester}',
                                       program_id=pid, semester=semester, group_ids=gids))
    for plan in project['plans']:
        if subject_index[plan['subject_id']]['kind'] == 'Лекция':
            group = groups[plan['group_id']]
            plan['stream_id'] = f'stream-{group["program_id"]}-{group["semester"]}'
    plan_index = {p['id']: p for p in project['plans']}
    units = {}
    for req in requirements(project):
        unit = units.setdefault(req['plan_id'], dict(req, count=0))
        unit['count'] += 1

    # Allocate plausible shared room pools by building/type; no room is dedicated to one group.
    room_demand = Counter()
    lecture_sizes = defaultdict(int)
    for plan in units.values():
        building = groups[plan['group_id']]['home_building_id']
        room_demand[building, subject_index[plan['subject_id']]['room_type']] += plan['count']
        if plan.get('stream_id'):
            lecture_sizes[building] = max(lecture_sizes[building], sum(groups[gid]['size'] for gid in lesson_groups(plan)))
    room_pools = {}
    for (building, room_type), demand in sorted(room_demand.items()):
        # About 65% theoretical use; enough reserve for availability and group sizes.
        number = max(3, math.ceil(demand / (30 * .65)))
        pool = []
        for n in range(number):
            rid = f'room-{building}-{stable_number(room_type) % 100000}-{n+1:02}'
            capacity = (math.ceil(lecture_sizes[building] / 20) * 20 + 20 * (n % 3)) if room_type == 'Лекционная' else 30 + 2 * (n % 3)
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
    ordered_plans = sorted(units.values(), key=lambda r: (subject_index[r['subject_id']]['family'],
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
            days = [0, 2, 4] if part_time else list(range(6))
            slots = project['slots'][1:5] if part_time else project['slots'][:5 + (number % 3 == 0)]
            pattern = number % 4
            preferred = ([f'{d}:{s["id"]}' for d in days for s in (slots[:3] if pattern == 0 else slots[-3:])]
                         if pattern in (0, 1) else [])
            undesired = [f'{d}:{s["id"]}' for d in days for s in slots
                         if (d == 4 if pattern == 2 else s['id'] == slots[-1]['id']) and f'{d}:{s["id"]}' not in preferred]
            teacher = dict(id=tid, name=f'{FAMILIES[family]} · {building.upper()}-{number:03} (модель)',
                           subject_ids=[], max_daily=4, department_id='dept-' + family,
                           specialization=family, synthetic=True, employment='Совместитель' if part_time else 'Основной',
                           planned_weekly_limit=6 if part_time else 14, max_weekly=6 if part_time else 14,
                           availability={str(d): [s['id'] for s in slots] for d in days},
                           preferred=preferred, undesired=undesired)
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
        members = [plan_index[pid] for pid in plan.get('plan_ids', [plan['plan_id']])]
        pool = room_pools[building, sub['room_type']]
        offset = stable_number(group['id'] + sub['room_type']) % len(pool)
        # Neighboring overlapping pools avoid enumerating every room in a large building.
        room_ids = [pool[(offset + n) % len(pool)] for n in range(min(6, len(pool)))]
        for member in members:
            member['teacher_ids'] = [tid]
            member['room_ids'] = room_ids
    for teacher in project['teachers']:
        teacher['planned_weekly_pairs'] = teacher_load[teacher['id']]
    for plan in project['plans']:
        plan['self_study_hours'] = plan['count']
        plan['practice_hours'] = 0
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
    for event in requirements(project):
        for tid in event['teacher_ids']:
            teacher = teachers[tid]
            assert teacher['specialization'] == subjects[event['subject_id']]['family']
            teacher_loads[tid] += 1
            faculties_by_teacher[tid].update(groups[gid]['faculty_id'] for gid in lesson_groups(event))
    assert all(teacher_loads[tid] <= t['planned_weekly_limit'] for tid, t in teachers.items())
    return dict(faculties=len(project['faculties']), programs=len(project['programs']),
                curricula=len(project['curricula']), groups=len(groups), teachers=len(teachers),
                subject_records=len(subjects), disciplines=len({s['name'] for s in subjects.values()}),
                rooms=len(project['rooms']), lessons=sum(loads.values()),
                scheduled_events=len(requirements(project)), streams=len(project.get('streams', [])),
                shared_lecture_events=sum(bool(r.get('stream_id')) for r in requirements(project)),
                programs_per_faculty=dict(Counter(p['faculty_id'] for p in project['programs'])),
                teachers_with_preferences=sum(bool(t.get('preferred') or t.get('undesired')) for t in teachers.values()),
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

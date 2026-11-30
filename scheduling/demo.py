def demo():
    slots = [{'id': f's{i+1}', 'name': f'{i+1} пара', 'start': start, 'end': end} for i, (start, end) in enumerate([
        ('09:30', '11:00'), ('11:10', '12:40'), ('13:00', '14:30'), ('15:10', '16:40'), ('17:00', '18:30'), ('18:40', '20:10'), ('20:20', '21:50')])]
    return {
        'groups': [dict(id='g1', name='ИВТ-21', size=25, course=2, faculty='Информатика', mode='Очная', availability=None),
                   dict(id='g2', name='ИВТ-22', size=28, course=2, faculty='Информатика', mode='Очная', availability=None),
                   dict(id='g3', name='ПИ-11', size=20, course=1, faculty='Программная инженерия', mode='Очная', availability=None)],
        'teachers': [dict(id='t1', name='Иванов Иван Иванович', subject_ids=['sub2', 'sub4'], max_daily=4,
                          availability={str(d): [s['id'] for s in slots[:4 if d == 0 else 6]] for d in range(5)},
                          preferred=[f'{d}:s{i}' for d in range(5) for i in range(1,4)], undesired=[]),
                     dict(id='t2', name='Петрова Анна Сергеевна', subject_ids=['sub1'], max_daily=4, availability=None, preferred=[], undesired=['4:s6']),
                     dict(id='t3', name='Сидоров Павел Олегович', subject_ids=['sub3', 'sub4'], max_daily=4, availability=None, preferred=[], undesired=[])],
        'subjects': [dict(id='sub1', name='Математика', weekly_count=2, kind='Лекция', duration=90, teacher_ids=['t2'], room_type='', equipment=['Проектор']),
                     dict(id='sub2', name='Программирование', weekly_count=2, kind='Практика', duration=90, teacher_ids=['t1'], room_type='Компьютерный класс', equipment=['Компьютеры']),
                     dict(id='sub3', name='Физика', weekly_count=1, kind='Лабораторная', duration=90, teacher_ids=['t3'], room_type='Лаборатория', equipment=['Лабораторное оборудование']),
                     dict(id='sub4', name='Алгоритмы', weekly_count=2, kind='Семинар', duration=90, teacher_ids=['t1', 't3'], room_type='', equipment=[])],
        'rooms': [dict(id='r1', name='305', capacity=30, type='Компьютерный класс', equipment=['Компьютеры', 'Проектор'], availability=None),
                  dict(id='r2', name='401', capacity=60, type='Обычная', equipment=['Проектор'], availability=None),
                  dict(id='r3', name='210', capacity=30, type='Лаборатория', equipment=['Лабораторное оборудование', 'Проектор'], availability=None)],
        'slots': slots,
        'plans': [dict(id=f'p{g}{s}', group_id=f'g{g}', subject_id=f'sub{s}', count=count) for g in range(1,4) for s, count in [(1,2),(2,2),(3,1),(4,2)]],
        'settings': {'days': [0,1,2,3,4], 'period_start': '2026-10-05', 'period_end': '2026-12-31', 'max_consecutive': 3,
                     'weights': {'windows': 8, 'balance': 6, 'preferences': 8, 'late': 4, 'consecutive': 6}}
    }

import csv
import io
import json
import hashlib
from datetime import datetime, timezone
from .student_rules import schedule_occurrences
from zipfile import ZipFile, ZIP_DEFLATED
from xml.sax.saxutils import escape
from .model import DAYS, index, minutes, lesson_groups

HEADERS = ['День', 'Начало', 'Окончание', 'Группа', 'Дисциплина', 'Тип', 'Преподаватель', 'Аудитория', 'Закреплено', 'Период с', 'Период по']

def rows(version, mode=None, entity=None):
    p = version['project']
    groups, subjects, teachers, rooms, slots = (index(p,k) for k in ('groups','subjects','teachers','rooms','slots'))
    lessons = version['lessons']
    if mode in ('group','teacher','room') and entity:
        lessons = [l for l in lessons if entity in lesson_groups(l)] if mode == 'group' else [l for l in lessons if l[f'{mode}_id'] == entity]
    result = [HEADERS]
    for l in sorted(lessons, key=lambda l: (l['day'], minutes(slots[l['slot_id']]['start']), groups[l['group_id']]['name'])):
        s = slots[l['slot_id']]
        group_names = ', '.join(groups[gid]['name'] for gid in lesson_groups(l))
        if l.get('subgroup_id'):
            subgroup = next(s for s in groups[l['group_id']]['subgroups'] if s['id'] == l['subgroup_id'])
            group_names += ' / ' + subgroup['name']
        result.append([DAYS[l['day']], s['start'], s['end'], group_names, subjects[l['subject_id']]['name'], subjects[l['subject_id']]['kind'], teachers[l['teacher_id']]['name'], rooms[l['room_id']]['name'], 'Да' if l.get('locked') else 'Нет', p['settings']['period_start'], p['settings']['period_end']])
    return result


def ical_bytes(version, mode=None, entity=None):
    """Actual dates, with explicit local timezone and exclusions; no week parity."""
    p = version['project']
    groups, subjects, teachers, rooms, slots = (index(p, k) for k in ('groups', 'subjects', 'teachers', 'rooms', 'slots'))
    lessons = version['lessons']
    if mode in ('group', 'teacher', 'room') and entity:
        lessons = [l for l in lessons if entity in lesson_groups(l)] if mode == 'group' else [l for l in lessons if l[f'{mode}_id'] == entity]
    def text(value):
        return str(value).replace('\\', '\\\\').replace('\n', '\\n').replace(';', '\\;').replace(',', '\\,').replace('\r', '')
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Kontur//Timetable//RU', 'CALSCALE:GREGORIAN',
             'BEGIN:VTIMEZONE', 'TZID:Europe/Moscow', 'BEGIN:STANDARD', 'DTSTART:20141026T020000',
             'TZOFFSETFROM:+0400', 'TZOFFSETTO:+0300', 'TZNAME:MSK', 'END:STANDARD', 'END:VTIMEZONE']
    for actual, lesson in schedule_occurrences(p, lessons):
        slot = slots[lesson['slot_id']]
        uid = hashlib.sha256((str(version.get('id', '')) + ':' + lesson['id'] + ':' + actual.isoformat()).encode()).hexdigest()
        names = ', '.join(groups[gid]['name'] for gid in lesson_groups(lesson))
        if lesson.get('subgroup_id'):
            names += ' / ' + next(s['name'] for s in groups[lesson['group_id']]['subgroups'] if s['id'] == lesson['subgroup_id'])
        lines.extend(['BEGIN:VEVENT', f'UID:{uid}@kontur.local', 'DTSTAMP:' + stamp,
                      'DTSTART;TZID=Europe/Moscow:' + actual.strftime('%Y%m%d') + 'T' + slot['start'].replace(':', '') + '00',
                      'DTEND;TZID=Europe/Moscow:' + actual.strftime('%Y%m%d') + 'T' + slot['end'].replace(':', '') + '00',
                      'SUMMARY:' + text(subjects[lesson['subject_id']]['name'] + ' · ' + names),
                      'DESCRIPTION:' + text(teachers[lesson['teacher_id']]['name']),
                      'LOCATION:' + text(rooms[lesson['room_id']]['name']), 'END:VEVENT'])
    lines.append('END:VCALENDAR')
    folded = []
    for line in lines:
        current = ''
        for char in line:
            if len((current + char).encode('utf-8')) > 75:
                folded.append(current)
                current = ' '
            current += char
        folded.append(current)
    return ('\r\n'.join(folded) + '\r\n').encode('utf-8')

def csv_bytes(version, mode=None, entity=None):
    output = io.StringIO()
    writer = csv.writer(output, delimiter=';')
    # Prevent spreadsheet formula injection when names come from imported data.
    writer.writerows([["'" + str(v) if str(v).startswith(('=', '+', '-', '@')) else v for v in row] for row in rows(version, mode, entity)])
    return output.getvalue().encode('utf-8-sig')

def xlsx_bytes(version, mode=None, entity=None):
    data = rows(version, mode, entity)
    xmlrows = []
    for n, row in enumerate(data, 1):
        cells = ''.join(f'<c r="{chr(65+i)}{n}" t="inlineStr"><is><t xml:space="preserve">{escape(str(v))}</t></is></c>' for i,v in enumerate(row))
        xmlrows.append(f'<row r="{n}">{cells}</row>')
    sheet = '<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" state="frozen"/></sheetView></sheetViews><cols><col min="1" max="11" width="24" customWidth="1"/></cols><sheetData>' + ''.join(xmlrows) + f'</sheetData><autoFilter ref="A1:K{len(data)}"/></worksheet>'
    output = io.BytesIO()
    with ZipFile(output, 'w', ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', '''<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>''')
        z.writestr('_rels/.rels', '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr('xl/workbook.xml', '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Расписание" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels', '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr('xl/worksheets/sheet1.xml', sheet)
    return output.getvalue()

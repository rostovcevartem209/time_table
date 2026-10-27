import csv
import io
import json
from zipfile import ZipFile, ZIP_DEFLATED
from xml.sax.saxutils import escape
from .model import DAYS, index, minutes

HEADERS = ['День', 'Начало', 'Окончание', 'Группа', 'Дисциплина', 'Тип', 'Преподаватель', 'Аудитория', 'Закреплено', 'Период с', 'Период по']

def rows(version, mode=None, entity=None):
    p = version['project']
    groups, subjects, teachers, rooms, slots = (index(p,k) for k in ('groups','subjects','teachers','rooms','slots'))
    lessons = version['lessons']
    if mode in ('group','teacher','room') and entity:
        lessons = [l for l in lessons if l[f'{mode}_id'] == entity]
    result = [HEADERS]
    for l in sorted(lessons, key=lambda l: (l['day'], minutes(slots[l['slot_id']]['start']), groups[l['group_id']]['name'])):
        s = slots[l['slot_id']]
        result.append([DAYS[l['day']], s['start'], s['end'], groups[l['group_id']]['name'], subjects[l['subject_id']]['name'], subjects[l['subject_id']]['kind'], teachers[l['teacher_id']]['name'], rooms[l['room_id']]['name'], 'Да' if l.get('locked') else 'Нет', p['settings']['period_start'], p['settings']['period_end']])
    return result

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

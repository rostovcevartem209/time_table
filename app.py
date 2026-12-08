#!/usr/bin/env python3
"""Локальное приложение. Запуск: python3 app.py"""
import argparse
import copy
import json
import mimetypes
import threading
import math
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
from scheduling.model import Invalid, conflicts, metrics
from scheduling.engine import generate
from scheduling.storage import Store
from scheduling.exports import csv_bytes, xlsx_bytes, ical_bytes
from scheduling.jobs import GenerationJobs
from scheduling.moves import suggest_moves

ROOT = Path(__file__).resolve().parent

def make_handler(store):
    mutex = threading.RLock()
    jobs = GenerationJobs(store, mutex)
    class Handler(BaseHTTPRequestHandler):
        def reply(self, data, status=200, content_type='application/json; charset=utf-8', filename=None):
            payload = json.dumps(data, ensure_ascii=False).encode() if content_type.startswith('application/json') else data
            self.send_response(status)
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(payload)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            if filename: self.send_header('Content-Disposition', f'attachment; filename="{filename}"')
            self.end_headers(); self.wfile.write(payload)
        def do_GET(self):
            try:
                u = urlparse(self.path)
                if u.path == '/api/jobs':
                    return self.reply({'job': jobs.status(jobs.active) if jobs.active else None})
                if u.path.startswith('/api/jobs/'):
                    return self.reply({'job': jobs.status(u.path.rsplit('/', 1)[1])})
                with mutex:
                    if u.path == '/api/state': return self.reply(store.state())
                    if u.path.startswith('/api/export/'):
                        version = store.version()
                        if not version: raise Invalid('Сначала сформируйте расписание.')
                        q = parse_qs(u.query); mode = q.get('mode', [None])[0]; entity = q.get('entity', [None])[0]
                        ext = u.path.rsplit('/',1)[1]
                        if ext == 'csv': return self.reply(csv_bytes(version,mode,entity), content_type='text/csv; charset=utf-8', filename='schedule.csv')
                        if ext == 'ics': return self.reply(ical_bytes(version,mode,entity), content_type='text/calendar; charset=utf-8', filename='schedule.ics')
                        if ext == 'xlsx': return self.reply(xlsx_bytes(version,mode,entity), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', filename='schedule.xlsx')
                        raise Invalid('Неизвестный формат экспорта.')
                    if u.path == '/api/project/export':
                        data = json.dumps(store.project(), ensure_ascii=False, indent=2).encode()
                        return self.reply(data, content_type='application/octet-stream', filename='project.json')
                target = ROOT / 'static' / ('index.html' if u.path == '/' else u.path.lstrip('/'))
                if not target.resolve().is_relative_to((ROOT / 'static').resolve()) or not target.is_file():
                    return self.reply({'error':'Не найдено'},404)
                return self.reply(target.read_bytes(), content_type=mimetypes.guess_type(target)[0] or 'application/octet-stream')
            except (Invalid, ValueError) as e: self.reply({'error':str(e)},400)
        def do_POST(self):
            try:
                # Browser writes must originate from this same local server.
                origin = self.headers.get('Origin')
                if origin and origin != f'http://{self.headers.get("Host")}':
                    return self.reply({'error':'Запрос с другого сайта запрещён.'},403)
                if not self.headers.get('Content-Type','').startswith('application/json'):
                    return self.reply({'error':'Требуется application/json.'},415)
                size = int(self.headers.get('Content-Length', 0))
                if not 0 < size <= 20_000_000: raise Invalid('Недопустимый размер запроса. Максимум 20 МБ.')
                body = json.loads(self.rfile.read(size))
                if not isinstance(body, dict): raise Invalid('Ожидается JSON-объект.')
                if urlparse(self.path).path == '/api/move-options':
                    with mutex:
                        version = store.version()
                        if not version: raise Invalid('Нет активного расписания.')
                        if version['project'] != store.project():
                            raise Invalid('Данные или правила изменились. Сначала сформируйте расписание по новым правилам.')
                    # Search a snapshot without blocking saves or job polling.
                    # Applying an option still goes through /api/preview and /api/move.
                    return self.reply(suggest_moves(version, body.get('id'), body.get('teacher_id')))
                with mutex:
                    path = urlparse(self.path).path
                    if path == '/api/jobs':
                        return self.reply({'job': jobs.start(body)}, 202)
                    elif path.startswith('/api/jobs/') and path.endswith('/cancel'):
                        return self.reply({'job': jobs.cancel(path.split('/')[-2])})
                    elif path == '/api/project': store.save_project(body['project'])
                    elif path in ('/api/generate', '/api/compare'):
                        if jobs.active and jobs.status(jobs.active)['status'] in ('running', 'cancelling'):
                            raise Invalid('Построение уже выполняется. Дождитесь результата или отмените его.')
                        if not math.isfinite(float(body.get('time_limit', 10))):
                            raise Invalid('Укажите конечное время поиска.')
                        p = store.project()
                        current = store.version()
                        options = dict(existing=current['lessons'] if current else [], preserve_groups=body.get('preserve_groups',[]), preserve_teachers=body.get('preserve_teachers',[]), attempts=int(body.get('attempts',10)), generations=int(body.get('generations',10)), seed=int(body.get('seed',42)), time_limit=max(1,min(600,float(body.get('time_limit',10)))))
                        algorithms = ['genetic','multiagent'] if path.endswith('compare') else [body.get('algorithm','genetic')]
                        results = []
                        for algo in algorithms:
                            try:
                                result = generate(p, algo, **options)
                                result['project'] = copy.deepcopy(p)
                                reused = result['reused_existing']
                                version = current if reused and current['project'] == p else store.save_version(result)
                                results.append({'ok':True, 'algorithm':algo, 'version':version,
                                                'reused_existing':reused})
                            except Invalid as e:
                                if len(algorithms) == 1: raise
                                results.append({'ok':False,'algorithm':algo,'error':str(e)})
                        successful = [r for r in results if r['ok']]
                        if successful:
                            best = max(successful, key=lambda r: (r['version']['metrics']['score'],
                                                                  not r['reused_existing']))
                            store.select(best['version']['id'])
                        return self.reply({'state':store.state(),'results':results})
                    elif path in ('/api/move', '/api/preview'):
                        v = store.version()
                        if not v: raise Invalid('Нет активного расписания.')
                        if v['project'] != store.project():
                            raise Invalid('Данные или правила изменились после построения этой версии. Сформируйте расписание по новым правилам перед ручной правкой.')
                        candidate = copy.deepcopy(v['lessons'])
                        lesson = next((l for l in candidate if l['id'] == body.get('id')), None)
                        if lesson is None: raise Invalid('Занятие не найдено.')
                        if lesson.get('locked'): raise Invalid('Сначала снимите закрепление занятия.')
                        for k in ('day','slot_id','teacher_id','room_id'):
                            if k in body: lesson[k] = body[k]
                        errors = conflicts(v['project'], candidate)
                        new = metrics(v['project'],candidate)
                        warning = new['penalty'] > v['metrics']['penalty']
                        if path.endswith('preview'): return self.reply({'errors':errors,'metrics':new,'warning':warning})
                        if errors: raise Invalid(' '.join(errors))
                        if warning and not body.get('allow_soft'): raise Invalid('Качество ухудшается. Разрешите нарушение мягких ограничений или выберите другое время.')
                        v['lessons'] = candidate; v['metrics'] = new
                        v['modified'] = True
                        store.update_version(v)
                    elif path == '/api/lock':
                        v = store.version()
                        if not v: raise Invalid('Нет активного расписания.')
                        l = next((l for l in v['lessons'] if l['id'] == body.get('id')),None)
                        if not l: raise Invalid('Занятие не найдено.')
                        l['locked'] = bool(body.get('locked'))
                        store.update_version(v)
                    elif path == '/api/version/select': store.select(int(body['id']))
                    elif path == '/api/version/delete': store.delete(int(body['id']))
                    elif path == '/api/version/copy':
                        v = store.version(int(body['id']))
                        store.save_version(v, str(body.get('name') or v['name'] + ' — копия')[:200])
                    elif path == '/api/version/rename':
                        v = store.version(int(body['id']))
                        name = str(body.get('name','')).strip()
                        if not name: raise Invalid('Название не может быть пустым.')
                        v['name'] = name[:200]; store.update_version(v)
                    else: return self.reply({'error':'Не найдено'},404)
                    self.reply({'state':store.state()})
            except (Invalid, ValueError, KeyError, TypeError) as e:
                self.reply({'error':str(e)},400)
            except Exception:
                import traceback
                traceback.print_exc()
                self.reply({'error':'Внутренняя ошибка сервера. Подробности в терминале.'},500)
    return Handler

def main():
    parser = argparse.ArgumentParser(description='Учебный планировщик расписания')
    parser.add_argument('--port',type=int,default=8000)
    parser.add_argument('--db',default=str(ROOT/'data'/'scheduling.sqlite3'))
    args = parser.parse_args()
    Path(args.db).parent.mkdir(parents=True,exist_ok=True)
    server = ThreadingHTTPServer(('127.0.0.1',args.port), make_handler(Store(args.db)))
    print(f'Планировщик запущен: http://127.0.0.1:{args.port}', flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: print('\nСервер остановлен.')
    finally: server.server_close()

if __name__ == '__main__': main()

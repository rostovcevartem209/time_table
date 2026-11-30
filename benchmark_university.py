"""Explicit end-to-end benchmark; never runs as part of unit tests."""
import argparse
import json
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.request import Request, urlopen

from app import make_handler
from scheduling.model import conflicts, requirements, lesson_groups
from scheduling.storage import Store
from scheduling.university import university_demo


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--db', default='data/university-six-faculties.sqlite3')
    parser.add_argument('--seconds', type=int, default=120)
    parser.add_argument('--algorithm', choices=['genetic', 'multiagent'], default='genetic')
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--project', help='JSON-проект; по умолчанию используется простой нагрузочный набор.')
    args = parser.parse_args()
    path = Path(args.db)
    if path.exists():
        parser.error('Для проверки с нуля укажите новый путь --db. Существующая база сохраняется.')
    path.parent.mkdir(parents=True, exist_ok=True)
    store = Store(path)
    project = json.loads(Path(args.project).read_text(encoding='utf-8')) if args.project else university_demo()
    store.save_project(project)
    server = ThreadingHTTPServer(('127.0.0.1', 0), make_handler(store))
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    base = f'http://127.0.0.1:{server.server_port}/api/'
    def request(route, body=None):
        req = Request(base + route, data=json.dumps(body).encode() if body is not None else None,
                      headers={'Content-Type': 'application/json'})
        with urlopen(req, timeout=15) as response:
            return json.load(response)
    try:
        job = request('jobs', dict(algorithm=args.algorithm, seed=args.seed, time_limit=args.seconds,
                                   attempts=4, generations=1))['job']
        responsive = request('state')['project']['faculties']
        assert len(responsive) == 6
        while job['status'] in ('running', 'cancelling'):
            time.sleep(1)
            job = request('jobs/' + job['id'])['job']
        if job['status'] != 'complete':
            raise RuntimeError(job)
        version = request('state')['current']
        assert not conflicts(version['project'], version['lessons'])
        assert len(version['lessons']) == len(requirements(project))
        assert sum(len(lesson_groups(l)) for l in version['lessons']) == sum(p['count'] for p in project['plans'])
        report = dict(algorithm=version['algorithm'], seed=args.seed, faculties=len(project.get('faculties', [])), groups=len(project['groups']),
                      lessons=len(version['lessons']), elapsed=version['elapsed'], metrics=version['metrics'],
                      group_lessons=sum(len(lesson_groups(l)) for l in version['lessons']),
                      evaluations=version['evaluations'], checked=version['checked'],
                      restarts=version.get('restarts', 0), repairs=version.get('repairs', 0), dead_ends=version.get('dead_ends', 0),
                      reused_existing=version['reused_existing'], database=str(path),
                      dataset=project.get('dataset', {}).get('name'),
                      note='Modeled fixture; not an official timetable or a runtime guarantee.')
        target = path.with_suffix('.benchmark.json')
        target.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print(json.dumps(report, ensure_ascii=True), flush=True)
    finally:
        server.shutdown()
        server.server_close()
        worker.join()


if __name__ == '__main__':
    main()

"""Background generation with observable progress and cancellation."""
import copy
import math
import threading
import time
import uuid

from .engine import Cancelled, generate
from .model import Invalid


class GenerationJobs:
    def __init__(self, store, project_lock):
        self.store = store
        self.project_lock = project_lock
        self.lock = threading.RLock()
        self.jobs = {}
        self.active = None

    def status(self, job_id):
        with self.lock:
            if job_id not in self.jobs:
                raise Invalid('Задача построения не найдена. Возможно, сервер перезапущен.')
            job = self.jobs[job_id]
            return {k: copy.deepcopy(v) for k, v in job.items() if k not in ('cancel', 'snapshot', 'current')}

    def start(self, body):
        with self.lock:
            if self.active and self.jobs[self.active]['status'] in ('running', 'cancelling'):
                raise Invalid('Построение уже выполняется. Дождитесь результата или отмените его.')
            algorithms = ['genetic', 'multiagent'] if body.get('compare') else [body.get('algorithm', 'genetic')]
            if any(algorithm not in ('genetic', 'multiagent') for algorithm in algorithms):
                raise Invalid('Неизвестный алгоритм.')
            budget = float(body.get('time_limit', 120))
            if not math.isfinite(budget):
                raise Invalid('Укажите конечное время поиска.')
            options = dict(
                attempts=int(body.get('attempts', 4)), generations=int(body.get('generations', 1)),
                seed=int(body.get('seed', 42)), time_limit=max(1, min(600, budget)),
                preserve_groups=body.get('preserve_groups', []),
                preserve_teachers=body.get('preserve_teachers', []))
            if options['time_limit'] != options['time_limit']:
                raise Invalid('Укажите конечное время поиска.')
            job_id = uuid.uuid4().hex
            self.jobs[job_id] = dict(
                id=job_id, status='running', stage='Подготовка', placed=0, total=0,
                evaluations=0, algorithm=algorithms[0], algorithm_index=1,
                algorithm_count=len(algorithms), started=time.time(), results=[],
                cancel=threading.Event(), snapshot=self.store.project(), current=self.store.version())
            self.active = job_id
            for old_id in list(self.jobs)[:-20]:
                del self.jobs[old_id]
        threading.Thread(target=self._run, args=(job_id, algorithms, options), daemon=True).start()
        return self.status(job_id)

    def cancel(self, job_id):
        with self.lock:
            if job_id not in self.jobs:
                raise Invalid('Задача построения не найдена.')
            job = self.jobs[job_id]
            if job['status'] == 'running':
                job['cancel'].set()
                job['status'] = 'cancelling'
                job['stage'] = 'Отмена построения'
        return self.status(job_id)

    def _run(self, job_id, algorithms, options):
        job = self.jobs[job_id]
        project, current = job['snapshot'], job['current']
        results = []

        def progress(**values):
            with self.lock:
                job.update(values)

        try:
            for number, algorithm in enumerate(algorithms, 1):
                progress(algorithm=algorithm, algorithm_index=number)
                try:
                    result = generate(
                        project, algorithm, existing=current['lessons'] if current else [],
                        progress=progress, cancelled=job['cancel'].is_set, **options)
                    result['project'] = project
                    results.append(dict(ok=True, algorithm=algorithm, data=result))
                except Cancelled:
                    raise
                except Invalid as error:
                    results.append(dict(ok=False, algorithm=algorithm, error=str(error)))
            with self.project_lock, self.lock:
                if job['cancel'].is_set():
                    raise Cancelled('Построение отменено.')
                if self.store.project() != project or self.store.version() != current:
                    raise Invalid('Данные или активное расписание изменились во время поиска. Запустите построение ещё раз.')
                published = []
                # Keep the database consistent if saving either algorithm fails.
                with self.store.connect() as db:
                    for entry in results:
                        if not entry['ok']:
                            published.append(entry)
                            continue
                        data = entry['data']
                        reused = data['reused_existing']
                        version = (current if reused and current['project'] == project
                                   else self.store.save_version(data, db=db))
                        published.append(dict(ok=True, algorithm=entry['algorithm'],
                                              version=version, reused_existing=reused))
                    successful = [r for r in published if r['ok']]
                    if successful:
                        best = max(successful, key=lambda r: (r['version']['metrics']['score'], not r['reused_existing']))
                        self.store.set_meta(db, 'current', best['version']['id'])
                compact = [{k: v for k, v in result.items() if k != 'version'} |
                           ({'version': {k: v for k, v in result['version'].items()
                                         if k not in ('project', 'lessons')}} if result['ok'] else {})
                           for result in published]
                progress(status='complete' if successful else 'failed', stage='Поиск завершён',
                         results=compact, error='' if successful else ' '.join(r['error'] for r in published),
                         **({'placed': len(best['version']['lessons']), 'total': len(best['version']['lessons'])}
                            if successful else {}))
        except Cancelled:
            progress(status='cancelled', stage='Построение отменено')
        except Exception as error:
            if not isinstance(error, Invalid):
                import traceback
                traceback.print_exc()
            progress(status='failed', stage='Ошибка построения',
                     error=str(error) if isinstance(error, Invalid) else 'Ошибка сервера при построении.')
        finally:
            progress(finished=time.time())

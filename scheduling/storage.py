import json
from .student_rules import weekly_workload
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from .demo import demo
from .model import Invalid, validate_project, conflicts, requirements

class Store:
    def __init__(self, path):
        self.path = str(path)
        with self.connect() as db:
            db.executescript('''CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS versions (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, created TEXT NOT NULL, data TEXT NOT NULL);''')
            if not db.execute("SELECT 1 FROM metadata WHERE key='project'").fetchone():
                self.set_meta(db, 'project', demo())
                self.set_meta(db, 'current', None)
    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path)
        try:
            with db:
                yield db
        finally:
            db.close()
    def set_meta(self, db, key, value):
        db.execute('INSERT INTO metadata VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', (key, json.dumps(value, ensure_ascii=False)))
    def meta(self, key):
        with self.connect() as db:
            row = db.execute('SELECT value FROM metadata WHERE key=?', (key,)).fetchone()
            return json.loads(row[0]) if row else None
    def project(self):
        return self.meta('project')
    def save_project(self, project):
        validate_project(project)
        with self.connect() as db: self.set_meta(db, 'project', project)
    def version(self, vid=None):
        vid = vid if vid is not None else self.meta('current')
        if vid is None: return None
        with self.connect() as db:
            row = db.execute('SELECT id,name,created,data FROM versions WHERE id=?', (vid,)).fetchone()
        if not row: raise Invalid('Версия расписания не найдена.')
        return {'id': row[0], 'name': row[1], 'created': row[2], **json.loads(row[3])}
    def versions(self):
        with self.connect() as db:
            rows = db.execute("SELECT id,name,created,json_extract(data,'$.algorithm'),json_extract(data,'$.metrics.score') FROM versions ORDER BY id DESC").fetchall()
        return [{'id': r[0], 'name': r[1], 'created': r[2], 'algorithm': r[3], 'score': r[4]} for r in rows]
    def save_version(self, data, name=None, db=None):
        if db is None:
            with self.connect() as connection:
                return self.save_version(data, name, db=connection)
        payload = {k: v for k,v in data.items() if k not in ('id','name','created')}
        stamp = datetime.now(timezone.utc).isoformat()
        cur = db.execute('INSERT INTO versions(name,created,data) VALUES (?,?,?)', (name or 'Новая версия', stamp, json.dumps(payload, ensure_ascii=False)))
        vid = cur.lastrowid
        label = name or f'Расписание №{vid}'
        if not name: db.execute('UPDATE versions SET name=? WHERE id=?', (label, vid))
        self.set_meta(db, 'current', vid)
        return {'id': vid, 'name': label, 'created': stamp, **payload}
    def update_version(self, version):
        payload = {k: v for k,v in version.items() if k not in ('id','name','created')}
        with self.connect() as db:
            db.execute('UPDATE versions SET data=?,name=? WHERE id=?', (json.dumps(payload, ensure_ascii=False), version['name'], version['id']))
    def select(self, vid):
        self.version(vid)
        with self.connect() as db: self.set_meta(db, 'current', vid)
    def delete(self, vid):
        self.version(vid)
        with self.connect() as db:
            db.execute('DELETE FROM versions WHERE id=?', (vid,))
            row = db.execute('SELECT id FROM versions ORDER BY id DESC LIMIT 1').fetchone()
            if self.meta('current') == vid: self.set_meta(db, 'current', row[0] if row else None)
    def state(self):
        project, current = self.project(), self.version()
        outdated = bool(current and current['project'] != project)
        errors = conflicts(project, current['lessons']) if outdated else []
        return {'project': project, 'versions': self.versions(), 'current': current,
                'project_workload': weekly_workload(project),
                'current_outdated': outdated, 'current_rule_errors': errors,
                'project_counts': {'events': len(requirements(project)), 'group_lessons': sum(r['count'] for r in project['plans'])}}

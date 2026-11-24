import copy
import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from zipfile import ZipFile
from io import BytesIO
from xml.etree import ElementTree

from app import make_handler
from scheduling.demo import demo
from scheduling.model import MAX_WEEKLY_LESSONS, Invalid, validate_project, conflicts, metrics, requirements
from scheduling.engine import generate, CannotSchedule
from scheduling.storage import Store
from scheduling.exports import csv_bytes, xlsx_bytes

class ModelTests(unittest.TestCase):
    def setUp(self):
        self.p = demo()
    def lesson(self, **kwargs):
        return {**requirements(self.p)[0], 'day':0, 'slot_id':'s1', 'teacher_id':'t2', 'room_id':'r2', 'locked':False, **kwargs}
    def test_demo_valid(self):
        validate_project(self.p)
    def test_overlap_slots_rejected(self):
        self.p['slots'][1]['start']='10:00'
        with self.assertRaisesRegex(Invalid,'пересекаются'): validate_project(self.p)
    def test_period_rejected(self):
        self.p['settings']['period_end']='2025-01-01'
        with self.assertRaisesRegex(Invalid,'позже'): validate_project(self.p)
    def test_unbounded_plan_rejected(self):
        self.p['plans'][0]['count']=10**9
        with self.assertRaisesRegex(Invalid, str(MAX_WEEKLY_LESSONS)): validate_project(self.p)
    def test_invalid_settings_rejected(self):
        self.p['settings']=None
        with self.assertRaisesRegex(Invalid,'Настройки'): validate_project(self.p)
    def test_reference_rejected(self):
        self.p['teachers'].pop()
        with self.assertRaisesRegex(Invalid,'преподаватель'): validate_project(self.p)
    def test_teacher_qualification(self):
        self.assertTrue(any('не может вести' in x for x in conflicts(self.p,[self.lesson(teacher_id='t1')],False)))
    def test_capacity_and_equipment(self):
        self.p['rooms'][1]['capacity']=10
        self.p['rooms'][1]['equipment']=[]
        errors=conflicts(self.p,[self.lesson()],False)
        self.assertTrue(any('мест' in e for e in errors))
        self.assertTrue(any('оборудование' in e for e in errors))
    def test_room_allowlist_applies_to_manual_moves_and_generation(self):
        self.p['subjects'][0]['room_ids'] = ['r1']
        self.assertTrue(any('список допустимых' in e for e in conflicts(self.p, [self.lesson()], False)))
        result = generate(self.p, attempts=4, generations=1, time_limit=3)
        rooms = {l['room_id'] for l in result['lessons'] if l['subject_id'] == 'sub1'}
        self.assertEqual(rooms, {'r1'})
        self.p['subjects'][0]['room_ids'] = ['unknown']
        with self.assertRaisesRegex(Invalid, 'неизвестная аудитория'):
            validate_project(self.p)
    def test_duration(self):
        self.p['subjects'][0]['duration']=120
        self.assertTrue(any('Продолжительность' in e for e in conflicts(self.p,[self.lesson()],False)))
    def test_unavailable_day(self):
        self.p['teachers'][1]['availability']={}
        self.assertTrue(any('недоступ' in e for e in conflicts(self.p,[self.lesson()],False)))
    def test_resources_collision(self):
        a=self.lesson(); b={**a,'id':'p11:1'}
        errors=conflicts(self.p,[a,b],False)
        for entity in ('группы','преподавателя','аудитории'):
            self.assertTrue(any('Конфликт '+entity in e for e in errors))
    def test_daily_maximum(self):
        self.p['teachers'][1]['max_daily']=1
        errors=conflicts(self.p,[self.lesson(),self.lesson(id='p11:1',slot_id='s2')],False)
        self.assertTrue(any('максимум' in e for e in errors))
    def test_missing_lessons(self):
        self.assertTrue(any('Не размещено' in e for e in conflicts(self.p,[])))
    def test_metrics_gap(self):
        a=self.lesson();b=self.lesson(id='p11:1',slot_id='s3')
        result=metrics(self.p,[a,b])
        self.assertEqual(result['student_windows'],1)
        self.assertEqual(result['teacher_windows'],1)

class EngineTests(unittest.TestCase):
    def setUp(self): self.p=demo()
    def build(self, algorithm='genetic', **options):
        return generate(self.p,algorithm,attempts=4,generations=2,time_limit=3,**options)
    def test_genetic_complete_and_conflict_free(self):
        r=self.build()
        self.assertEqual(len(r['lessons']),21)
        self.assertEqual(conflicts(self.p,r['lessons']),[])
        self.assertGreater(r['evaluations'],4)
    def test_multiagent_complete_and_conflict_free(self):
        r=self.build('multiagent')
        self.assertEqual(conflicts(self.p,r['lessons']),[])
        self.assertGreater(r['checked'],0)
    def test_generation_exceeds_previous_lesson_and_recursion_limits(self):
        p = demo()
        p.update(groups=[], teachers=[], subjects=[], rooms=[], plans=[])
        p['settings']['days'] = list(range(6))
        for i in range(54):
            gid, lab = f'g{i}', f'lab{i // 3}'
            p['groups'].append(dict(id=gid, name=gid, size=25, course=1))
            if i % 3 == 0:
                for number in range(2):
                    room_id = f'{lab}-{number}'
                    p['rooms'].append(dict(id=room_id, name=room_id, capacity=30, type='Лаборатория',
                                            equipment=[lab]))
            for j in range(5):
                sid = f'{gid}-{j}'
                p['teachers'].append(dict(id=sid, name=sid, max_daily=4, subject_ids=[sid]))
                p['subjects'].append(dict(id=sid, name=sid, kind='Лабораторная', duration=90,
                                           weekly_count=4, teacher_ids=[sid], equipment=[lab]))
                p['plans'].append(dict(id=sid, group_id=gid, subject_id=sid, count=4))
        for algorithm in ('genetic', 'multiagent'):
            with self.subTest(algorithm=algorithm):
                result = generate(p, algorithm, attempts=4, generations=1, time_limit=15)
                self.assertEqual(len(result['lessons']), 1080)
                self.assertEqual(conflicts(p, result['lessons']), [])
    def test_seed_reproducible(self):
        a=self.build(seed=12);b=self.build(seed=12)
        self.assertEqual(a['lessons'],b['lessons'])
        self.assertEqual(a['metrics'],b['metrics'])
    def test_locked_and_partial_preserved(self):
        first=self.build()['lessons'];first[0]['locked']=True
        next_=self.build(existing=first,preserve_groups=['g2'])['lessons']
        byid={l['id']:l for l in next_}
        for l in first:
            if l['locked'] or l['group_id']=='g2': self.assertEqual(l,byid[l['id']])
    def test_daily_group_target_clusters_six_lessons_into_two_days(self):
        self.p['plans'] = [dict(id='p11', group_id='g1', subject_id='sub1', count=6)]
        self.p['settings']['target_group_daily'] = 3
        for algorithm in ('genetic', 'multiagent'):
            with self.subTest(algorithm=algorithm):
                result = self.build(algorithm)
                loads = [sum(lesson['day'] == day for lesson in result['lessons'])
                         for day in self.p['settings']['days']]
                self.assertEqual(sorted(n for n in loads if n), [3, 3])
                self.assertEqual(result['metrics']['group_load_penalty'], 0)
                self.assertEqual(conflicts(self.p, result['lessons']), [])
    def test_insufficient_group_slots_explained(self):
        self.p['groups'][0]['availability']={'0':['s1']}
        with self.assertRaisesRegex(CannotSchedule,'доступно только 1'): self.build()
    def test_no_suitable_room_explained(self):
        self.p['rooms'][0]['capacity']=1
        with self.assertRaisesRegex(CannotSchedule,'нет подходящих'): self.build()
    def test_invalid_lock_rejected(self):
        lessons=self.build()['lessons'];lessons[0]['locked']=True;lessons[0]['teacher_id']='no'
        with self.assertRaisesRegex(CannotSchedule,'Закреплённые'): self.build(existing=lessons)

class StorageAndHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        cls.store=Store(Path(cls.temp.name)/'test.sqlite3')
        cls.server=ThreadingHTTPServer(('127.0.0.1',0),make_handler(cls.store))
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
        cls.base=f'http://127.0.0.1:{cls.server.server_port}'
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.thread.join();cls.temp.cleanup()
    def request(self,path,data=None,origin=None):
        req=Request(self.base+'/api/'+path,data=json.dumps(data).encode() if data is not None else None,headers={'Content-Type':'application/json',**({'Origin':origin} if origin else {})})
        with urlopen(req) as response: return json.load(response)
    def test_workflow_generate_copy_move_lock_delete_export(self):
        generated=self.request('generate',{'attempts':4,'generations':2,'time_limit':3})
        v=generated['state']['current']; original=copy.deepcopy(v)
        copied=self.request('version/copy',{'id':v['id']})['state']['current']
        self.assertNotEqual(copied['id'],v['id'])
        l=copied['lessons'][0]
        locked=self.request('lock',{'id':l['id'],'locked':True})
        with self.assertRaises(HTTPError) as error: self.request('move',{**l,'day':l['day']})
        self.assertEqual(error.exception.code,400)
        error.exception.close()
        self.request('lock',{'id':l['id'],'locked':False})
        preview=self.request('preview',{**l,'teacher_id':'missing'})
        self.assertTrue(preview['errors'])
        with self.assertRaises(HTTPError) as invalid:self.request('move',{**l,'teacher_id':'missing','allow_soft':True})
        invalid.exception.close()
        self.request('move',{**l,'allow_soft':True})
        self.assertEqual(self.store.version(v['id']),original)
        data=csv_bytes(copied,'group','g1').decode('utf-8-sig')
        self.assertIn('ИВТ-21',data);self.assertNotIn('ИВТ-22',data)
        with ZipFile(BytesIO(xlsx_bytes(copied))) as z:
            for name in z.namelist():ElementTree.fromstring(z.read(name))
        self.request('version/delete',{'id':copied['id']})
        self.assertEqual(self.store.version()['id'],v['id'])
    def test_comparison_and_http_exports(self):
        result=self.request('compare',{'attempts':4,'generations':1,'time_limit':3})
        self.assertEqual(len(result['results']),2)
        self.assertTrue(all(r['ok'] for r in result['results']))
        self.assertEqual(result['state']['current']['metrics']['score'],max(r['version']['metrics']['score'] for r in result['results']))
        with urlopen(self.base+'/api/export/xlsx?mode=group&entity=g1') as response:
            with ZipFile(BytesIO(response.read())) as z:
                xml=z.read('xl/worksheets/sheet1.xml').decode()
                self.assertIn('ИВТ-21',xml)
                self.assertNotIn('ИВТ-22',xml)
        with urlopen(self.base+'/api/export/csv?mode=teacher&entity=t2') as response:
            self.assertIn('Петрова',response.read().decode('utf-8-sig'))
    def test_soft_override_is_required(self):
        result=self.request('generate',{'attempts':4,'generations':1,'time_limit':3})
        v=result['state']['current']
        # Find an admissible move that increases the actual quality penalty.
        for l in v['lessons']:
            for day in v['project']['settings']['days']:
                for slot in v['project']['slots']:
                    move={**l,'day':day,'slot_id':slot['id']}
                    candidate=copy.deepcopy(v['lessons'])
                    candidate[next(i for i,x in enumerate(candidate) if x['id']==l['id'])]=move
                    if not conflicts(v['project'],candidate) and metrics(v['project'],candidate)['penalty']>v['metrics']['penalty']:
                        with self.assertRaises(HTTPError) as error:self.request('move',move)
                        error.exception.close()
                        self.assertEqual(self.store.version()['lessons'],v['lessons'])
                        saved=self.request('move',{**move,'allow_soft':True})
                        self.assertEqual(saved['state']['current']['metrics']['hard_conflicts'],0)
                        return
        self.fail('В демонстрационном наборе не найдено допустимое ухудшение.')
    def test_project_snapshot_survives_edit(self):
        r=self.request('generate',{'attempts':4,'generations':1,'time_limit':3})
        vid=r['state']['current']['id'];p=self.store.project();p['groups'][0]['name']='Новое имя'
        self.request('project',{'project':p})
        self.assertEqual(self.store.version(vid)['project']['groups'][0]['name'],'ИВТ-21')
        self.request('project',{'project':demo()})
    def test_generation_with_all_groups_preserved_does_not_duplicate_version(self):
        current = self.request('generate', {'time_limit':3})['state']['current']
        groups = [group['id'] for group in current['project']['groups']]
        result = self.request('generate', {'preserve_groups':groups, 'time_limit':1})
        self.assertTrue(result['results'][0]['reused_existing'])
        self.assertEqual(result['state']['current'], current)
    def test_cross_origin_write_rejected(self):
        with self.assertRaises(HTTPError) as e:self.request('project',{'project':demo()},'https://example.com')
        self.assertEqual(e.exception.code,403)
        e.exception.close()
    def test_persistence(self):
        reloaded=Store(self.store.path)
        self.assertEqual(reloaded.state(),self.store.state())

if __name__=='__main__':unittest.main()

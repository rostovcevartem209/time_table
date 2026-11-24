'use strict';
const $ = s => document.querySelector(s);
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const days = ['Понедельник','Вторник','Среда','Четверг','Пятница','Суббота','Воскресенье'];
const shortDays = ['ПН','ВТ','СР','ЧТ','ПТ','СБ','ВС'];
const names = {groups:'Группы',teachers:'Преподаватели',subjects:'Дисциплины',rooms:'Аудитории',slots:'Временные слоты',plans:'Учебные планы'};
let state, tab = 'schedule', dataKind = 'groups', mode = 'group', entity = '', comparison = [], planGroup = '';
let previewSerial = 0;
function lookup(p,kind,id){return p[kind].find(x=>x.id===id) || {name:'Удалено'};}
function sortedSlots(p){return [...p.slots].sort((a,b)=>a.start.localeCompare(b.start));}
function notice(text,error=false){const el=$('#notice');el.hidden=false;el.className=error?'error':'success';el.innerHTML=`<span>${esc(text)}</span><button data-action="dismiss">×</button>`;}
async function api(path,body){const r=await fetch('/api/'+path,body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});const result=await r.json();if(!r.ok)throw Error(result.error||'Ошибка сервера');if(result.state)state=result.state;return result;}
async function run(action){try{await action();}catch(e){notice(e.message,true);}}
function modal(title,html){$('#dialog-content').innerHTML=`<div class="dialog-head"><h2>${esc(title)}</h2><button data-action="close" aria-label="Закрыть">×</button></div>${html}`;if(!$('#dialog').open)$('#dialog').showModal();}
const buttons = (save='Сохранить')=>`<div class="dialog-actions"><button type="button" data-action="close">Отмена</button><button class="primary" type="submit">${save}</button></div>`;
function field(label,key,value='',type='text',extra=''){return `<label class="field">${esc(label)}<input name="${key}" type="${type}" value="${esc(value)}" ${extra}></label>`;}
function select(label,key,items,value){return `<label class="field">${esc(label)}<select name="${key}">${items.map(x=>`<option value="${esc(x.id)}" ${String(x.id)===String(value)?'selected':''}>${esc(x.name)}</option>`).join('')}</select></label>`;}
function checkList(label,key,items,values=[]){return `<div class="field"><strong>${esc(label)}</strong><div class="checks">${items.map(x=>`<label><input type="checkbox" name="${key}" value="${esc(x.id)}" ${values.includes(x.id)?'checked':''}> ${esc(x.name)}</label>`).join('')||'<span class="minor">Сначала добавьте записи в справочнике.</span>'}</div></div>`;}
function render(){
 const meta={schedule:['Расписание','Выберите группу, преподавателя или аудиторию.'],data:['Группы и ресурсы','Добавляйте и редактируйте данные для составления расписания.'],plans:['Учебная нагрузка','Количество занятий каждой дисциплины за неделю.'],settings:['Правила расписания','Учебные дни, нагрузка и пожелания.'],versions:['Сохранённые варианты','Открывайте расписания и сравнивайте результаты.']}[tab];
 $('#title').textContent=meta[0];$('#subtitle').textContent=meta[1];$('#breadcrumb').textContent=meta[0].toUpperCase();
 document.querySelectorAll('#nav button').forEach(b=>b.classList.toggle('active',b.dataset.tab===tab));
 if(tab==='schedule')renderSchedule();if(tab==='data')renderData();if(tab==='plans')renderPlans();if(tab==='settings')renderSettings();if(tab==='versions')renderVersions();
}
function stats(v){
 const m=v.metrics;
 return `<div class="cards">
 <div class="stat"><label>Качество расписания</label><strong>${m.score}</strong><small>из 100</small></div>
 <div class="stat"><label>Конфликты</label><strong class="${m.hard_conflicts?'danger':'good'}">${m.hard_conflicts}</strong><small>${m.hard_conflicts?'Требуют проверки':'Проверка пройдена'}</small></div>
 <div class="stat"><label>Окна между парами</label><strong>${m.student_windows+m.teacher_windows}</strong><small>У групп ${m.student_windows}, у преподавателей ${m.teacher_windows}</small></div>
 </div>`;
}
function renderSchedule(){
 const v=state.current;if(!v){$('#content').innerHTML=`<div class="cards">${[['Учебные группы',state.project.groups.length],['Преподаватели',state.project.teachers.length],['Дисциплины',state.project.subjects.length],['Занятий в неделю',state.project.plans.reduce((s,x)=>s+x.count,0)]].map(([label,n])=>`<div class="stat"><label>${label}</label><strong>${n}</strong></div>`).join('')}</div><div class="panel empty"><div class="empty-icon">▦</div><h2>Неделя начинается с плана</h2><p>Демонстрационные данные уже добавлены.<br>Проверьте справочники или сразу сформируйте первое расписание.</p><button class="primary" data-action="generate-open">✦ Сформировать расписание</button></div>`;return;}
 const p=v.project, kind={group:'groups',teacher:'teachers',room:'rooms'}[mode];
 if(!p[kind].some(x=>x.id===entity))entity=p[kind][0]?.id||'';
 const lessons=v.lessons.filter(l=>l[`${mode}_id`]===entity);
 $('#content').innerHTML=stats(v)+`<div class="info-line"><span class="tag">${esc(v.name)}</span><span class="minor">${esc(p.settings.period_start)} — ${esc(p.settings.period_end)}</span><span class="minor">${v.algorithm==='genetic'?'Генетический алгоритм':'Мультиагентный подход'}${v.modified?' · изменено вручную':''}</span></div><div class="panel"><div class="toolbar"><div class="row"><div class="segmented">${[['group','По группе'],['teacher','По преподавателю'],['room','По аудитории']].map(([id,label])=>`<button data-action="mode" data-mode="${id}" class="${mode===id?'active':''}">${label}</button>`).join('')}</div><select id="entity-select" aria-label="Выберите группу, преподавателя или аудиторию">${p[kind].map(x=>`<option value="${esc(x.id)}" ${entity===x.id?'selected':''}>${esc(x.name)}</option>`).join('')}</select></div><div class="row"><button data-action="export" data-format="csv">CSV</button><button data-action="export" data-format="xlsx">Excel</button><button data-action="print">Печать / PDF</button></div></div><div class="table-wrap"><table class="grid-table"><thead><tr><th>ПАРА / ВРЕМЯ</th>${p.settings.days.map(d=>`<th>${esc(days[d])}${mode==='group'&&p.settings.target_group_daily?`<div class="minor">Пар за день — ${lessons.filter(l=>l.day===d).length}</div>`:''}</th>`).join('')}</tr></thead><tbody>${sortedSlots(p).map(s=>`<tr><td><strong>${esc(s.name)}</strong>${esc(s.start)} — ${esc(s.end)}</td>${p.settings.days.map(d=>`<td>${lessons.filter(l=>l.day===d&&l.slot_id===s.id).map(l=>`<button class="lesson c${p.subjects.findIndex(x=>x.id===l.subject_id)%4}" data-action="edit-lesson" data-id="${esc(l.id)}"><strong>${l.locked?'🔒 ':''}${esc(lookup(p,'subjects',l.subject_id).name)}</strong><span>${esc(lookup(p,'subjects',l.subject_id).kind)} · ${esc(lookup(p,'groups',l.group_id).name)}</span><span>${esc(lookup(p,'teachers',l.teacher_id).name)}</span><span>Ауд. ${esc(lookup(p,'rooms',l.room_id).name)}</span></button>`).join('')||'<div class="empty-slot">—</div>'}</td>`).join('')}</tr>`).join('')}</tbody></table></div><div class="hint">Нажмите на пару, чтобы изменить время, преподавателя или аудиторию.</div></div><details class="panel body-pad"><summary>Подробности расчёта</summary><p class="minor">Время поиска — ${v.elapsed} с. Проверено вариантов — ${v.evaluations}.</p><div class="row"><span class="tag">Средняя нагрузка: ${v.metrics.average_daily} пары / день на группу</span><span class="tag">Максимум подряд: ${v.metrics.max_consecutive}</span><span class="tag">Занятость аудиторий: ${v.metrics.room_utilization}%</span><span class="tag">Нежелательных назначений: ${v.metrics.undesired}</span><span class="tag">Проверено размещений: ${v.checked}</span></div></details>`;
}
function availabilityEditor(p,row,key='availability'){
 const preference=key!=='availability';
 return `<div class="availability"><table><thead><tr><th>День</th>${sortedSlots(p).map(s=>`<th>${esc(s.name)}<br>${esc(s.start)}</th>`).join('')}</tr></thead><tbody>${p.settings.days.map(d=>`<tr><th>${shortDays[d]}</th>${sortedSlots(p).map(s=>{const checked=preference?(row[key]||[]).includes(`${d}:${s.id}`):row.availability===null||row.availability===undefined||(row.availability[String(d)]||[]).includes(s.id);return `<td><input type="checkbox" name="${key}" value="${d}:${esc(s.id)}" aria-label="${esc(days[d])} ${esc(s.name)}" ${checked?'checked':''}></td>`;}).join('')}</tr>`).join('')}</tbody></table></div>`;
}
function renderData(){
 const p=state.project, rows=p[dataKind];
 let columns,values;
 if(dataKind==='groups'){columns=['Название','Студентов','Курс','Направление'];values=x=>[x.name,x.size,x.course,x.faculty||'—'];}
 if(dataKind==='teachers'){columns=['ФИО','Дисциплины','Макс. в день','Доступность'];values=x=>[x.name,x.subject_ids.map(id=>lookup(p,'subjects',id).name).join(', '),x.max_daily,x.availability==null?'Все рабочие пары':'Выбраны дни и пары'];}
 if(dataKind==='subjects'){columns=['Дисциплина','Тип','Занятий / нед.','Длительность','Аудитория'];values=x=>[x.name,x.kind,x.weekly_count,`${x.duration} мин.`,x.room_ids?.length?x.room_ids.map(id=>lookup(p,'rooms',id).name).join(', '):x.room_type||'Любой тип'];}
 if(dataKind==='rooms'){columns=['Номер','Вместимость','Тип','Оборудование'];values=x=>[x.name,x.capacity,x.type,x.equipment.join(', ')||'—'];}
 if(dataKind==='slots'){columns=['Пара','Начало','Окончание'];values=x=>[x.name,x.start,x.end];}
 $('#content').innerHTML=`<div class="panel"><div class="toolbar"><div class="segmented">${Object.entries(names).filter(([k])=>k!=='plans').map(([k,n])=>`<button data-action="data-kind" data-kind="${k}" class="${dataKind===k?'active':''}">${n}</button>`).join('')}</div><button class="primary" data-action="new-record" data-kind="${dataKind}">+ Добавить</button></div><div class="table-wrap"><table><thead><tr>${columns.map(c=>`<th>${c}</th>`).join('')}<th></th></tr></thead><tbody>${rows.map(x=>`<tr>${values(x).map(v=>`<td>${esc(v)}</td>`).join('')}<td class="actions"><div class="row"><button data-action="edit-record" data-kind="${dataKind}" data-id="${esc(x.id)}">Изменить</button><button class="danger" data-action="delete-record" data-kind="${dataKind}" data-id="${esc(x.id)}">Удалить</button></div></td></tr>`).join('')||`<tr><td colspan="6">Пока нет записей.</td></tr>`}</tbody></table></div><div class="hint">Изменения справочников применяются к следующей генерации. Сохранённые версии содержат собственный снимок данных.</div></div><div class="row"><button data-action="project-export">Скачать проект JSON</button><button data-action="project-import">Импорт проекта JSON</button><input type="file" id="import-file" class="import" accept=".json,application/json"></div>`;
}
function recordModal(kind,id){
 const p=state.project,row=id?p[kind].find(x=>x.id===id):{};
 let html='';
 if(kind==='groups')html=field('Название','name',row.name||'','text','required maxlength="100"')+field('Количество студентов','size',row.size||25,'number','min="1" required')+field('Курс','course',row.course||1,'number','min="1" required')+field('Факультет / направление','faculty',row.faculty||'')+field('Форма обучения','mode',row.mode||'Очная');
 if(kind==='teachers')html=field('ФИО','name',row.name||'','text','required maxlength="150"')+field('Максимум занятий в день','max_daily',row.max_daily||4,'number','min="1" required')+`<div class="wide">${checkList('Может вести дисциплины','subject_ids',p.subjects.map(x=>({...x,name:`${x.name} · ${x.kind}`})),row.subject_ids||[])}</div>`;
 if(kind==='subjects')html=field('Название','name',row.name||'','text','required maxlength="150"')+select('Тип занятия','kind',['Лекция','Практика','Лабораторная','Семинар','Другое'].map(x=>({id:x,name:x})),row.kind||'Лекция')+field('Занятий в неделю по умолчанию','weekly_count',row.weekly_count||2,'number','min="1" required')+field('Продолжительность, минут','duration',row.duration||90,'number','min="1" required')+field('Требуемый тип аудитории (пусто — любой)','room_type',row.room_type||'')+field('Оборудование, через запятую','equipment',(row.equipment||[]).join(', '))+`<div class="wide">${checkList('Допустимые аудитории (пусто — любая подходящая)','room_ids',p.rooms,row.room_ids||[])}${checkList('Допустимые преподаватели (пусто — все квалифицированные)','teacher_ids',p.teachers,row.teacher_ids||[])}<p class="minor">Дисциплина также должна быть отмечена в квалификации преподавателя.</p></div>`;
 if(kind==='rooms')html=field('Номер / название','name',row.name||'','text','required maxlength="100"')+field('Вместимость','capacity',row.capacity||30,'number','min="1" required')+field('Тип аудитории','type',row.type||'Обычная','text','required')+field('Оборудование, через запятую','equipment',(row.equipment||[]).join(', '));
 if(kind==='slots')html=field('Название','name',row.name||'','text','required')+field('Начало','start',row.start||'09:00','time','required')+field('Окончание','end',row.end||'10:30','time','required');
 if(['groups','teachers','rooms'].includes(kind))html+=`<div class="wide"><h3>Доступность · жёсткое ограничение</h3><p class="minor">Отметьте разрешённые пары. Пустая таблица означает полную недоступность.</p><label><input type="checkbox" name="unrestricted" ${row.availability==null||!id?'checked':''}> Без ограничений (в том числе при добавлении новых слотов)</label>${availabilityEditor(p,row)}${kind==='teachers'?`<h3 style="margin-top:20px">Предпочтительные пары</h3>${availabilityEditor(p,row,'preferred')}<h3 style="margin-top:20px">Нежелательные пары</h3>${availabilityEditor(p,row,'undesired')}`:''}</div>`;
 modal(`${id?'Изменить':'Добавить'} · ${names[kind]}`,`<form id="record-form" data-kind="${kind}" data-id="${esc(id||'')}"><div class="form-grid">${html}</div><div id="form-error"></div>${buttons()}</form>`);
}
async function saveRecord(form){
 const kind=form.dataset.kind,id=form.dataset.id,p=structuredClone(state.project),f=new FormData(form),old=p[kind].find(x=>x.id===id)||{},r={...old,id:id||crypto.randomUUID()};
 for(const key of ['name','faculty','mode','type','room_type','kind','start','end'])if(f.has(key))r[key]=String(f.get(key)).trim();
 for(const key of ['size','course','capacity','max_daily','weekly_count','duration'])if(f.has(key))r[key]=Number(f.get(key));
 if(kind==='teachers')r.subject_ids=f.getAll('subject_ids');
 if(kind==='subjects'){r.teacher_ids=f.getAll('teacher_ids');r.room_ids=f.getAll('room_ids');}
 if(['rooms','subjects'].includes(kind))r.equipment=String(f.get('equipment')).split(',').map(s=>s.trim()).filter(Boolean);
 if(['groups','teachers','rooms'].includes(kind)){
  r.availability=null;
  if(!f.has('unrestricted')){r.availability={};for(const value of f.getAll('availability')){const cut=value.indexOf(':'),d=value.slice(0,cut),s=value.slice(cut+1);(r.availability[d]??=[]).push(s);}}
  if(kind==='teachers'){r.preferred=f.getAll('preferred');r.undesired=f.getAll('undesired');}
 }
 if(id)p[kind]=p[kind].map(x=>x.id===id?r:x);else p[kind].push(r);
 await api('project',{project:p});$('#dialog').close();render();notice('Запись сохранена.');
}
function renderPlans(){const p=state.project;
 if(!p.groups.some(g=>g.id===planGroup))planGroup=p.groups[0]?.id||'';
 const plans=p.plans.filter(plan=>plan.group_id===planGroup);
 const total=plans.reduce((sum,plan)=>sum+plan.count,0);$('#content').innerHTML=`<div class="info-line"><span class="tag">${total} занятий в неделю</span><span class="minor">${plans.length} дисциплин и видов занятий</span></div><div class="panel"><div class="toolbar"><label class="plan-filter">Группа <select id="plan-group" aria-label="Группа учебного плана">${p.groups.map(g=>`<option value="${esc(g.id)}" ${g.id===planGroup?'selected':''}>${esc(g.name)}</option>`).join('')}</select></label><button class="primary" data-action="new-plan">+ Добавить дисциплину группе</button></div><div class="table-wrap"><table><thead><tr><th>Группа</th><th>Дисциплина</th><th>Тип</th><th>Занятий / неделю</th><th></th></tr></thead><tbody>${plans.map(x=>`<tr><td>${esc(lookup(p,'groups',x.group_id).name)}</td><td>${esc(lookup(p,'subjects',x.subject_id).name)}</td><td>${esc(lookup(p,'subjects',x.subject_id).kind)}</td><td>${x.count}</td><td class="actions"><button data-action="edit-plan" data-id="${esc(x.id)}">Изменить</button> <button class="danger" data-action="delete-record" data-kind="plans" data-id="${esc(x.id)}">Удалить</button></td></tr>`).join('')||'<tr><td colspan="5">Добавьте первую позицию учебного плана.</td></tr>'}</tbody></table></div></div>`;}
function planModal(id){const p=state.project,r=p.plans.find(x=>x.id===id)||{};if(!p.groups.length||!p.subjects.length)throw Error('Сначала добавьте группы и дисциплины.');modal('Позиция учебного плана',`<form id="plan-form" data-id="${esc(id||'')}">${select('Группа','group_id',p.groups,r.group_id||planGroup)}${select('Дисциплина','subject_id',p.subjects.map(x=>({...x,name:`${x.name} · ${x.kind}`})),r.subject_id)}${field('Занятий в неделю','count',r.count||p.subjects[0].weekly_count,'number','min="1" required')}<div id="form-error"></div>${buttons()}</form>`);}
function renderSettings(){const s=state.project.settings;$('#content').innerHTML=`<form id="settings-form"><div class="settings-grid"><div class="panel body-pad"><h2>Учебный период</h2><p>Один недельный шаблон повторяется в течение периода.</p>${field('Начало периода','period_start',s.period_start,'date','required')}${field('Окончание периода','period_end',s.period_end,'date','required')}${checkList('Рабочие дни','days',days.map((name,id)=>({id:String(id),name})),s.days.map(String))}${field('Цель по числу пар у группы за учебный день','target_group_daily',s.target_group_daily??0,'number','min="0" max="24" required')}<p class="minor">0 отключает цель. Дни без занятий не учитываются. Приоритет задаёт ползунок «Нагрузка групп и преподавателей».</p>${field('Желательный максимум пар подряд','max_consecutive',s.max_consecutive,'number','min="1" required')}</div><div class="panel body-pad"><h2>Приоритеты качества</h2><p>0 — не учитывать; 10 — высокий приоритет.</p>${Object.entries({windows:'Минимизация окон',balance:'Нагрузка групп и преподавателей',preferences:'Пожелания преподавателей',late:'Избегать поздних пар',consecutive:'Избегать длинных серий'}).map(([k,label])=>`<label class="weight"><span>${label}</span><input type="range" min="0" max="10" name="${k}" value="${s.weights[k]}"><output>${s.weights[k]}</output></label>`).join('')}<div class="alert">Жёсткие ограничения всегда обязательны. Доступность и максимум занятий преподавателя задаются в справочниках.</div></div></div><button class="primary" type="submit">Сохранить настройки</button></form>`;}
function generateModal(compare=false){
 const p=state.project;
 const large=p.plans.reduce((total,plan)=>total+plan.count,0)>250;
 const preserved=state.current?`<details class="generation-preserve">
  <summary>Сохранить занятия выбранных групп или преподавателей</summary>
  <p class="minor">Закреплённые занятия сохраняются автоматически.</p>
  ${checkList('Группы','preserve_groups',p.groups)}${checkList('Преподаватели','preserve_teachers',p.teachers)}
 </details>`:'';
 modal('Построение расписания',`<form id="generate-form">
  <div class="generation-fields">
   <div class="form-grid">
    ${select('Алгоритм','algorithm',[{id:'genetic',name:'Генетический алгоритм'},{id:'multiagent',name:'Мультиагентный аукцион'}],'genetic')}
    ${field('Время поиска, секунд','time_limit',large?30:10,'number','min="1" max="60" required')}
    <div class="wide"><details class="advanced-settings"><summary>Параметры поиска</summary><div class="form-grid">${field('Номер случайного набора','seed',42,'number','required')}
    ${field('Начальные попытки','attempts',large?4:10,'number','min="4" max="40" required')}
    ${field('Раунды улучшения','generations',large?1:10,'number','min="1" max="80" required')}
    </div></details></div>
    <div class="wide"><label><input type="checkbox" name="compare" ${compare?'checked':''}> Сравнить оба алгоритма и сохранить два варианта</label>${preserved}</div>
   </div>
  </div>
  <div id="form-error" aria-live="polite"></div>
  ${buttons('Создать расписание')}
 </form>`);
}
function renderVersions(){
 const rows=state.versions;
 const comparisonHtml=comparison.length?`<div class="panel body-pad"><h2>Результаты последнего сравнения</h2><div class="compare-grid">${comparison.map(r=>r.ok?`<div><h3>${(r.algorithm||r.version.algorithm)==='genetic'?'Генетический алгоритм':'Мультиагентный подход'}</h3><strong>${r.version.metrics.score} / 100</strong><div class="chart-bar"><span style="width:${r.version.metrics.score}%"></span></div><p>Окна: ${r.version.metrics.student_windows+r.version.metrics.teacher_windows} · Конфликты: ${r.version.metrics.hard_conflicts}${r.reused_existing?'<br>Сохранён прежний вариант':'<br>Время: '+r.version.elapsed+' с · Варианты: '+r.version.evaluations+'<br>Проверено размещений: '+r.version.checked}</p></div>`:`<div class="alert error">${esc(r.algorithm)}: ${esc(r.error)}</div>`).join('')}</div></div>`:'';
 $('#content').innerHTML=comparisonHtml+`<div class="panel"><div class="toolbar"><h2>Сохранённые расписания</h2><button data-action="compare-open">Сравнить алгоритмы</button></div><div class="table-wrap"><table><thead><tr><th>Версия</th><th>Алгоритм</th><th>Качество</th><th>Создано</th><th></th></tr></thead><tbody>${rows.map(v=>`<tr class="${state.current?.id===v.id?'version-active':''}"><td>${esc(v.name)} ${state.current?.id===v.id?'<span class="tag">Активная</span>':''}</td><td>${v.algorithm==='genetic'?'Генетический':'Мультиагентный'}</td><td><strong>${v.score}</strong> / 100</td><td>${esc(new Date(v.created).toLocaleString('ru-RU'))}</td><td class="actions"><div class="row"><button data-action="select-version" data-id="${v.id}">Открыть</button><button data-action="copy-version" data-id="${v.id}">Копия</button><button data-action="rename-version" data-id="${v.id}">Название</button><button class="danger" data-action="delete-version" data-id="${v.id}">Удалить</button></div></td></tr>`).join('')||'<tr><td colspan="5">Версии появятся после генерации.</td></tr>'}</tbody></table></div><div class="hint">Каждая генерация сохраняет новую версию. Ручные изменения сохраняются в активной версии. Сделайте копию перед редактированием, чтобы сохранить исходный вариант.</div></div>`;
}
function lessonModal(id){const v=state.current,p=v.project,l=v.lessons.find(x=>x.id===id);modal(`${lookup(p,'subjects',l.subject_id).name} · ${lookup(p,'groups',l.group_id).name}`,`<form id="lesson-form" data-id="${esc(id)}"><div class="form-grid">${select('День','day',p.settings.days.map(d=>({id:d,name:days[d]})),l.day)}${select('Время','slot_id',sortedSlots(p).map(s=>({id:s.id,name:`${s.name} · ${s.start}–${s.end}`})),l.slot_id)}${select('Преподаватель','teacher_id',p.teachers,l.teacher_id)}${select('Аудитория','room_id',p.rooms,l.room_id)}</div><div class="row"><button type="button" data-action="toggle-lock" data-id="${esc(id)}" data-locked="${!l.locked}">${l.locked?'🔓 Снять закрепление':'🔒 Закрепить занятие'}</button><label><input type="checkbox" name="allow_soft"> Разрешить ухудшение мягких ограничений</label></div>${l.locked?'<div class="alert warning" style="margin-top:16px">Занятие закреплено. Для редактирования снимите закрепление.</div>':''}<div id="preview"></div><div id="form-error"></div>${buttons('Применить изменение')}</form>`);if(l.locked)$('#lesson-form button[type="submit"]').disabled=true;previewLesson();}
function moveBody(form){const f=new FormData(form);return {id:form.dataset.id,day:Number(f.get('day')),slot_id:f.get('slot_id'),teacher_id:f.get('teacher_id'),room_id:f.get('room_id'),allow_soft:f.has('allow_soft')};}
async function previewLesson(){const form=$('#lesson-form');if(!form)return;const serial=++previewSerial;try{const r=await api('preview',moveBody(form));if(serial!==previewSerial||!$('#preview'))return;$('#preview').innerHTML=r.errors.length?`<div class="alert error">${r.errors.map(esc).join('<br>')}</div>`:`<div class="alert ${r.warning?'warning':'success'}">${r.warning?'Мягкие ограничения ухудшаются. Для сохранения отметьте разрешение.':'Перемещение допустимо.'}<br>Оценка: ${r.metrics.score} / 100 · Окна: ${r.metrics.student_windows+r.metrics.teacher_windows}</div>`;}catch(e){if($('#preview'))$('#preview').innerHTML=`<div class="alert error">${esc(e.message)}</div>`;}}
function confirmModal(title,text,action,kind,id){modal(title,`<p>${esc(text)}</p><div class="dialog-actions"><button data-action="close">Отмена</button><button class="danger" data-action="${action}" data-kind="${esc(kind||'')}" data-id="${esc(id)}">Удалить</button></div>`);}
async function clickAction(b){const a=b.dataset.action,id=b.dataset.id,kind=b.dataset.kind;
 if(a==='close'){$('#dialog').close();previewSerial++;return;}
 if(a==='dismiss'){$('#notice').hidden=true;return;}
 if(a==='generate-open'||a==='compare-open'){generateModal(a==='compare-open');return;}
 if(a==='mode'){mode=b.dataset.mode;entity='';render();return;}
 if(a==='data-kind'){dataKind=kind;render();return;}
 if(a==='new-record'||a==='edit-record'){recordModal(kind,id);return;}
 if(a==='new-plan'||a==='edit-plan'){planModal(id);return;}
 if(a==='delete-record'){confirmModal('Удалить запись?', 'Ссылки из учебных планов, квалификации и доступности должны быть удалены заранее. Сохранённые версии останутся доступны.','delete-record-confirm',kind,id);return;}
 if(a==='delete-record-confirm'){const p=structuredClone(state.project);p[kind]=p[kind].filter(x=>x.id!==id);await api('project',{project:p});$('#dialog').close();render();notice('Запись удалена.');return;}
 if(a==='edit-lesson'){lessonModal(id);return;}
 if(a==='toggle-lock'){await api('lock',{id,locked:b.dataset.locked==='true'});render();lessonModal(id);return;}
 if(a==='select-version'){await api('version/select',{id:Number(id)});tab='schedule';render();return;}
 if(a==='copy-version'){await api('version/copy',{id:Number(id)});render();notice('Копия создана и открыта.');return;}
 if(a==='rename-version'){const v=state.versions.find(v=>v.id===Number(id));modal('Название версии',`<form id="rename-form" data-id="${id}">${field('Название','name',v.name,'text','required maxlength="200"')}<div id="form-error"></div>${buttons()}</form>`);return;}
 if(a==='delete-version'){confirmModal('Удалить версию?','Удаление этой версии расписания нельзя отменить.','delete-version-confirm','',id);return;}
 if(a==='delete-version-confirm'){await api('version/delete',{id:Number(id)});$('#dialog').close();render();return;}
 if(a==='export'){location.href=`/api/export/${b.dataset.format}?mode=${mode}&entity=${encodeURIComponent(entity)}`;return;}
 if(a==='print'){window.print();return;}
 if(a==='project-export'){location.href='/api/project/export';return;}
 if(a==='project-import'){$('#import-file').click();return;}
}
document.addEventListener('click',e=>{const nav=e.target.closest('[data-tab]');if(nav){tab=nav.dataset.tab;render();return;}const b=e.target.closest('[data-action]');if(b){e.preventDefault();run(()=>clickAction(b));}});
document.addEventListener('input',e=>{if(e.target.type==='range')e.target.nextElementSibling.textContent=e.target.value;});
document.addEventListener('change',e=>{
 if(e.target.name==='availability'&&e.target.closest('#record-form'))$('#record-form input[name="unrestricted"]').checked=false;
 if(e.target.id==='plan-group'){planGroup=e.target.value;renderPlans();}
 if(e.target.id==='entity-select'){entity=e.target.value;renderSchedule();}
 if(e.target.closest('#lesson-form'))previewLesson();
 if(e.target.name==='subject_id'&&e.target.closest('#plan-form')){const s=lookup(state.project,'subjects',e.target.value);$('#plan-form input[name="count"]').value=s.weekly_count||1;}
 if(e.target.id==='import-file'){const file=e.target.files[0];if(file)run(async()=>{if(file.size>2000000)throw Error('Файл слишком большой. Максимум 2 МБ.');const p=JSON.parse(await file.text());modal('Импорт проекта',`<p>Файл: ${esc(file.name)}. Будут заменены справочники, учебные планы и настройки. Сохранённые версии останутся доступны.</p><form id="import-form"><div id="form-error"></div>${buttons('Импортировать')}</form>`);$('#import-form')._project=p;});}
});
document.addEventListener('submit',async e=>{
 e.preventDefault();const form=e.target,submit=form.querySelector('[type="submit"]');if(submit)submit.disabled=true;
 try{
  const f=new FormData(form);
  if(form.id==='record-form')await saveRecord(form);
  if(form.id==='plan-form'){const p=structuredClone(state.project),id=form.dataset.id,r={id:id||crypto.randomUUID(),group_id:f.get('group_id'),subject_id:f.get('subject_id'),count:Number(f.get('count'))};if(id)p.plans=p.plans.map(x=>x.id===id?r:x);else p.plans.push(r);await api('project',{project:p});$('#dialog').close();render();notice('Учебный план сохранён.');}
  if(form.id==='settings-form'){const p=structuredClone(state.project);p.settings={...p.settings,target_group_daily:Number(f.get('target_group_daily')),days:f.getAll('days').map(Number),period_start:f.get('period_start'),period_end:f.get('period_end'),max_consecutive:Number(f.get('max_consecutive')),weights:Object.fromEntries(['windows','balance','preferences','late','consecutive'].map(k=>[k,Number(f.get(k))]))};await api('project',{project:p});render();notice('Настройки сохранены.');}
  if(form.id==='generate-form'){submit.textContent='Построение…';$('#form-error').innerHTML='';$('#busy').hidden=false;const result=await api(f.has('compare')?'compare':'generate',{algorithm:f.get('algorithm'),seed:Number(f.get('seed')),attempts:Number(f.get('attempts')),generations:Number(f.get('generations')),time_limit:Number(f.get('time_limit')),preserve_groups:f.getAll('preserve_groups'),preserve_teachers:f.getAll('preserve_teachers')});comparison=f.has('compare')?result.results:comparison;$('#dialog').close();tab=f.has('compare')?'versions':'schedule';render();const successful=result.results.filter(r=>r.ok);const added=successful.some(r=>!r.reused_existing);notice(added?'Расписание сформировано и сохранено. Лучший вариант открыт.':successful.length?'Поиск завершён. Планировщик оставил прежний допустимый вариант.':'Ни один алгоритм не нашёл расписание. Причины показаны в сравнении.',!successful.length);}
  if(form.id==='lesson-form'){await api('move',moveBody(form));$('#dialog').close();render();notice('Изменение проверено и сохранено.');}
  if(form.id==='rename-form'){await api('version/rename',{id:Number(form.dataset.id),name:f.get('name')});$('#dialog').close();render();}
  if(form.id==='import-form'){await api('project',{project:form._project});$('#dialog').close();render();notice('Проект импортирован.');}
 }catch(e){const el=form.querySelector('#form-error');if(el)el.innerHTML=`<div class="alert error">${esc(e.message)}</div>`;else notice(e.message,true);}
 finally{$('#busy').hidden=true;if(submit){submit.disabled=false;if(form.id==='generate-form')submit.textContent='Создать расписание';}}
});
run(async()=>{state=await api('state');render();$('#generate-open').disabled=false;});

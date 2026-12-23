from pathlib import Path
from collections import Counter
from statistics import median
import sqlite3, json, secrets, os, random
from functools import lru_cache
from flask import Flask,request,session,redirect,abort,render_template,send_file,flash
from contextlib import closing
ROOT=Path(__file__).resolve().parent
app=Flask(__name__)
app.secret_key=secrets.token_bytes(32)
app.config.update(SESSION_COOKIE_SAMESITE='Strict',MAX_CONTENT_LENGTH=100000,STATE=ROOT/'progress.db')
paths=[[1,2,3],[4,5,6],[7,8,9],[10,8,9],[11,12,13],[12,4,3]]
resources=[None,
['截止时间清单','整理未交作业，确认补交期限','作业名称|原截止日|可补交时间','每项作业都有明确的处理日期'],
['任务拆分表','将积压的作业拆成小任务','作业|具体步骤|预计用时','每一步都能独立完成并检查'],
['提交自查表','核对文件和平台提交状态','作业名称|文件版本|提交回执','确认平台已收到正确版本'],
['任务清单','选定下一次学习的具体内容','学习单元|优先任务|预期成果','列出一项今天能完成的任务'],
['本周进度计划','为本周任务安排固定时段','日期|学习时段|任务','每项任务都有开始和结束时间'],
['每日完成记录表','记录实际学习进度','日期|完成内容|剩余任务','每天记录一项可核实的学习成果'],
['错题分析指南','找出失分原因','题目|错误原因|对应知识点','能说明错误发生在哪一步'],
['订正示例','按示例重做错题。例：求平均数时漏除项数，改为总和除以项数','原做法|修正步骤|验证结果','独立复述正确步骤并核对结果'],
['自测练习','合上笔记解释概念，再独立重做一道同类题','概念解释|解题过程|核对结果','能独立答对并解释理由'],
['短期任务计划表','先恢复学习节奏，再复习薄弱内容','开始时间|复习主题|练习量','完成一次定时复习和一道练习'],
['待核任务清单','核实缺少记录的任务','任务|缺少的记录|核实对象','逐项注明待核实的内容'],
['学习记录核对表','对照平台检查学习记录','日期|实际活动|平台记录','所有差异都已标明'],
['进度计划表','根据已核实的情况安排下一步','当前进度|下个目标|检查日期','目标有完成日期和检查方式']]

types=['任务拖延','参与不足','掌握薄弱','双重不足','证据不足','暂无明显薄弱项']
friendly=['有作业需要处理','建议恢复学习节奏','建议多做订正练习','投入和练习都需要加强','先核对学习记录','保持当前进度']
def read(query,*args):
    with closing(sqlite3.connect(ROOT/'study.db')) as db:
        db.row_factory=sqlite3.Row
        return [dict(x) for x in db.execute(query,args)]
courses=[x['course'] for x in read('select distinct course from learn order by course')]
info=json.loads(read('select data from result')[0]['data'])
def state(sql,*args):
    with closing(sqlite3.connect(app.config['STATE'])) as db,db:
        db.execute('create table if not exists progress(course,sid,r,step,answers,done,primary key(course,sid,r,step))')
        db.execute('create table if not exists ratings(caseid,arm,fit,sequence,reason,primary key(caseid,arm))')
        return db.execute(sql,args).fetchall()

def classify(x,r):
    low=x['active']<x['q']
    m=x['mastery'] if r else None
    weak=m is not None and m<40
    count=x['remains'] if r else x['overdue']
    tags=[]
    why=[]
    if count:
        tags.append(0)
        why.append(f"有 {count} 份到期未交，作业编号 "+x['pending_now' if r else 'pending'])
    if weak:
        tags.append(3 if low else 2)
        why.append(f'掌握度 {m:.1f} 分，低于 40 分')
    if low or not x['c3']:
        tags.append(1)
        if low: why.append(f"活跃 {x['active']} 天，低于同批次的 {x['q']:g} 天参考线")
        if not x['c3']: why.append('第 4 周没有平台点击记录')
    if not tags:
        missing=not x['due'] or (r and m is None)
        tags.append(4 if missing else 5)
        why.append('前 4 周没有到期任务' if not x['due'] else '暂无有效加权成绩' if missing else f"活跃 {x['active']} 天，已提交 {x['due']} 份到期任务")
    profile='证据不足' if m is None else ('双低' if low else '仅掌握偏低') if weak else '仅投入偏低' if low else '均未偏低'
    return dict(x,tags=tags,t=tags[0],why='；'.join(why),profile=profile,n=count)

@lru_cache(maxsize=12)
def cohort(course,r):
    data=[classify(x,r) for x in read('select * from learn where course=? order by prob desc,sid',course)]
    return data,{k:[median(x[k+str(i)] for x in data) for i in range(4)] for k in 'cs'}

@app.route('/',methods=['GET','POST'])
def login():
    if request.method=='POST':
        role=request.form['role']
        if role=='teacher':
            if request.form['pin']!=pin: return render_template('main.html',error='教师口令不正确'),403
            session.clear()
            session['role']=role
            return redirect('/teacher')
        sid=request.form['sid'].strip()
        if not sid.isascii() or not sid.isdigit() or len(sid)>10 or not read('select sid from learn where sid=?',sid):
            return render_template('main.html',error='未找到第 4 周在读的学生编号'),400
        session.clear()
        session.update(role='student',sid=int(sid))
        return redirect('/student')
    return render_template('main.html')

@app.post('/logout')
def logout():
    session.clear()
    return redirect('/')

def guard(role):
    if session.get('role')!=role: abort(403)

@app.get('/export')
def export():
    guard('teacher')
    return send_file(ROOT/'behavior_features.csv',as_attachment=True)

@lru_cache
def cases():
    data=read('select * from learn order by course,sid')
    rng=random.Random(42)
    rng.shuffle(data)
    groups=[[] for _ in paths]
    for x in data:
        a=classify(x,True)
        if len(groups[a['t']])<2: groups[a['t']].append(a)
        if all(len(v)==2 for v in groups): break
    result=[(x,rng.randrange(2)) for arr in groups for x in arr]
    rng.shuffle(result)
    return result

@app.route('/teacher',methods=['GET','POST'])
@app.route('/student',methods=['GET','POST'])
def home():
    teacher=request.path=='/teacher'
    guard('teacher' if teacher else 'student')
    a=request.args
    if not teacher and 'sid' in a: abort(403)
    choices=courses if teacher else [x['course'] for x in read('select course from learn where sid=? order by course',session['sid'])]
    course=a.get('course',choices[0])
    if course not in choices: abort(403)
    section=a.get('view','overview' if teacher else 'report')
    if section not in (['overview','warnings','review','report','model','data','judge'] if teacher else ['report']): abort(403)
    r=section=='review' or (section=='report' and a.get('r')=='1')
    data,med=cohort(course,r)
    ctx=dict(teacher=teacher,course=course,courses=choices,view=section,r=r,resources=resources,med=med)
    if section=='report':
        sid=a.get('sid',type=int) if teacher else session['sid']
        x=next((x for x in data if x['sid']==sid),None)
        if not x: abort(404)
        ids=paths[x['t']]
        if request.method=='POST':
            if teacher: abort(403)
            step=int(request.form['step']) if request.form['step'] in ('1','2','3') else abort(400)
            answers=[request.form[f'f{i}'].strip() for i in range(3)]
            done='done' in request.form
            if done and not all(answers): abort(400,'请填完三项后再标记完成')
            state("insert or replace into progress values(?,?,?,?,?,case when ? then datetime('now','localtime') end)",course,sid,int(r),step,json.dumps(answers),done)
            flash('已保存第 '+str(step)+' 步')
            return redirect(request.full_path+'#path')
        saved={i:(json.loads(ans),done) for i,ans,done in state('select step,answers,done from progress where course=? and sid=? and r=?',course,sid,int(r))}
        ctx.update(x=x,ids=ids,saved=saved,done=sum(bool(v[1]) for v in saved.values()),label=(types if teacher else friendly)[x['t']])
    elif section=='judge':
        j=a.get('j',0,type=int)
        if not 0<=j<len(cases()): abort(404)
        x,flip=cases()[j]
        if request.method=='POST':
            values=[request.form[str(i)] for i in range(6)]
            if not all(v in ['0','1'] for v in values): abort(400)
            for i in range(2): state('insert or replace into ratings values(?,?,?,?,?)',j,i^flip,*map(int,values[i*3:i*3+3]))
            return redirect('/teacher?view=judge&j='+str((j+1)%len(cases())))
        summary=state('select arm,count(*),round(avg(fit)*100,1),round(avg(sequence)*100,1),round(avg(reason)*100,1) from ratings group by arm')
        ctx.update(j=j,total=len(cases()),plans=[(paths[x['t']],x['why']),([4,13,3],'按计划完成任务并检查提交。')][::-1 if flip else 1],summary=summary,case=x)
    elif section in ['overview','warnings','review']:
        warn=[x for x in data if x['rule'] or x['alert']]
        source=data if r else warn
        dist=Counter(x['profile'] if r else types[x['t']] for x in source)
        key=a.get('q','').strip()
        mode=a.get('mode','')
        rows=[x for x in source if key in str(x['sid']) and (not a.get('kind') or a['kind']==(x['profile'] if r else types[x['t']])) and (not mode or mode=='规则' and x['rule'] or mode=='模型' and x['alert'] or mode=='共同' and x['alert'] and x['rule'])]
        size=6 if section=='overview' else 15
        pages=max(1,(len(rows)+size-1)//size)
        page=max(1,min(a.get('p',1,type=int),pages))
        ctx.update(rows=rows[(page-1)*size:page*size],page=page,pages=pages,num=len(rows),dist=dict(dist),weekly=[sum(x['c'+str(i)]>0 for x in data) for i in range(4)],stats=[len(data),len(warn),sum(x['overdue']>0 for x in data),sum(not x['c3'] for x in data)])
    return render_template('main.html',types=types,info=info if teacher else None,**ctx)

pinfile=ROOT/'教师口令.txt'
if not pinfile.exists(): pinfile.write_text(secrets.token_hex(4),encoding='utf8')
pin=pinfile.read_text(encoding='utf8').strip()
if not pin: raise ValueError('教师口令不能为空')
if __name__=='__main__':
    from werkzeug.serving import make_server
    with make_server('127.0.0.1',5086,app,threaded=True) as server:
        if '--open' in __import__('sys').argv:
            import webbrowser
            webbrowser.open('http://127.0.0.1:5086/')
        server.serve_forever()

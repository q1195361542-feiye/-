from pathlib import Path
import os, sqlite3, json
import duckdb
import numpy as np
from sklearn.model_selection import GroupShuffleSplit, GroupKFold, cross_val_predict
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import precision_recall_curve, confusion_matrix, accuracy_score, precision_score, recall_score, f1_score
os.chdir(Path(__file__).parent)
db=duckdb.connect()
sql=db.execute
sql("set threads=3")
sql("set memory_limit='2GB'")
checks=[]
for name in 'courses studentInfo studentRegistration assessments studentAssessment studentVle vle'.split():
    sql(f"create table {name} as select * from read_csv('raw/{name}.csv',nullstr=['?',''],sample_size=-1)")
    cols=[x[0] for x in sql('select * from '+name+' limit 0').description]
    a=sql('select count(*),'+','.join(f'count(*)-count("{k}")' for k in cols)+' from '+name).fetchone()
    dup=sql(f'select count(*) from (select distinct * from {name})').fetchone()[0]
    checks.append([name,a[0],a[0]-dup,sum(a[1:])])
    print(checks[-1],flush=True)
sql("""create table base as select code_module,code_presentation,id_student sid,final_result
from studentInfo join studentRegistration using(code_module,code_presentation,id_student)
where date_registration<=27 and (date_unregistration is null or date_unregistration>27)""")
sql("""create table events as select code_module,code_presentation,id_student sid,date d,activity_type,sum(sum_click)::int clicks
from studentVle join vle using(code_module,code_presentation,id_site)
where date between 0 and 27 group by all""")
sql("""create table tasks as select b.*,a.id_assessment aid,a.date deadline,weight,assessment_type kind,
date_submitted sub,score,coalesce(is_banked,0) bank
from base b left join assessments a on b.code_module=a.code_module and b.code_presentation=a.code_presentation and a.date between 0 and 27
left join studentAssessment s on s.id_assessment=a.id_assessment and s.id_student=b.sid""")
weeks=','.join(f'coalesce(sum(clicks) filter(where d//7={i}),0)::int c{i}, count(distinct d) filter(where d//7={i}) a{i}' for i in range(4))
submits=','.join(f'count(*) filter(where sub between {7*i} and {7*i+6} and bank=0) s{i}' for i in range(4))
sql(f"""create table features as with visits as (
select code_module,code_presentation,sid,count(distinct d) active,coalesce(sum(clicks),0)::int clicks,{weeks}
from base left join events using(code_module,code_presentation,sid) group by all),
hw as (select code_module,code_presentation,sid,final_result,
count(aid) filter(where bank=0) due,count(*) filter(where sub<=deadline and bank=0) timely,
count(aid) filter(where bank=0 and (sub is null or sub>27)) overdue,
count(aid) filter(where bank=0 and sub is null) remains,
sum(score*weight) filter(where bank=0 and weight>0)/nullif(sum(weight) filter(where bank=0 and weight>0 and score is not null),0) mastery,
avg(score) filter(where bank=0 and kind='CMA') quiz,
string_agg(aid::varchar||'（第'||deadline::varchar||'天）','、' order by deadline) filter(where bank=0 and (sub is null or sub>27)) pending,
string_agg(aid::varchar||'（第'||deadline::varchar||'天）','、' order by deadline) filter(where bank=0 and sub is null) pending_now,
{submits} from tasks group by all)
select code_module||' · '||code_presentation course, sid,active,clicks,c0,c1,c2,c3,s0,s1,s2,s3,due,timely,overdue,
timely/nullif(due,0) rate, (due=0)::int missing,
quantile_cont(active,0.25) over(partition by code_module,code_presentation) q,
remains,mastery,quiz,pending,pending_now, final_result in ('Fail','Withdrawn') risk,a0,a1,a2,a3
from hw join visits using(code_module,code_presentation,sid) order by course,sid""")
df=sql('select * from features order by course,sid').df()
assert not df.duplicated(['course','sid']).any()
names=['active','clicks','c3','due','timely','rate','overdue','missing']
X=df[names].fillna(0)
y=df.risk.astype(int)
g=df.sid
train,test=next(GroupShuffleSplit(n_splits=1,test_size=.2,random_state=42).split(X,y,g))
assert not set(g.iloc[train])&set(g.iloc[test])
model=make_pipeline(StandardScaler(),LogisticRegression(max_iter=1000))
folds=GroupKFold(5).split(X.iloc[train],y.iloc[train],g.iloc[train])
p=cross_val_predict(model,X.iloc[train],y.iloc[train],cv=folds,method='predict_proba')[:,1]
pr,re,t=precision_recall_curve(y.iloc[train],p)
cut=float(t[np.argmax((2*pr*re/(pr+re+1e-15))[:-1])])
model.fit(X.iloc[train],y.iloc[train])
df['prob']=model.predict_proba(X)[:,1]
df['rule']=((df.c3==0)|(df.overdue>0)).astype(int)
df['alert']=(df.prob>=cut).astype(int)
metrics=[]
for method,col in [('规则','rule'),('逻辑回归','alert')]:
    truth,pred=y.iloc[test],df[col].iloc[test]
    metrics.append([method,*[round(fn(truth,pred)*100,2) for fn in (accuracy_score,precision_score,recall_score,f1_score)],*confusion_matrix(truth,pred).ravel().tolist()])
print(len(df),cut,metrics)
out=sqlite3.connect('study.new')
def save(frame,name):
    frame.to_sql(name,out,if_exists='replace',index=False)
save(df.drop(columns='risk'),'learn')
out.execute('create unique index student on learn(sid,course)')
out.execute('create index batch on learn(course,prob desc)')
bands=sql("select risk,round(avg(a0),2),round(avg(a1),2),round(avg(a2),2),round(avg(a3),2),round(avg(clicks),1),round(avg(rate)*100,1) from features group by risk order by risk").fetchall()
activities=sql("""with agg as (select final_result in ('Fail','Withdrawn') r,activity_type,sum(clicks) c from events join base using(code_module,code_presentation,sid) group by all)
select activity_type,round(100*sum(c) filter(where not r)/(select sum(c) from agg where not r),2),round(100*sum(c) filter(where r)/(select sum(c) from agg where r),2) from agg group by activity_type order by 2 desc""").fetchall()
missing=sql('select count(*) from studentRegistration where date_registration is null').fetchone()[0]
info=dict(checks=checks,missing=missing,train=len(train),test=len(test),cut=cut,metrics=metrics,bands=bands,activities=activities,coef=model[-1].coef_[0].round(3).tolist())
out.execute('create table if not exists result(data text)')
out.execute('delete from result')
out.execute('insert into result values (?)',[json.dumps(info,ensure_ascii=False)])
out.commit()
out.close()
df.drop(columns=['risk','pending','pending_now']).to_csv('behavior_features.csv',index=False,encoding='utf-8-sig')
os.replace('study.new','study.db')

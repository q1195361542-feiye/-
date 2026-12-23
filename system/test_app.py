import pytest
import app as a
@pytest.fixture
def client(tmp_path,monkeypatch):
    monkeypatch.setitem(a.app.config,'STATE',tmp_path/'test.db')
    c=a.app.test_client()
    c.post('/',data=dict(role='student',sid='11391'))
    return c

@pytest.mark.parametrize('url',['/teacher','/export','/student?sid=104476','/student?course=unknown'])
def test_scope(client,url):
    assert client.get(url).status_code==403

def test_save(client):
    data=dict(step=1,f0='阅读',f1='完成',f2='复习',done=1)
    assert client.post('/student',data=data).status_code==302
    assert '已完成 1 / 3' in client.get('/student').text
    assert '已完成 0 / 3' in client.get('/student?r=1').text
    client.post('/',data=dict(role='teacher',pin=a.pin))
    assert '已完成 1 / 3' in client.get('/teacher?view=report&sid=11391').text

def test_hidden(client):
    html=client.get('/student').text
    assert all(k not in html for k in ('风险概率','结课结果','预警排名','模型','104476'))

def test_review():
    x=a.read('select * from learn where overdue>remains limit 1')[0]
    assert a.classify(x,False)['n']>a.classify(x,True)['n']

def test_judge(client):
    client.post('/',data=dict(role='teacher',pin=a.pin))
    for i in range(12):
        response=client.post('/teacher?view=judge&j='+str(i),data={str(k):'1' for k in range(6)},follow_redirects=True)
    assert '100.0' in response.text and '个性化' in response.text

def test_profiles():
    assert {x['t'] for x,_ in a.cases()}==set(range(6))
    x=a.read('select * from learn where clicks=0 limit 1')[0]
    assert 1 in a.classify(x,False)['tags']
    assert a.classify(dict(x,mastery=40),True)['profile'] not in ('双低','仅掌握偏低')

def test_coverage():
    assert len(a.courses)==22
    assert a.info['train']+a.info['test']==a.read('select count(*) n from learn')[0]['n']

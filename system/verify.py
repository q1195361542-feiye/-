import app,tempfile,subprocess,threading
from pathlib import Path
from werkzeug.serving import make_server
with tempfile.TemporaryDirectory() as tmp, make_server('127.0.0.1',5087,app.app) as server:
    app.app.config['STATE']=Path(tmp)/'tmp.db'
    threading.Thread(target=server.serve_forever,daemon=True).start()
    try:
        subprocess.run(['node','-'],input=r"""const {chromium}=require('playwright'),fs=require('fs')
;(async()=>{
const b=await chromium.launch({executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'})
try{
const t=await b.newPage({viewport:{width:1360,height:950}}),s=await b.newPage(),errors=[]
for(const p of [t,s]){p.setDefaultTimeout(3000);p.on('pageerror',e=>errors.push(e.message));await p.goto('http://127.0.0.1:5087/')}
await t.fill('[name=pin]',fs.readFileSync('system/教师口令.txt','utf8'))
await t.click('button[value=teacher]')
await t.waitForSelector('canvas')
await t.screenshot({path:'system/教师端.png',fullPage:true})
await t.click('text=预警名单')
await t.fill('[name=q]','11391')
await t.click('text=筛选')
await t.click('text=查看报告')
await s.fill('[name=sid]','11391')
await s.click('button[value=student]')
await s.waitForSelector('canvas')
await s.screenshot({path:'system/学生端.png',fullPage:true})
for(let i=0;i<3;i++)await s.locator('textarea').nth(i).fill('复习'+i)
await s.locator('[name=done]').first().check()
await s.click('text=保存第 1 步')
await s.waitForSelector('text=已完成 1 / 3')
await t.reload()
await t.waitForSelector('text=已完成 1 / 3')
if(errors.length)throw Error(errors.join());console.log('sync passed')
}finally{await b.close()}
})()""",encoding='utf8',check=True)
    finally:
        server.shutdown()

"""Run from the project root. No repository address or password in this file."""
import os, subprocess, sys, time, json
from pathlib import Path
from datetime import datetime

ROOT=Path(__file__).resolve().parent
ENV=dict(os.environ,GIT_TERMINAL_PROMPT="0",GCM_INTERACTIVE="Never")
def git(*args):
    cmd=["git","-C",str(ROOT),*args]
    proc=subprocess.run(cmd,env=ENV,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=90)
    if proc.returncode:
        raise RuntimeError("Git 操作失败："+args[0]+"，请在终端核对仓库、权限和提交状态")
    return proc.stdout.decode("utf-8").rstrip("\n")

def allowed(name):
    p=Path(name)
    if name in (".gitignore","sync_project.py","README.md"):return True
    if p.parts[0] not in {"demo","system"}:return False
    if name in {"demo/check.png","demo/check2.png"}:return False
    if any(x.startswith(".") or x in {"raw","__pycache__","node_modules","venv","data","dist","build"} for x in p.parts):return False
    if p.suffix.lower() not in {".py",".js",".css",".html",".cmd",".md",".svg",".png",".jpg",".ts",".vue",".sql"} and p.name!="requirements.txt":return False
    return not any(word in p.name.lower() for word in ("password","secret","private","token","credential","口令","密码","密钥"))

def changes():
    names=git("ls-files","-z","--modified","--others","--exclude-standard","--","system","demo",".gitignore","README.md","sync_project.py")
    result={}
    for name in names.split("\0"):
        if not name or not allowed(name):continue
        p=ROOT/name
        if p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(ROOT):
            st=p.stat()
            result[name]=(st.st_mtime_ns,st.st_size)
    return result

def check():
    if git("branch","--show-current")!="master":raise RuntimeError("当前分支已变化，暂停同步")
    if git("diff","--cached","--name-only") or git("ls-files","-u"):raise RuntimeError("存在手动暂存或冲突，暂停同步")
    if any((ROOT/".git"/p).exists() for p in ("MERGE_HEAD","rebase-merge","rebase-apply","CHERRY_PICK_HEAD","REVERT_HEAD","index.lock")):raise RuntimeError("Git 正在处理其他操作")
    config=json.loads((ROOT/".git"/"sync-target.json").read_text(encoding="utf-8-sig"))
    remote=config["remote"]
    if git("remote","get-url","--push","--all",remote)!=config["url"]:raise RuntimeError("目标仓库已变化，暂停同步")
    ref="refs/heads/"+config["branch"]
    git("check-ref-format",ref)
    return remote,ref

def cycle():
    remote,ref=check()
    files=changes()
    if files:
        time.sleep(8)
        if files!=changes():return "文件仍在修改"
        check()
        git("--literal-pathspecs","add","--",*files)
        staged=git("diff","--cached","--name-only","-z").strip("\0")
        if staged:
            if not set(staged.split("\0")).issubset(files):raise RuntimeError("暂存内容变化，暂停同步")
            git("commit","-m","同步项目更新 "+datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    check()
    head=git("rev-parse","HEAD")
    last=ROOT/".git"/"sync-last"
    if last.exists() and last.read_text()==head:return "已同步 "+head[:8]
    git("push",remote,head+":"+ref)
    if git("ls-remote","--refs",remote,ref).split() != [head,ref]:raise RuntimeError("远程版本未核对成功")
    last.write_text(head)
    return "已同步 "+head[:8]

if __name__=="__main__":
    if "--preview" in sys.argv:
        print(list(changes()))
        sys.exit()
    while True:
        try:message=cycle()
        except Exception as error:
            message=str(error)
            if "--once" in sys.argv:raise
        (ROOT/".git"/"sync-status.txt").write_text(str(datetime.now())+" "+message,encoding="utf8")
        if "--once" in sys.argv:break
        time.sleep(60)

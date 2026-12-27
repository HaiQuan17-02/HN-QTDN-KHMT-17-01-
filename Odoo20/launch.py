"""Windows launcher for the QTDN development project. Uses existing Python only for bootstrap."""
import configparser
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(r'D:\QTDN')
SRC = Path(__file__).resolve().parent
HOME = ROOT / 'Odoo20'
WORK = ROOT.parent / 'QTDN20_runtime'
PY = WORK / 'venv' / 'Scripts' / 'python.exe'
MODS = 'nhan_su,cham_cong_tinh_luong,hr_ai_payroll_calendar,cham_cong_ai_chatbot,cc_studio'
DB = 'qtdn20'
URL = 'http://127.0.0.1:8070/cham-cong'

def check(condition, message):
    if not condition:
        raise SystemExit(message)

def run(*args, env=None):
    subprocess.run([str(x) for x in args], env=env, check=True, cwd=HOME)

def prepare():
    check((ROOT / 'odoo.conf').is_file(), 'Không thấy D:\\QTDN\\odoo.conf. Dừng cài đặt.')
    if SRC != HOME:
        if HOME.exists():
            check((HOME/'launch.py').is_file() and (HOME/'launch.py').read_bytes()==Path(__file__).read_bytes(),
                  'Dữ liệu tại D:\\QTDN\\Odoo20 đã tồn tại. Không ghi đè. Kiểm tra thư mục đó.')
            print('Dùng lại bản trong D:\\QTDN\\Odoo20.')
        else:
            print('Đưa mã nguồn vào D:\\QTDN\\Odoo20 ...',flush=True)
            stage = ROOT / ('Odoo20_copy_'+str(os.getpid()))
            shutil.copytree(SRC,stage,ignore=shutil.ignore_patterns('__pycache__','.git'))
            stage.rename(HOME)
    check((HOME/'core/odoo-bin').is_file() and (HOME/'addons/cc_studio/app.html').is_file(),'Giải nén lại đầy đủ gói QTDN.')
    with socket.socket() as s:
        if s.connect_ex(('127.0.0.1',8070))==0:
            raise SystemExit('Cổng 8070 đang được sử dụng. Nếu Nhịp 20 đã chạy, mở '+URL)
    WORK.mkdir(parents=True,exist_ok=True)
    temp=WORK/'tmp'
    temp.mkdir(exist_ok=True)
    os.environ.update(TMP=str(temp),TEMP=str(temp),UV_CACHE_DIR=str(WORK/'cache'),
        UV_PYTHON_INSTALL_DIR=str(WORK/'python'),UV_PYTHON_BIN_DIR=str(WORK/'bin'),
        UV_HTTP_TIMEOUT='180',PYTHONUTF8='1',PYTHONNOUSERSITE='1')
    for k in ('PYTHONPATH','PYTHONHOME','VIRTUAL_ENV','ODOO_RC'):
        os.environ.pop(k,None)
    marker=WORK/'dependencies.txt'
    lock=(HOME/'windows.lock').read_text()
    if not PY.exists() or not marker.is_file() or marker.read_text()!=lock:
        print('Chuẩn bị Python 3.12 và thư viện trên ổ D. Lần đầu cần Internet.',flush=True)
        tools=WORK/'tools'
        uv=next(tools.rglob('uv.exe'),None)
        if not uv:
            run(sys.executable,'-m','pip','install','--disable-pip-version-check','--no-cache-dir','--only-binary=:all:','--target',tools,'uv==0.13.15')
            uv=next(tools.rglob('uv.exe'),None)
        check(uv,'Không tìm thấy uv.exe sau khi cài.')
        if not PY.exists():
            run(uv,'venv','--python','3.12',WORK/'venv')
        run(uv,'pip','install','--python',PY,'-r',HOME/'windows.lock')
        run(PY,'-X','utf8','core/odoo-bin','--version')
        marker.write_text(lock)

def db_env():
    config=configparser.ConfigParser(interpolation=None)
    config.read(ROOT/'odoo.conf',encoding='utf-8-sig')
    opt=config['options']
    check(opt.get('db_host') in ('localhost','127.0.0.1') and opt.get('db_name')=='qtdn' and opt.get('db_user')=='odoo',
          'Cần cấu hình QTDN gốc tại localhost, tài khoản odoo và database qtdn.')
    check(opt.get('db_password'),'Thiếu mật khẩu PostgreSQL trong cấu hình gốc.')
    return dict(os.environ,PGUSER=opt['db_user'],PGHOST='127.0.0.1',PGPORT=opt.get('db_port','5432'),PGPASSWORD=opt['db_password'],PGDATABASE=DB)

def open_when_ready():
    for _ in range(90):
        try:
            with urllib.request.urlopen('http://127.0.0.1:8070/web/login',timeout=3) as r:
                if r.status==200:
                    webbrowser.open(URL)
                    return
        except OSError:
            time.sleep(1)

def main():
    prepare()
    env=db_env()
    cmd=[PY,'-X','utf8','core/odoo-bin','-c','odoo20.conf','-d',DB,'--db-filter=^qtdn20$',
         '--addons-path='+str(HOME/'addons')+','+str(HOME/'core/addons'),'--data-dir='+str(WORK/'data')]
    incomplete=WORK/'initializing-qtdn20'
    probe=[PY,'-X','utf8',HOME/'verify_db.py']
    if incomplete.is_file():
        probe.append('--own-install')
    state=subprocess.check_output(probe,env=env,cwd=HOME,text=True).strip()
    check(state in ['fresh','ready','retry'],'qtdn20 đã có dữ liệu của hệ thống khác. Dừng để bảo toàn dữ liệu.')
    if state!='ready':
        incomplete.touch()
        print('Khởi tạo qtdn20. Không cập nhật database qtdn.',flush=True)
        run(*cmd,'-i',MODS,'--load-language=vi_VN','--stop-after-init','--no-http',env=env)
        run(PY,'-X','utf8',HOME/'verify_db.py','--require-ready',env=env)
    incomplete.unlink(missing_ok=True)
    run(*cmd, '-u', 'nhan_su,cham_cong_tinh_luong,cc_studio',
        '--stop-after-init', '--no-http', env=env)
    print('Nhịp 20 • '+URL+' • Giữ cửa sổ mở, Ctrl+C để dừng.',flush=True)
    threading.Thread(target=open_when_ready,daemon=True).start()
    run(*cmd,env=env)

if __name__=='__main__':
    try:
        main()
    except KeyboardInterrupt:
        print('Đã yêu cầu dừng.')
    except subprocess.CalledProcessError as e:
        sys.exit('Không hoàn tất. Xem thông báo lỗi ở phía trên. Mã '+str(e.returncode))

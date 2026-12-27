"""Read-only guard. Never initializes or updates the old database."""
import sys
import psycopg2

def status():
    with psycopg2.connect(dbname='postgres',connect_timeout=8) as db:
        with db.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_database WHERE datname='qtdn20'")
            if not cur.fetchone():
                return 'fresh'
    with psycopg2.connect(dbname='qtdn20',connect_timeout=8) as db:
        with db.cursor() as cur:
            cur.execute("SELECT to_regclass('public.ir_module_module')")
            if not cur.fetchone()[0]:
                cur.execute("SELECT count(*) FROM pg_tables WHERE schemaname='public'")
                return 'blocked' if cur.fetchone()[0] else 'retry'
            cur.execute("SELECT name,latest_version FROM ir_module_module WHERE state='installed'")
            versions=dict(cur.fetchall())
            if not (versions.get('base') or '').startswith('20.0.'):
                return 'blocked'
            if all(n in versions for n in ('nhan_su','cham_cong_tinh_luong','hr_ai_payroll_calendar','cham_cong_ai_chatbot','cc_studio')):
                return 'ready'
            return 'retry' if '--own-install' in sys.argv else 'blocked'
if __name__=='__main__':
    result=status()
    if '--require-ready' in sys.argv and result!='ready':
        sys.exit('Database chưa có đủ năm mô-đun. Xem nhật ký khởi tạo.')
    print(result)

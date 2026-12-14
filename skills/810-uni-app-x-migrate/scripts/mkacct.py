#!/usr/bin/env python3
"""建 H5 对照验证用的临时账号：全权限、user_type=100、is_master=1。已在则不重复建。

密码随机生成，只写进 E2E_WORK/<账号>.pw（权限 600），不打印。用完跑 cleanup_db.py 按确切 id 删。
两个账号各登一个版本（同一账号在两版同时登录会互踢）：迁移版 X 用 x8-e2e-root，基线 B 用 x8-e2e-rootb。

权限必须是 msc_perm 的全部 id：克隆别的 E2E 账号的权限行只拿到子集，内页接口会 403 然后被踢回登录页，
整轮量取的数据全部作废。
"""
import os, secrets, subprocess, time

WORK = os.environ.get('E2E_WORK', 'e2e-work')
HERE = os.path.dirname(os.path.abspath(__file__))
ACCTS = [('990000100', 'x8-e2e-root'), ('990000101', 'x8-e2e-rootb')]
MARK = 'x8e2e'          # 与 allow.json 里的 marker 一致
PERM_SRC = '990000200'   # 既有的全权限 E2E 管理员


def q(sql, *flag):
    r = subprocess.run([f'{HERE}/sql.sh', *flag, '-e', sql], capture_output=True, text=True)
    return (r.stdout.strip() or r.stderr.strip())


for uid, uname in ACCTS:
    if not q(f"select count(*) from msc_user where id = {uid} or username = '{uname}'", '-N') in ('0', ''):
        print(uname, '已存在，不重复建')
        continue
    pw = 'X8' + secrets.token_urlsafe(9) + '!a'
    h = subprocess.run(['htpasswd', '-bnBC', '10', '', pw], capture_output=True, text=True).stdout.strip().split(':')[-1]
    assert h.startswith('$2y$')
    now = time.strftime('%Y-%m-%d %H:%M:%S')
    sql = (f"insert into msc_user (id, saas_id, user_type, mch_id, group_id, is_master, username, password, real_name, nick_name, mobile, email, wx_id, gender, "
           f"area_code, id_type, id_info, user_icon, user_grade, auth_flag, remark, last_passwd_date, last_logon_type, logon_count, create_date, modify_date, state) values "
           f"({uid}, 0, 100, 0, 0, 1, '{uname}', '{h}', '临时root(界面验证)', '临时root', '', '', '', -1, NULL, NULL, '', '', 0, NULL, '{MARK} H5 对照验证临时账号', "
           f"'{now}', 0, 0, '{now}', '{now}', 1)")
    print(uname, '用户行:', q(sql) or 'ok')
    # user_config 是 JSON 列、不能为空串：先克隆既有的全权限 E2E 管理员那一行，再把权限换成全部 perm id
    print(uname, '权限行:', q(f"insert into msc_user_perm (id, saas_id, user_perm, user_config, create_date, modify_date, state) "
                             f"select {uid}, 0, user_perm, user_config, '{now}', '{now}', 1 from msc_user_perm where id = {PERM_SRC}") or 'ok')
    print(uname, '全量权限:', q(f"SET SESSION group_concat_max_len=1000000; update msc_user_perm set user_perm=(select group_concat(id) from msc_perm) where id = {uid}") or 'ok')
    p = os.path.join(WORK, uname + '.pw')
    os.makedirs(WORK, exist_ok=True)
    open(p, 'w').write(pw)
    os.chmod(p, 0o600)
ids = ', '.join(i for i, _ in ACCTS)
print(q(f"select group_concat(concat(id, ':', username, ':', user_type, ':', is_master, ':', state) order by id) from msc_user where id in ({ids})", '-N'))
print('权限行(id:权限串长度):', q(f"select group_concat(concat(id, ':', length(user_perm))) from msc_user_perm where id in ({ids})", '-N'))

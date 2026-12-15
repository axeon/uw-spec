#!/usr/bin/env python3
"""收尾：按确切 id 与确切用户名删除本次验证建的临时账号（先核对、再删、再复核）。其它表只读。

dev 是共享环境：删除只认" id + 用户名"都对得上的行，不做模糊匹配删除；登录日志、操作日志、数据历史不删。
"""
import os, subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = [('990000100', 'x8-e2e-root'), ('990000101', 'x8-e2e-rootb'),
        ('990000110', 'x8-e2e-ops'), ('990000111', 'x8-e2e-opsb')]
USER = [('990000601', 'x8e2eusera'), ('990000602', 'x8e2euserb')]      # 用户管理场景建的账号（mkusers 才有）
ALL = ROOT + USER
ids = ', '.join(i for i, _ in ALL)
names = ', '.join(repr(u) for _, u in ALL)


def q(sql):
    r = subprocess.run([f'{HERE}/sql.sh', '-N', '-e', sql], capture_output=True, text=True)
    return (r.stdout.strip() or r.stderr.strip())


print('删前 msc_user:', q(f"select ifnull(group_concat(concat(id, ':', username, ':', state) order by id), '无') from msc_user where id in ({ids})"))
print('删前 msc_user_perm:', q(f"select ifnull(group_concat(id), '无') from msc_user_perm where id in ({ids})"))
print('删前 msc_oauth_info 引用数:', q(f"select count(*) from msc_oauth_info where user_id in ({ids})"))
print('删前 部门表 x8e2e 残留:', q("select count(*) from msc_user_group where group_name like 'x8e2e%'"))

print('删权限行:', q(f"delete from msc_user_perm where id in ({ids})") or 'ok')
where = ' or '.join(f"(id = {i} and username = '{u}')" for i, u in ROOT)
where_u = ' or '.join(f"(id = {i} and username = '{u}')" for i, u in USER)
for label, w in (('临时 root 账号', where), ('用户管理验证账号', where_u)):
    print('删', label, ':', q(f"delete from msc_user where {w}") or 'ok')

left = q(f"select count(*) from msc_user where id in ({ids}) or username in ({names})") + q(f"select count(*) from msc_user_perm where id in ({ids})") + \
    q("select count(*) from msc_user where username like 'x8e2e%' or real_name like 'x8e2e%'")
print('复核 残留合计:', left, '(0 为干净)')

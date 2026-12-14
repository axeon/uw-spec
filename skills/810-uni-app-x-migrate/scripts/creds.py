#!/usr/bin/env python3
"""取 dev 库凭据，写进 E2E_WORK 下的 db.env / dbhost / dbuser（权限 600）。用法: creds.py <库名>

凭据来源是 nacos 里 uw-ops-center 配置的第一个 conn-pool；登录 nacos 的账号密码取自 IDE 的 workspace.xml
（环境变量 IDEA_WORKSPACE，默认 <work-uw>/.idea/workspace.xml）。脚本不打印任何凭据，用完必须删掉这三个文件。
"""
import http.client, json, os, re, sys, urllib.parse

WORK = os.environ.get('E2E_WORK', 'e2e-work')
WS = os.environ.get('IDEA_WORKSPACE') or os.path.join(os.path.dirname(os.path.abspath(__file__)), '../../../../../.idea/workspace.xml')
x = open(WS, encoding='utf8').read()


def env(k):
    return re.search(r'name="%s" value="([^"]*)"' % k, x).group(1)


host = re.sub(r'^https?://', '', env('NACOS_SERVER')).rstrip('/')
c = http.client.HTTPConnection(host, timeout=15)
c.request('POST', '/nacos/v3/auth/user/login', urllib.parse.urlencode({'username': env('NACOS_USERNAME'), 'password': env('NACOS_PASSWORD')}).encode(),
          {'Content-Type': 'application/x-www-form-urlencoded'})
tok = json.loads(c.getresponse().read())['accessToken']
c.request('GET', '/nacos/v3/admin/cs/config?dataId=uw-ops-center&groupName=DEFAULT_GROUP&namespaceId=dev&accessToken=' + urllib.parse.quote(tok))
content = json.loads(c.getresponse().read())['data']['content']
blk = content[content.index('conn-pool'):]
url = re.search(r'url:\s*(\S+)', blk).group(1)
user = re.search(r'username:\s*(\S+)', blk).group(1)
pw = re.search(r'password:\s*(\S+)', blk).group(1).strip('"\'')
os.makedirs(WORK, exist_ok=True)
f = os.path.join(WORK, 'db.env')
open(f, 'w').write('export MYSQL_PWD=%s\n' % pw)
os.chmod(f, 0o600)
open(os.path.join(WORK, 'dbhost'), 'w').write(url.split('//')[1].split('/')[0])
open(os.path.join(WORK, 'dbuser'), 'w').write(user)
print('ok')

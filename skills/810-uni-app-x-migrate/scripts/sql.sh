#!/bin/bash
# 执行一条 SQL: sql.sh [mysql 参数] -e "<SQL>"，库默认 uw_auth（E2E_DB 可改）。密码经 MYSQL_PWD 环境变量传入，不出现在命令行与日志里。
# 依赖 E2E_WORK 下的 db.env（export MYSQL_PWD=...）、dbhost、dbuser，由 creds.py 生成，用完必须删。
W="${E2E_WORK:-e2e-work}"
. "$W/db.env"
exec /usr/local/mysql/bin/mysql -h "$(cut -d: -f1 "$W/dbhost")" -P "$(cut -d: -f2 "$W/dbhost")" -u "$(cat "$W/dbuser")" --default-character-set=utf8mb4 "${E2E_DB:-uw_auth}" "$@"

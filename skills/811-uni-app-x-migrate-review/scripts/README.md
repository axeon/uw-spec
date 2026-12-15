# uw 各前端的 H5 对照验证（dev 环境）

通用工具（`serve.py`、`h5check.py`）在 `810-uni-app-x-migrate/scripts/`，见那边的 README；
本目录只放 uw 专属的部分：dev 库上的临时账号、取库凭据、安全闸白名单样例、各工程的页面清单。别的项目用不了这里的东西。

| 文件 | 作用 |
|---|---|
| `creds.py <库名>` | 从 nacos 取库凭据，写进 `$E2E_WORK/db.env`、`dbhost`、`dbuser`（权限 600），不打印 |
| `sql.sh` | 执行一条 SQL（密码经环境变量传入），默认库 `uw_auth` |
| `mkacct.py` | 建两个全权限临时账号（迁移版与基线各登一个，同账号两版同时登录会互踢） |
| `cleanup_db.py` | 收尾：按确切 id 与确切用户名删除本次建的临时账号，删前删后都核对 |
| `allow.example.json` | 安全闸白名单样例，拷到 `$E2E_WORK/allow.json` |
| `examples/pages.<工程>.json` | 各工程的页面清单（路径数组） |

建号需要 `htpasswd` 与 `/usr/local/mysql/bin/mysql`。

## 工程与账号预设

| 工程 | 页面清单 | `E2E_ROLE` | 登录 |
|---|---|---|---|
| root-uni | `examples/pages.root-uni.json` | `root`（默认） | 账号 `x8-e2e-root` / `x8-e2e-rootb`，id 990000100 / 990000101，user_type=100 |
| ops-uni | `examples/pages.ops-uni.json` | `ops` | 账号 `x8-e2e-ops` / `x8-e2e-opsb`，id 990000110 / 990000111，user_type=110 |
| guest-uni | `examples/pages.guest-uni.json` | — | 不登录（`E2E_NOLOGIN=1`），只比对公开页面 |

新增一个工程：在 `mkacct.py` 的 `PRESETS` 加一行（id 用 990000xxx 段里没占用的）、`cleanup_db.py` 加同样的两个账号、
`examples/` 下加页面清单。

## 流程

```bash
cd <uw-spec>/skills/811-uni-app-x-migrate-review/scripts
export E2E_WORK=/tmp/e2e-work          # 临时目录即可；放凭据、结果、日志
mkdir -p $E2E_WORK && cp allow.example.json $E2E_WORK/allow.json
```

1. **发行两版**：改动版 `cli publish web --project <工程>`（HBuilderX cli）；基线用 main 的 H5 产物
   （`git worktree add <临时目录> main`，在里面 `pnpm install --frozen-lockfile && pnpm build:h5`）。
2. **建临时账号**：`python3 creds.py uw_auth && python3 mkacct.py`（ops 工程加 `E2E_ROLE=ops`）。
   guest-uni 不建号。密码文件默认在 `$E2E_WORK/<账号>.pw`，多个工程各用各的工作目录时要把 `.pw` 拷过去，
   或者用 `XPWFILE`/`BPWFILE` 指定。
3. **起服务**：两版各一个后台进程
   `E2E_WORK=$E2E_WORK python3 <810>/scripts/serve.py <产物目录> <端口>`。
4. **跑与比对**：命令见 `<810>/scripts/README.md`。三个工程并行时端口与工作目录分开用：

   | 工程 | X 端口 | B 端口 | 工作目录 |
   |---|---|---|---|
   | root-uni | 18742 | 18743 | `$E2E_WORK/root-work` |
   | ops-uni | 18744 | 18745 | `$E2E_WORK/ops-work` |
   | guest-uni | 18746 | 18747 | `$E2E_WORK/guest-work` |
5. **收尾**（必须做完）：`python3 cleanup_db.py`；删 `$E2E_WORK` 下的 `db.env`、`dbhost`、`dbuser`、`*.pw`；
   按端口停服务（`lsof -ti tcp:<端口> -sTCP:LISTEN`）；确认没有残留的无头 Chrome；`git worktree remove` 基线工作树。

临时目录别放 `/tmp`：机器重启会被清空，基线产物、口令文件、串行脚本一起丢，一切重来。

## 账号与安全

- **临时账号的权限必须是 `msc_perm` 的全部 id。** 克隆别的 E2E 账号的权限行只拿到子集，内页接口会 403 然后被踢回登录页，
  整轮量取的数据全部作废。`mkacct.py` 只在 `FULL_PERM` 的预设里把权限改写成全量（ops 账号按设计就是全部权限，`user_perm` 为 NULL）。
- dev 是共享环境：写请求过安全闸、测试数据带标记、删除只按确切 id；登录日志、操作日志、数据历史不删。
- 凭据只写文件、不打印、不进日志，用完即删。登录会在 dev 的登录日志、操作日志里留下临时账号的记录。
- 机器重启后到 dev 的 VPN 会断：`scutil --nc status xili-dev` 看，`scutil --nc start xili-dev` 连；
  起不来就在 WireGuard 应用里手动连，不要在没有 dev 的情况下下"一致"的结论。

# H5 对照验证脚本

迁移版（X）与基线（B，uni-app 的 main 构建）用同一套操作各跑一遍，比对结果。只依赖 Python 3 标准库和无头 Chrome；
拼图与像素比对另需 Pillow；建号需要 `htpasswd` 与 `/usr/local/mysql/bin/mysql`。

迁移或改完代码后**不要再现写脚本**，按下面的流程走。详细的经验教训见 `../SKILL.md`"验证教训"与
`../references/root-uni-pilot-261213.md` 第 7～9 节。

## 流程

```bash
cd <uw-spec>/skills/810-uni-app-x-migrate/scripts
export E2E_WORK=/tmp/e2e-work          # 工作目录：结果、日志、缓存、凭据，不放进仓库
export XORIGIN=http://127.0.0.1:18742 BORIGIN=http://127.0.0.1:18743
mkdir -p $E2E_WORK && cp allow.example.json $E2E_WORK/allow.json
```

1. **发行两版**：迁移版 `cli publish web --project <工程>`；基线用 main 的 H5 产物。
2. **建临时账号**（两个账号各登一个版本，同账号两版同时登录会互踢）：
   `python3 creds.py uw_auth && python3 mkacct.py`。用完必须 `python3 cleanup_db.py` 并删掉
   `$E2E_WORK` 下的 `db.env`、`dbhost`、`dbuser`、`*.pw`。
3. **起两个本地服务**（各一个后台进程）：
   `python3 serve.py <迁移版产物目录> 18742`、`python3 serve.py <基线产物目录> 18743`。
4. **跑与比对**（`<side>` 写 `XB` 时两版并行，端口与缓存目录互不相干）：

   | 目的 | 命令 |
   |---|---|
   | 首屏像素 | `h5check.py shots pages.json XB` → `shotcmp pages.json` |
   | 首屏每个文字块的位置/尺寸/字号/字重 | `h5check.py geo pages.json XB` → `geocmp pages.json` |
   | 文字溢出 | `h5check.py ovf pages.json XB` → `ovfcmp pages.json` |
   | 点每个可点元素后的请求/路由/新文本/报错 | `h5check.py sweep pages.json 0 35 XB` → `sweepcmp` |
   | 脚本化场景（登录、改密、增改删、下拉刷新、日期选择…） | `h5check.py pair steps.json <tag>` |
   | 查某个元素为什么位置不一样 | `h5check.py chain <页面路径> "<文字>"` |
   | 改完只测受影响的页 | `h5check.py recheck pages.json 15` |
   | 静态查外边距折叠差异 | `h5check.py mbmt <工程目录>` |

   每条量取命令都加 `--mobile` 再跑一遍：第三方组件按 UA 分手机/电脑布局，下拉刷新按是否触摸设备初始化。
5. **收尾**：`cleanup_db.py`、删凭据、按端口停两个服务（`lsof -ti tcp:18742 -sTCP:LISTEN`）。

`pair` 打印的差异比例只作参考：渐变底与图标的渲染噪声就有 2～3%，以看左右对照图为准。

页面清单是路径数组（见 `examples/pages.root-uni.json`）。结果都在 `$E2E_WORK/out/`：比对命令退出码 0 表示一致。

## 步骤文件（scenario / pair）

对象数组，按顺序执行：

| 键 | 含义 |
|---|---|
| `nav` / `wait` | 打开页面（不带 `#`）、等几秒（默认 5） |
| `pretouch` | `true` 时在导航**之前**开启触摸模拟，框架才按触摸设备初始化下拉刷新 |
| `js` / `args` | 页面里执行的 JS 函数体，可 `return`，结果原样打印 |
| `name` / `max` | 打印标签、截断长度（默认 1500） |
| `shot` | 截图名（不带 `.jpg`） |
| `touch` / `drag` | `[x, y0, y1]` 触摸滑动 / 鼠标拖动；`twait` 手势后等待秒数 |
| `{K}` / `{PW}` | 占位符：甲/乙（按版本）、该账号的密码 |

`js` 里可用的辅助函数：`__vis(e)` 可见、`__leafs()` 可见叶子元素、`__lines()` 页面文本行、
`__ct(文本或正则)` 按文字点击、`__find(key)` 按扫描得到的 key 取元素。

## 安全闸

`serve.py` 只放行只读请求与登录接口。会改数据的请求必须满足 `allow.json` 之一才转发，否则页面收到
`{"state":"error","code":403,"msg":"E2E安全闸: ..."}`（记在 `$E2E_WORK/gate.log`）：

- `paths`：`"METHOD path"` 的正则；
- `marker`：请求里带这个标记（如 `x8e2e`）——只用来建测试数据，建成功后返回里的 id 自动记进 `ids`；
- `ids`：删除/启停类请求显式带的那个 id 在列表里。

dev 是共享环境：测试数据一律带标记、删除只按确切 id；日志类记录不删。

## 账号

`mkacct.py` 建两个全权限临时账号（id 与用户名写死在脚本里），密码随机生成只写文件。**权限必须是 `msc_perm`
的全部 id**——克隆别的 E2E 账号的权限行只有子集，内页接口 403 后被踢回登录页，整轮数据作废。
`cleanup_db.py` 只删" id + 用户名"都对得上的行及其权限行，删前删后都核对并打印。

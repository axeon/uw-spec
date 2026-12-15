# H5 对照验证工具（通用）

两个通用工具，只依赖 Python 3 标准库和无头 Chrome（拼图与像素比对另需 Pillow），不含任何工程、账号、地址信息，
全部靠环境变量与参数传入。uw 各工程的账号、凭据、页面清单和完整流程在 811-uni-app-x-migrate-review。

| 文件 | 作用 |
|---|---|
| `serve.py` | 本地静态服务 + 接口同源转发 + E2E 安全闸 |
| `h5check.py` | 无头 Chrome 量取与比对：首屏像素、文字块几何、溢出、全页面点击扫描、脚本化场景 |

待比对的两个版本记作 X（改动版）与 B（基线），各起一个服务、各一个浏览器进程，调试端口与缓存目录互不相干，可以并行。

## 环境变量

| 变量 | 含义 |
|---|---|
| `XORIGIN` / `BORIGIN` | 必填，两版本的地址，如 `http://127.0.0.1:18742`（`serve.py` 起的本地服务） |
| `XUSER` / `BUSER`、`XPWFILE` / `BPWFILE` | 两版各自登录用的账号与密码文件（默认 `x8-e2e-<角色>`、`<E2E_WORK>/<账号>.pw`） |
| `E2E_NOLOGIN=1` | 不登录，只比对公开页面 |
| `E2E_WORK` | 工作目录（结果、缓存、日志、凭据），默认 `./e2e-work` |
| `E2E_TIMEOUT` | 单个浏览器进程的总超时秒数，默认 1800，到点直接退出 |
| `E2E_API_PREFIX` | 接口路径前缀，默认 `/uw-`（`serve.py` 的安全闸按它识别接口请求） |
| `E2E_GATEWAY` | `serve.py` 转发的目标网关地址 |
| `E2E_READY` | 登录后"首页已就绪"的文本正则 |
| `CHROME` | Chrome 可执行文件路径 |

登录只支持一种形态：在登录页的两个 `input` 里填账号密码再点登录按钮。别的登录形态需要另写 `scenario` 步骤。

## `serve.py`

```bash
E2E_WORK=<工作目录> python3 serve.py <静态产物目录> <端口>
```

页面按 `location.host` 取接口地址，所以本地服务把接口请求原样转给网关（同源，无 CORS）。

**安全闸**：默认只放行只读请求与登录接口。会改数据的请求必须命中工作目录下的 `allow.json` 才转发，否则页面收到
`{"state":"error","code":403,"msg":"E2E安全闸: ..."}`（记在 `gate.log`）。每次请求都重新读 `allow.json`，改它不用重启服务。

| 键 | 含义 |
|---|---|
| `paths` | `"METHOD path"`（含查询串）的正则，整行匹配即放行 |
| `marker` | 请求里带这个标记才放行（只用来建测试数据）；建成功后返回里的 id 自动记进 `ids` |
| `ids` | 删除/启停类请求显式带的 id 在列表里才放行 |

## `h5check.py`

| 目的 | 命令 |
|---|---|
| 首屏像素 | `shots pages.json XB` → `shotcmp pages.json` |
| 首屏每个文字块的位置/宽高/字号/字重 | `geo pages.json XB` → `geocmp pages.json` |
| 文字溢出 | `ovf pages.json XB` → `ovfcmp pages.json` |
| 点每个可点元素后的请求/路由/新文本/报错 | `sweep pages.json 0 35 XB` → `sweepcmp` |
| 脚本化场景（登录、改密、增改删、下拉刷新、日期选择…） | `pair steps.json <tag>` |
| 查某个元素为什么位置不一样 | `chain <页面路径> "<文字>"` |
| 位置不同的文字块按"哪一级容器的什么属性不同"归类 | `why pages.json 3,8,12`（修布局差异先看这个；先截图确认谁对谁错） |
| 改完只测受影响的页 | `recheck pages.json 15` |
| 静态查外边距折叠差异 | `mbmt <工程目录>` |

- `<side>` 写 `XB` 时两版并行。`pages.json` 是页面路径数组；`geo`/`why`/`sweep`/`recheck` 可只跑指定页。
- 每条量取命令都加 `--mobile` 再跑一遍：第三方组件按 UA 分手机/电脑布局，下拉刷新按是否触摸设备初始化。
- 结果都在 `$E2E_WORK/out/`，比对命令退出码 0 表示一致。`pair` 打印的差异比例只作参考（渐变底与图标的渲染噪声就有 2～3%），以看左右对照图为准。
- 同时跑第二个 `scenario`/`why`/`chain` 会互相覆盖 `out/log/scenario-<版>.log`，要并行就用不同的 `E2E_WORK`。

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

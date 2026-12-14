# root-uni 试点实录（2026-12-13，HBuilderX 5.39.2026120809）

把 vite cli 形态的 uni-app 工程**原地**迁成 uni-app x（没有走"新建工程再搬代码"）。本文只记实测成立的做法；评估里的三条猜测被推翻的，见末尾。

## 1. 工程形态（原地迁，保留 git 历史）

- `git mv src/* ./`，自有 `.vue` 改 `.uvue`（App.uvue、pages、packages、components），import 路径里的 `.vue` 同步改。
- `manifest.json` 加 `"uni-app-x": {}` 节点，删掉 app-plus 与不支持的小程序节点；`web.router` 仍是 `hash`。`index.html` 换 uni-app x 标准模板（`<div id="app">` + `<script type="module" src="/main">`），开闭标签不匹配会报 `parse5 eof-in-tag`。
- 路径修正：`@/*` 由 `src/*` 变 `./*`（tsconfig paths、vite alias、easycom、`@source`、`.vscode`、脚本里的相对路径）。
- **工程级 `vite.config.ts` 可以保留，但会整体覆盖 HBuilderX 自带配置**：必须自己挂 uni 插件（ESM 下要 `uniModule.default()`，直接当函数调用报 `uni is not a function`）并声明 `@` 别名。业务插件（tailwind、version-mark 等）照常可挂。
- HBuilderX 编译时的工作目录不在工程下：vite 插件里要用 `process.cwd()` 的地方都改成基于 `__dirname`；取 git 短号用 `execSync('git rev-parse --short HEAD', {cwd: __dirname})`。
- 依赖必须扁平安装：`pnpm-workspace.yaml` 加 `nodeLinker: hoisted`（`.npmrc` 的 `node-linker` 在 pnpm 11 不生效），否则 pinia→vue-demi、vue-i18n→@intlify/shared 解析失败。
- 删掉 `@dcloudio/uni-*`、`vite-plugin-uni` 等全部 uni-app 编译依赖；`vue-tsc`：加 `declare module '*.uvue'`，exclude 掉 `uni_modules`/`vite.config.ts`。

## 2. 代码适配（量很小）

- 页面生命周期（onLoad/onShow/onPullDownRefresh…）全局可用，删掉 33 个文件的 `import {...} from '@dcloudio/uni-app'`。
- **条件编译平台名必须改**：`H5`→`WEB`、`APP-PLUS`→`APP`。`#ifdef H5` 在 uni-app x 下**静默不生效**（症状：首页"连接服务器超时"，因为网关地址取了默认分支）。
- uv-ui（选项式 API、`.vue`）**原样**放进 `uni_modules/uv-ui/`（index.js + index.scss + components + libs），`main.ts` 里 `app.use(uvUi)`，easycom 指 `@/uni_modules/uv-ui/components/$1/$1.vue`，Web 与微信小程序都能编译渲染，模板不用改。
- `main.ts` 里 `document.documentElement.classList.add('tw-root')`（`#ifdef WEB`）：uni-app x 的 Web 端把 tailwind 主题变量挂到 `page,.tw-root` 上，不挂取不到颜色。

## 3. 布局重置（最大的工作量在排查，不在修改）

uni-app x 给所有 `uni-view` 注入 `display:flex; flex-direction:column; flex-shrink:0; flex-grow:0; flex-basis:auto; align-items:stretch`。页面样式和 tailwind 原子类能压过它，后果是：

- **没写方向的 `display:flex` 变成纵向**。处理：模板里 `class="flex …"` 且无 `flex-row/col` 的补 `flex-row`（root-uni 192 处）；样式里无方向的 `display:flex` 后补 `flex-direction: row;`（含 uv-ui 的 3 个文件；uv-ui 的 `@include flex` mixin 默认 row，无需动）。
- 其它影响靠登录后逐页对照 + 动态检测收口，见下节。

### 内页对照后补的三类（首轮机械补方向漏掉的）

用临时 root 账号登录后逐页对照（3 个 tab 页 + 33 个分包页），横排变竖排还剩三种写法：

- `class="flex flex-wrap …"`、`class="flex-1 flex items-start …"`、`class="flex items-center flex-wrap …"`：类名里含独立的 `flex` 但没有 `flex-row/col`。判定要按**类名 token**（`'flex' in class.split()`），不能只匹配 `class="flex ` 前缀（root-uni 补了 8 + 10 处）。
- 没有 `display` 的 `<view>` 里直接并排多个 `<text>`（如 `<view class="stat-grid__value"><text>4</text><text>/</text><text>1</text></view>`）：在 uni-app 里靠行内排布，到 x 变成纵向。给该 view 加 `display:flex; flex-direction:row;`（要居中再加 `justify-content:center`）。
- `text-align:center` + 单个 `<text>` 子元素的空状态块：加 `display:flex; flex-direction:row; justify-content:center`。

**动态检测比静态扫准**：静态扫出 367 处"同父多个 text"，绝大多数父级本来就是 flex 行。登录后在每页跑一段脚本，只报"计算样式为 column 且直接子元素里有两个以上 text 的 view"和"text-align:center 的 view 里唯一 text 没居中"，root-uni 全部页面只剩有意为之的几处。

**对照结果**：修正后 36 个页面的落地路由与基线全部一致，接口失败情况一致（同一处 404、同一个 JS 报错）；页头有亚像素级抗锯齿差异，肉眼相同。echarts 在 x 下正常出图。

## 4. tailwind（weapp-tailwindcss 4.12 + tailwind 4.3）

- 样式入口从 `main.ts` 引入（放 `App.uvue` 的 `<style>` 里，小程序端 postcss-import 报错）。
- `@import "weapp-tailwindcss/index.css";`
- 必须显式 `@source "../pages/**/*.uvue"` 等（HBuilderX 编译工作目录不在工程下，自动探测扫不到）。

## 5. 编译与发行

- `cli open` → `cli publish web|mp-weixin --project <工程目录名>`。**需要 DCloud 登录，且 `manifest.json` 的 appid 必须归属当前账号**（Web 也一样）。本机 5.39 没有 `cli appid apply`（5.41+ 才有），appid 只能在 HBuilderX 界面 manifest 可视化页"重新获取"并 Cmd+S。
- 首次编译 sass 会提示装 compile-dart-sass 插件，HBuilderX 自动装好后重试即可。
- 5.39 下 Web/小程序按 VDOM 模式编译（日志"5.39（uni-app x）VDOM模式"）。
- 产物：`unpackage/dist/build/web`、`unpackage/dist/build/mp-weixin`；Dockerfile 与 CI 的取用路径要跟着改。
- **CI**：HBuilderX 有 Linux CLI 包（官方只在 Ubuntu 上测过；dev runner 是 Debian 12、未装）。job 内 `cli open` → `cli user login --username --password` → `cli project open --path` → `cli publish web`；market 插件（sass）要手工解压进 `plugins/<插件id>`。runner 并行 job 共享 HOME，job 内不要 `cli app quit`。root-uni 的 workflow 已按此改写，**未在 runner 上跑过**。

## 6. 验证手段

**登录态逐页截图（已验证可用）**：headless Chrome 加 `--remote-debugging-port`，用纯标准库的 websocket 客户端走 CDP（`Page.navigate` → 等 5 秒 → `Page.captureScreenshot`，同时收 `Network.responseReceived` ≥400、`Runtime.exceptionThrown`）。要点：

- 页面按 `location.host` 取网关地址，本地起的服务要**同源转发** `/uw-*/` 到网关（python `SimpleHTTPRequestHandler` + `urllib` 转发即可），不用管 CORS 和 storage 里的 isDebug。
- 登录直接在真实登录页填两个 `input`（原生 value setter + `input` 事件）再点登录按钮；账号已有会话时服务端返回"是否强制登录"，弹窗确认按钮用"可见的叶子节点且文本为 确定/确认"来找（uni-app x 的弹窗 DOM 里没有 `uni-modal` 标签，按标签名找不到）。
- 同一 URL 改 hash 不会触发重载，脚本里别对同一地址连续导航两次。
- 36 个页面一轮约 6 分钟，命令超时要给够。
- 基线用 `git archive` + `npx uni build` 时，编译器版本与线上不同，**有差异时再拿线上已部署版本做第三方对照**（root-uni 的日期范围控件显示就属于这种：x 显示完整时间，与 `type="datetimerange"` 一致）。
- 临时账号：dev `uw_auth` 库 `msc_user` 插一行（user_type=100、is_master=1、saas_id=0、state=1，密码用 `htpasswd -bnBC 10` 生成 bcrypt），`msc_user_perm` 写全部 perm id；id 用 990000100，用完按 id 删。登录会在 dev 的登录日志、操作日志里留下该账号的记录。



无 node Playwright、无微信开发者工具时：无头 Chrome `--headless=new --window-size=414,900 --timeout=9000 --virtual-time-budget=6000 --screenshot=<png> <url>`（不加 `--timeout` 会挂住，外层再套 `timeout 60`）；基线用 `git archive main` 导出后 `npx uni build`（临时目录要 `git init`，版本标记插件要 git）。两个产物各起一个静态服务，同一 URL 截图对照。

## 7. 全功能验证（261214 补，首屏之外）

只用截图看首屏会漏掉一整类问题（退出确认框在 x 上根本不显示，文本比对也发现不了，因为隐藏的遮罩实例文本常驻在 DOM 里）。做法是四件事：

1. **全页面点击扫描**：登录后逐页加载 → 枚举页面内所有可见可点元素 → 逐个点，每点一次记录"新增请求及返回的 state/code/条数、落地路由、新增可见文本、JS 报错、一张截图" → 把可见输入框填上带标记的值（如 `x8e2e`）再点 搜索/确定/新增/保存/提交 类按钮。迁移版和基线各跑一遍，按页比对，**比对的是请求序列与返回，不是像素**（文本差异多来自实时数据漂移）。
2. **安全闸**：本地转发服务里拦写请求。默认只放行只读请求和登录相关接口；写请求要么路径在白名单、要么请求体带测试标记、要么删除/启停类请求的显式 id 全在自建数据清单里，被拦的返回 `{"state":"error","code":403}`。两版跑同一套闸。dev 是共享环境，这一步不能省。
3. **逐页像素 + 几何比对**：两版各截 36 页首屏做像素差；再对每页所有可见文字块量 位置/宽高/字号/字重，按文本对齐比对。几何比对不受数据漂移影响，是找出布局差异最有效的一招（输入框白底、内层字号被重置、表格格宽、长值不换行都是它找出来的，截图目视都没看出来）。另加一个"文字横向溢出"检测（文字右缘超出父容器或 `scrollWidth>clientWidth`），两版比"只在一边溢出"的文本。
4. **脚本化场景左右对照**：有前后步骤的流程（登录、退出、改密、部门与用户的增改禁删、下拉刷新、日期范围选择）写成步骤文件（导航 / 执行 JS / 触摸手势 / 等待 / 截图），同一份步骤在两版各跑一遍，拼成左迁移右基线的对照图。

**验证口径必须带手机 UA**：无头 Chrome 默认是桌面 UA。第三方组件按 UA 里有没有 `Mobile` 分支（uni-ui 的 `uni-datetime-picker` 在桌面 UA 下走 PC 弹层、手机 UA 下走底部弹层），所以"窗口宽 414 + 桌面 UA"测到的不是手机用户看到的分支。做法是启动参数加 `--user-agent=<微信内置浏览器 iPhone UA>`、导航前先开 `Emulation.setTouchEmulationEnabled`（下拉刷新是否按触摸设备初始化也取决于此）。桌面 UA、手机 UA 两个口径各比一遍。

踩到的坑：

- **下拉刷新**：页面加载后才开触摸模拟，框架已按"鼠标设备"初始化，手势不会触发刷新（两版一样，是测试方法问题）。触摸模拟必须在导航前开启；判定是否触发看列表接口有没有重新请求。
- **`uni.showModal` 在 5.39 的 Web 运行时是坏的**（最小工程同样复现）：`.uni-modal-mask` 没有 `position:fixed`，居中、横排、文字居中又被布局重置压掉，弹窗贴在页面左上角、按钮点不到。工程内用 CSS 补几条声明修掉；每个页面常驻一个隐藏的遮罩实例，隐藏态要 `pointer-events:none`。升级 HBuilderX 后用最小工程确认正常即可删。
- **`index.html` 里写的 `<style>` 不会进运行时文档**（发行后 head 里没有）。全局覆盖样式要从 `main.ts` 以 `// #ifdef WEB` 引一个独立 CSS。
- 改了构建后复用同一个浏览器缓存目录会看到旧结果，先删缓存目录再看。
- "连接服务器超时，点击屏幕重试"是 uni 框架在**页面组件加载失败**时渲染的 `<div class="uni-async-error">` 占位块（两版框架都有），不是工程代码，控制台与网络面板都没有报错，资源也全都加载成功。重试必须点这个块本身（点 `body` 无效，之后整轮都卡在这里）；点两次不好就整页重载。出现时先查有没有**泄漏的无头 Chrome**：登录失败时进程没被关掉会越积越多（一次积到 96 个），之后每次加载都失败。
- 两个浏览器脚本不要同时用同一个调试端口和缓存目录（会互相截到对方的页面）。
- 临时脚本别叫 `inspect.py` 这类标准库名（放在工作目录里会顶掉标准库）。

## 8. 运行时差异清单（Web 端，uni-app x HBuilderX 5.39 vs uni-app）

逐项实测出来的差异与处理方式，迁移其它 `-uni` 工程时按这张表逐条核对。

| 差异 | 现象 | 处理 |
|---|---|---|
| `uni.showModal` 缺定位样式 | 弹窗贴左上角 | `styles/uni-web-fix.css` 补声明 |
| `uni-input` 默认白底 | 输入框落在灰底上多一块白框 | 同上，`background-color: transparent` |
| 全局字体栈 | x 是 `-apple-system, HelveticaNeue`，uni-app 是 `"PingFang SC"`，英文数字字形不同 | 同上，`body` 字体栈写回 |
| `uni-view`/`uni-text` 写死 `font-size:16px`、`text-align:left` | 没写自己字号的内层 view/text 丢掉外层字号 | 同上，恢复 `inherit`。选择器用 `uni-app:not(#\#)×4 uni-page-body uni-view`，优先级刚好压过运行时那条（4,0,2）、又低于带作用域属性的类选择器（4,1,0） |
| `uni-view` 默认 `flex-shrink:0`、`min-width:0` | 横排里"标签 + 可换行长值"的行，长值溢出不换行；`w-[..]` 标签格不收缩 | **只能按处修**：值单元格加 `flex-shrink:1` / `shrink`，需要时加 `min-w-[min-content]`。试过全局恢复 `flex-shrink:1`，会在竖排容器里把内容压扁（格高 62→22），不可行 |
| view 默认 `flex-direction:column` | 只写了 `display:flex` 的地方横排变竖排 | 补 `flex-direction:row`（自有样式与 tailwind 类 机械补；第三方组件在页面里用 `:deep()` 补） |
| 外边距不折叠 | 相邻的 `mb-[..]` 与 `mt-[..]` 不再折叠而是叠加（`mb-[20rpx]` + `mt-[24rpx]`：13px 变 24px）；只在块级容器里出现，flex 容器本就不折叠 | 容器加类 `display:block`（如 `msc/live` 的 `.form-rows`），或给末项 `margin-bottom:0`。先用 `h5check.py mbmt <工程>` 扫出所有"mb 行后紧跟 mt 块"的位置，别靠几何比对碰运气（首屏以下的量不到） |
| `box-sizing:border-box` | uni-ui 日期弹层内容宽度按含内边距算，比 uni-app 窄 | 未处理（两版都可用，x 的更规范） |
| tailwind `font-bold`/`font-semibold`/`font-medium` 生效 | **基线在 H5 上粗体变量没生效（标题不是粗体）**：tailwind 4 的字重类最终取值是 `var(--font-weight-*)`，这组变量挂在 `page` 选择器上，H5 里匹配不到；x 的运行时能匹配到，字重就生效了 | **Web 端改回不粗**（用户 261214 决定：与线上保持一致）：`styles/uni-web-fix.css` 里给这三个类写 `font-weight:400`，选择器比 tailwind 那条多一个 `:not(#\#)`；小程序端不受影响。自有样式里写死的 `font-weight:600` 两版都生效，不用动 |

第三方组件里只写了 `display:flex` 没写方向的地方，用运行时检测找：遍历样式表里 `display` 含 flex 且同块没写 `flex-direction` 的规则，取其选择器在 DOM 里匹配到的元素，计算值是 `column`、且有 ≥2 个可见子元素分行排列的，就是候选。

## 被实测推翻的评估结论

| 评估里写的 | 实测 |
|---|---|
| vite.config 的业务插件不再可挂 | 可挂，但要自己挂 uni 插件与别名 |
| uv-ui / uview-plus 必须换组件库 | uv-ui 源码原样可用（Web、微信小程序） |
| 必须新建工程再搬代码 | 可原地迁，git 历史连续 |

验证覆盖（261214，H5）：36 页首屏（桌面 UA 与手机 UA 两个口径的像素 + 几何比对）、两轮全页面点击扫描、登录/退出/改密、部门与用户的增改禁删、下拉刷新、日期范围选择、语言与主题切换。**未覆盖**：微信小程序运行、CI、滑块/旋转/点选验证码的手势、富文本（mp-html）与图片懒加载（vue3-lazy）的实际渲染、echarts 的 tooltip 交互。

## 9. 验证脚本与教训（261214）

脚本已入库：[scripts/](../scripts/README.md)（`serve.py` 同源转发 + 安全闸、`h5check.py` 量取与比对、`mkacct.py` / `cleanup_db.py` 临时账号）。**下次直接用，不要现写。**

root-uni 这轮全功能验证断断续续花了十几个小时，真正跑完一轮全量只要十几分钟。时间主要浪费在下面几件事上，下次照着避：

**效率**

- **脚本先拿 2 页在前台跑通，再放全量、再放后台。** 这轮几何比对脚本连续 6 次整轮重跑（列表推导少括号、步骤文件多嵌一层、比对脚本对结果二次解码……），每次都是 36 页 × 2 版跑完才发现。入库的脚本每个子命令都支持只跑指定页，就是为此。
- **改完只测受影响的页。** 样式改动按"哪些页用了这个类/结构"圈范围，用 `recheck` 单独复核；不要一改 CSS 就 36 页两口径整轮回归。走错方向（全局恢复 `flex-shrink`）后的整轮回归是最大的一笔浪费——拿不准的全局改法先在 2 个页面上试。
- **两版并行。** 迁移版与基线各一个本地服务、各一个浏览器进程，调试端口与缓存目录互不相干，同时跑。串行是固定等待的翻倍。
- **新脚本别叫标准库名、别用 `exec` 拼接别的脚本的源码片段**（这轮的 `dbg2.py` 靠字符串切 `tool2.py`，改一处坏一处）。入库版是单文件 + 子命令。
- 等后台任务靠通知，不轮询；脚本自带总超时（`E2E_TIMEOUT`）和每 15 秒的进度输出。

**结论是否有效（比快更重要）**

- **临时账号的权限必须是 `msc_perm` 的全部 id。** 这轮重建账号时克隆了别的 E2E 账号的权限行（只是子集），两版从第 6 页起被 403 踢回登录页，45 分钟的数据全作废。全量跑完先看每页是不是落在了登录页，再信结果。
- **比对脚本要容错**：某一页的量取结果是异常条目（页面没加载出来）时，比对脚本自己越界崩溃，又是整轮重来。入库版对异常条目单独计数、不参与比对。
- **写扫描规则先用已知命中样例校验。** 静态扫描"mb 行后紧跟 mt 块"的规则里，类名前是引号不是空白，`(^|\s)mb-` 永远匹配不上，扫出"全仓 0 处"差点当结论。规则写完先拿确定命中的文件试。
- **几何量取只量首屏（900px 以上量不到）。** 首屏以下的结构性差异靠静态扫描 + 展开态/滚动后的场景补，别把"36 页 0 差异"当成全页一致。
- **稳定的复现才算差异**：日志类页面同一条文本位置会随加载时序漂移，单独复核 2～3 次（`recheck`）再下结论。

**安全**

- dev 是共享环境：写请求过安全闸、测试数据带标记、删除只按确切 id；登录日志、操作日志、数据历史不删。凭据文件用完即删，收尾按端口停服务、确认没有残留的无头 Chrome。

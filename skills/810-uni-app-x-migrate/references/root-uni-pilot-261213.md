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

## 被实测推翻的评估结论

| 评估里写的 | 实测 |
|---|---|
| vite.config 的业务插件不再可挂 | 可挂，但要自己挂 uni 插件与别名 |
| uv-ui / uview-plus 必须换组件库 | uv-ui 源码原样可用（Web、微信小程序） |
| 必须新建工程再搬代码 | 可原地迁，git 历史连续 |

仍未验证：只看了首屏静态呈现，没有点过表单提交、弹窗、下拉刷新、上拉加载、富文本（mp-html）、图片懒加载（vue3-lazy）；微信小程序只有编译通过；验证码登录分支里的 `<img>`。

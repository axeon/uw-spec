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

**类型检查要自己接上（261215 补）**：`vue-tsc` 默认只认 `.vue`，`tsconfig.json` 的 `include` 里写了 `**/*.uvue` 也不会检查任何页面（ops-uni 66 个页面一个没查，`type-check` 照样通过）。两步接上后页面才真正进检查（root 62 / ops 66 / guest 126 个页面）：

1. `tsconfig.json` 的 `vueCompilerOptions` 加 `"extensions": [".vue", ".uvue"]`。
2. 生命周期（`onLoad`/`onShow`/`onPullDownRefresh`/`onReachBottom`…）在 x 里是编译器自动注入的全局函数，npm 上没有配套类型包；在 `types/` 下放一份声明（参考各工程的 `types/uni-app-x-lifecycle.d.ts`）。

oxlint、oxfmt 不认 `.uvue`：只传 `.uvue` 时 oxlint 退出码 1、oxfmt 退出码 2，**`lint-staged` 的匹配里不要带 `uvue`**，否则只改页面的提交会被钩子拦住。

**manifest 的平台节点名变了，读 manifest 的代码要跟着改**：`h5` 节点在 x 里叫 `web`，而编译期注入的 `process.env.VUE_APP_PLATFORM` 仍是 `h5`（HBuilderX 的 cli 把 `web` 归一成 `h5`）。root/ops/guest 的 `store/user.ts` 都按这个变量取 `manifest[platform]`，迁移后 `manifest['h5']` 是 undefined，`App.onLaunch` 在 `setAppId()` 处抛 TypeError，其后的 tabBar 文案、主题恢复、启动登录态校验全部不执行。修法：取节点前把 `h5` 对应成 `web`。同理，代码里 `=== 'h5'` 这类平台名判断在 Web 上语义不变，渠道映射表之类的要补 `web` 键以防万一。

**迁移脚本写文件必须按字节**、**微信小程序 appid 别丢**（新 manifest 的 `mp-weixin.appid` 默认是 null）、**easycom 规则别写丢捕获组**（`"uv-.*": "…/$1/$1.vue"` 是错的，应为 `"^uv-(.*)": "…/uv-$1/uv-$1.vue"`，目前靠 `autoscan` 兜住）。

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

## 6. 运行时差异清单

与工程无关的运行时差异与修法已独立成一份：[uni-x-web-diffs.md](uni-x-web-diffs.md)（先查构建产物，再看运行时默认样式）。本实录只留发现经过与工程数字。

迁移后怎么做验证、踩过哪些坑，见 811 的 `references/h5-verify-lessons-261214.md`。

## 被实测推翻的评估结论

| 评估里写的 | 实测 |
|---|---|
| vite.config 的业务插件不再可挂 | 可挂，但要自己挂 uni 插件与别名 |
| uv-ui / uview-plus 必须换组件库 | uv-ui 源码原样可用（Web、微信小程序） |
| 必须新建工程再搬代码 | 可原地迁，git 历史连续 |

验证覆盖（261214，H5）：36 页首屏（桌面 UA 与手机 UA 两个口径的像素 + 几何比对）、两轮全页面点击扫描、登录/退出/改密、部门与用户的增改禁删、下拉刷新、日期范围选择、语言与主题切换。**未覆盖**：微信小程序运行、CI、滑块/旋转/点选验证码的手势、富文本（mp-html）与图片懒加载（vue3-lazy）的实际渲染、echarts 的 tooltip 交互。

---
name: 810-uni-app-x-migrate
description: 把 uni-app（.vue / vite cli 工程）项目迁移到 uni-app x，或在 uni-app x 项目里写、改、评审代码时触发。触发词：uni-app x、uniappx、uniapp x、uvue、蒸汽模式、vapor、uts、ucss、uni-app 升级 uni-app x、-uni 项目升级。产出：迁移前评估（可行性/阻塞项/工作量）、分阶段迁移方案、按阶段改造的代码、编译通过。不触发：纯 uni-app（非 x）的日常开发（走 220-*-uni-dev）、迁移后的对照验证（走 811-uni-app-x-migrate-review）。
alwaysApply: false
author: "axeon(23231269@qq.com)"
version: "1.0.0"
---

# uni-app → uni-app x 迁移

DCloud 没有发布可下载的 Claude Code skill：官方的做法是 uni-agent（HBuilderX/HBuilderV 里的付费订阅插件，技能内置在其中，拿不出来）。能拿到的官方材料只有三样，本技能把它们收拢并按 2026-12 的最新文档校正：

| 材料 | 来源 | 存放 |
|---|---|---|
| 升级指南（14 步） | [uniapp→x 指南](https://doc.dcloud.net.cn/uni-app-x/uniapptox.html) | [references/migration-guide.md](references/migration-guide.md) |
| 平台与工具链硬约束 | uni-app x 文档（项目/工程化/蒸汽模式/web/小程序/css） | [references/constraints.md](references/constraints.md) |
| 官方 AI Rules（uts/ucss/uvue） | [gitcode dcloud/uni-app-x-ai-rules](https://gitcode.com/dcloud/uni-app-x-ai-rules) `9ec6ebb` | [references/official-rules/](references/official-rules/) |
| 评估示例（uw 五个 -uni 项目） | 本工作区实测 | [references/assessment-uw-uni-261213.md](references/assessment-uw-uni-261213.md) |
| root-uni 原地迁移实录（实测成立的配方） | 本工作区实测，HBuilderX 5.39 | [references/root-uni-pilot-261213.md](references/root-uni-pilot-261213.md) |
| Web 端运行时差异与修法（与工程无关，逐条核对） | 同上，root/ops/guest 三个工程实测 | [references/uni-x-web-diffs.md](references/uni-x-web-diffs.md) |

可装可不装的官方 MCP：`@dcloudio/uni-app-x-mcp`（只做一件事——告诉 AI 项目下有哪些 easycom 组件）。

## 0. 先定性：这不是"升版本"

uni-app x 与 uni-app 是两个框架：工程形态（HBuilderX 工程，不能 cli 创建）、布局引擎（默认 flex 纵向、样式不继承、样式隔离策略 2.0）、部分生态（plus、非 uts 原生插件、选项式、mixin）都不兼容。官方原话是"大型工程"。所以：

- 用户说"升级到 uni-app x"时，**先出评估和分阶段方案，经确认后再动代码**；不要直接改依赖版本号，也不要直接新建工程搬文件。
- 评估必须回答四件事：目标平台是否都在支持范围、工具链怎么换（本地开发 + CI）、哪些三方库/组件库要换、布局与样式要改多少量。量用脚本扫，不凭感觉。
- 现有 uni-app 工程是 `src/` + `vite.config.ts` 的 cli 形态时，迁移 = 换工程形态 + 改代码，两件事分开做、分开验收。
- **只发 Web/微信小程序的工程可以先走"原地迁移"快路**（root-uni 已走通并完成 H5 全功能验证）：不新建工程，`git mv src/* ./` + `.vue`→`.uvue` + 补方向 + 平台名改 `WEB`/`APP`，uv-ui 源码原样放 `uni_modules`。配方与未验证项见 [references/root-uni-pilot-261213.md](references/root-uni-pilot-261213.md)。要出 App 时再按 14 步补 App 向改造。
- **迁移后必须做全功能验证**：首屏截图看不出弹窗不显示、字号被重置这类问题。uw 的工程走 811-uni-app-x-migrate-review（dev 上的两版对照：逐页像素与几何比对、全页面点击扫描、带手机 UA、脚本化场景）；其它工程用本技能 `scripts/` 里的通用工具（`serve.py`、`h5check.py`）按同样的四类比对做。发现差异先对照 [references/uni-x-web-diffs.md](references/uni-x-web-diffs.md) 逐条核对（**先查构建产物那一节**：全局样式作用域、`static/` 下的 css、tailwind 小版本，这三类一错就是全站，截图上只看得出"样式有点不对"）。

## 1. 平台支持（先查，决定值不值得迁）

- uni-app x 的渲染性能优势只在 App 端（Android / iOS / 鸿蒙）。Web 和小程序没有"蒸汽模式"的渲染收益，只是跟着换框架。
- 小程序目前只支持微信、支付宝；抖音等在路线图上。快应用、百度/字节/QQ/快手/小红书/京东小程序不支持。
- 项目只发 H5 + 微信小程序时，迁移换来的是统一写法和后续可出 App，不是性能——评估里要写明。

## 2. 工具链硬约束

- **只能用 HBuilderX（5.25+ 新建项目默认即 uni-app x 蒸汽模式）**；不支持 cli 创建项目，不支持 `src/dist` 形态，源码在项目根目录。本机没装 HBuilderX 时先确认装哪个版本，再谈编译验证。
- **CI 可行**：HBuilderX cli 可在 Linux 上创建项目、运行、发行（[cli 文档](https://hx.dcloud.net.cn/cli/README)）。现有 `pnpm build:prod` 的流水线要改成 HBuilderX cli，产物从 `dist/build/h5` 变成 `unpackage/dist/build/web`。
- 工程里保留 `vite.config.ts` 时它会**整体覆盖** HBuilderX 自带配置：必须自己挂 uni 插件并声明 `@` 别名，业务插件（tailwind/weapp-tailwindcss、version-mark 等）照常可挂；`cssCodeSplit` 必须为 `false`（否则页面自有样式压不过运行时默认样式）。检查链：`vue-tsc` 要加 `vueCompilerOptions.extensions` 和一份生命周期声明才会检查 `.uvue` 页面；oxlint/oxfmt 不认 `.uvue`，`lint-staged` 匹配里不要带它。
- 版本门槛：Web 蒸汽模式 HBuilderX 5.41+；页面用 js/ts 需 5.31+（5.31 起不必把后缀改成 uts）。动手前先核当前 HBuilderX 最新版本是否已过门槛。
- 项目标识：`manifest.json` 里有 `"uni-app-x": {}` 节点；页面文件后缀 `.uvue`；`App.uvue`。

## 3. 迁移按官方 14 步走，每步独立会话、独立验收

完整步骤见 [references/migration-guide.md](references/migration-guide.md)。要点：

1. **前 4 步在 uni-app 工程里做**（flex 布局 → 文字进 `<text>` → 收敛 css → 组合式 API），每步做完先在 uni-app 下验证正常。这几步是纯改造，不换框架，风险最低。
2. **第 5 步才新建 uni-app x 工程**搬代码；之后再次适配 css（样式重置、样式隔离 2.0）、`getApp()` 改 `UniApp` 对象、去 plus、换组件库、wxs/renderjs 改 Element API。
3. 一步一个会话。给下一个会话的上下文写进 md，不靠聊天记录。
4. 官方建议迁移前先在 uni-app 下补自动化测试并跑通，迁移过程中持续跑。

写 uvue / ucss / uts 时对照 [references/official-rules/](references/official-rules/)：`ucss.md`、`uvue.md`、`conditional-compilation.md`、`api.md` 现在仍适用；`uts.md` 的强类型规则只约束 uts 插件和 VDOM 模式，蒸汽模式的 js/ts 页面不受它约束（见 constraints.md 的"官方规则已过期的条目"）。

## 4. 验证

- 每一步的验收标准：编译通过 + 受影响页面在目标端打开无样式错乱。改布局/文字层级的步骤必须逐页看，`type-check` 过了不代表页面对。
- 迁到 uni-app x 后，编译控制台的 css 告警就是待办清单（不支持的 css 会在编译期提示）。
- 新页面/改过的页面必须真实浏览器或真机实测并截图取证，不能只看编译结果。

uw 的 -uni 工程（root-uni / ops-uni / guest-uni）迁移完成后 ⚠️【强制】必须调用 811-uni-app-x-migrate-review 做两版对照，未通过前禁止声称完成。
- 新页面/改过的页面必须真实浏览器或真机实测并截图取证，不能只看编译结果。
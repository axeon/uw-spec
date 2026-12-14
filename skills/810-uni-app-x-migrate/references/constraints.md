# uni-app x 平台与工具链硬约束

整理自 uni-app x 官方文档，核对日期 2026-12-13。版本号以官方文档为准，动手前复核。

## 工程形态

- uni-app x **不支持 cli 创建项目**，只支持项目根目录组织源码；编译缓存在 `unpackage/dist/cache/.vite`，产物在 `unpackage/dist/{dev,build}/<平台>`。
- 老 uni-app 的 `src/dist` 双模式在 uni-app x 里被取消，官方给的理由：生态要测双形态、IDE 版本与 uni-app 版本解耦导致提示与实际不一致。
- 目录与 uni-app 基本一致，差别：没有 `nativeplugins`（不支持 App 原生语言插件，只支持 uts 插件）；入口 `main.ts|js|uts`；`App.uvue`；页面 `.uvue`。
- HBuilderX cli 可创建项目、运行、发行，Linux CI 可用。uni-app x 上还不支持 eslint 相关插件。

## 项目标识（manifest.json）

```json
{
  "name": "hello-uniapp x",
  "appid": "__UNI__4517034",
  "versionName": "1.0.0",
  "versionCode": "100",
  "uni-app-x": {
    "vapor": true,
    "flex-direction": "column",
    "styleIsolationVersion": "2",
    "vapor-render-target": "bytecode",
    "vapor-default-script-lang": "ts"
  }
}
```

| 配置 | 取值 | 说明 |
|---|---|---|
| `vapor` | boolean，默认 false | 是否启用蒸汽模式。Android 5.21 / iOS 5.11 / 鸿蒙 5.0 起支持 |
| `vapor-render-target` | `bytecode`（默认）/ `nativecode` | 视图层编译目标；App 平台编译 C 代码慢，字节码模式快 |
| `vapor-default-script-lang` | `ts`（默认）/ `js` / `uts` | uvue 的 script lang 默认值，5.31+ |
| `styleIsolationVersion` | `"2"` | 样式隔离策略 2.0；蒸汽模式仅支持 2.0 |

## 两种模式

| | VDOM 模式（第一代） | 蒸汽模式（vapor，2026） |
|---|---|---|
| 页面语言 | uts（强类型，编译 kotlin/swift/ets） | js / ts / uts（uts 走 uts2js） |
| 渲染 | 虚拟 DOM | 无虚拟 DOM，视图层直接编译成字节码/机器码 |
| 支持平台 | 全部 | 鸿蒙 5.0、iOS 5.11、Android 5.21、Web 5.41；小程序无蒸汽模式概念 |
| 选项式 / mixin | — | 不支持（vue 蒸汽模式的限制） |
| 条件编译标识 | — | `// #ifdef VUE3-VAPOR`（插件同时兼容两种模式时用） |

蒸汽模式下 uts 的主要用途变成写 uts 原生插件（`utssdk` 目录）。

## uts2js（仅当页面写 uts）

- web、小程序、iOS/鸿蒙非 uts 插件、Android 蒸汽模式非 uts 插件都走 uts2js。
- 编译结果与标准 js 有差异：支持 `UTSJSONObject`（parse/get/set/getAny/… 一组方法）；type 编译成 class 不擦除；部分内置 API 返回值由 `undefined` 改为 `null`（`Array.prototype.pop/shift/find/findLast/at`、`Map.prototype.get`、`WeakMap.prototype.get`、`String.prototype.at/codePointAt`）。
- 编译慢于普通 ts 编译器。新项目官方推荐直接用 ts。

## 蒸汽模式下的 Vue 兼容性

- 仅支持组合式 API；不支持选项式、`mixins`、`app.mixin()`。
- 不支持 `render()`、`h()`、返回 VNode 的 JSX/TSX。
- 不支持 `app.config.globalProperties`（改模块导入 / 组合式函数 / provide-inject）。
- 不支持 `$watch()`、`$forceUpdate()`、`v-memo`。
- 插槽内容通过 `<slot>` 渲染，不要调用 `slots.default()` 判断空或读 VNode；App 的 `useSlots()` 只能判断插槽是否存在。
- 自定义指令：App 暂不支持；Web 用函数形式的 Vapor 指令接口（无 mounted/updated 钩子对象，绑定值经 getter 读取）。
- **三方组件/插件"支持 Vue 3"不等于支持蒸汽模式**；依赖 VNode 或 Vue 实例内部结构的库要单独适配。
- npm 生态：纯 js 逻辑库（pinia、day.js 等）支持；官方称 echarts 小程序版可运行。

## Web 平台

- uni-app x Web 是 spa 单页应用；导航栏和 tabbar 是网页的一部分。
- 蒸汽模式下页面滚动是区域滚动（不再是浏览器页面滚动）。
- Web 蒸汽模式不支持 SSR。
- 内置组件 DOM 结构与非蒸汽模式不同：依赖 `uni-view`/`uni-text` 等旧标签名、组件内部节点层级、Custom Element 原型的代码要改；自动化测试和埋点的选择器要复查。
- `ref` 取内置组件得到的是 `UniElement`，不是 Vue 组件实例。
- Web 蒸汽模式不支持 `text` 的 `space`、`decode` 属性。
- `UniElement.style.setProperty()` 直接调用时不再自动换算 rpx/upx，要自己 `uni.rpx2px()`；样式表和模板 `:style` 里的 rpx 仍会转换。
- dataset 是 `UniDOMStringMap`，`setAttribute('data-x')` 与 `dataset` 不联动。
- `page` 的背景和 CSS 变量只作用于页面容器，不再应用到 `body`；挂到 body 的弹层/Teleport 用到的变量在 `App.uvue` 的 `:root` 里定义。
- 不支持 `v-memo`（编译告警后忽略）；`v-once` 生效。

## 小程序平台

- 支持微信（HBuilder 4.41+）、支付宝（5.31+）。其余小程序陆续适配，已停维的平台不再支持。
- 默认启用 `virtualHost` 和 `mergeVirtualHostAttributes`：组件外层设置的 id/style/class 与 `v-show` 生成的 hidden 会合并到组件根节点（仅单根节点组件）；父层通过 `uni.createSelectorQuery().in(this.$page).select('#xx')` 可能拿不到 NodesRef，改用 `uni.getElementById()` 或指定 `in(组件实例)`。
- `v-bind="$attrs"` 写在内置组件上时，小程序只透传 id/class/style/click。
- 父组件 `<MyButton @click>` 监听不到子组件内部的原生点击：监听原生点击用 `@tap`；要同名事件则子组件 `defineEmits(['click'])` 并显式 emit。
- 支持 Element API 统一替代 wxs/sjs；统一使用样式隔离策略 2.0。

## CSS（ucss）

App 端是 web css 的子集；Web 和小程序支持完整 css，但编译器会做 **css 重置**来拉齐 App（默认 flex 纵向等）。所以即使只发 Web/小程序，也要按子集写。

- 布局：只有 flex 和绝对定位。全平台默认 `flex-direction: column`。
- 选择器：只能用 class 选择器；class 名只能含 `A-Z a-z 0-9 _ -`。
- 样式不继承：文字必须在 `<text>` 里，文字样式（color/font-size 等）只写在 `text`/`button` 上；禁用 `inherit`/`unset`。
- 单位：px、rpx、%；`line-height` 可用 em。
- at-rules：`@font-face`、`@import`；不使用 scoped。
- css 函数：`url()`、`rgb()`、`rgba()`、`var()`、`env()`。
- `z-index` 只对同级兄弟节点生效。
- 页面级滚动：Web、小程序、App 蒸汽模式（5.12+）页面默认可滚动；App VDOM 模式默认不可滚动（要在页面一级节点放 `scroll-view`/`list-view`）。

### 样式隔离策略 2.0（HBuilderX 5.0+）

- 全局样式（`App.uvue`）影响页面；页面可以引用全局 class，同名合并，优先级 页面 > 全局。
- **组件不能引用全局 class**；页面、组件、父子组件之间互相隔离，互不影响。
- 组件根样式传递仍生效：单根节点组件，父层写的 class/style 作用到根节点。
- 用全局类覆盖组件根节点样式、且要求各端一致：在 `App.uvue` 里加 `!important`（Web/小程序按选择器权重与书写顺序决定）。
- 单独放开隔离：`defineOptions({ styleIsolation: 'isolated' | 'app' | 'app-and-page' })`。页面默认 `app`，组件默认 `isolated`；`app-and-page` 对页面无效。
- `isolated` 的页面不受 `App.uvue` 的 `page` 选择器影响，其中定义的 CSS 变量无法经该页面向下传递。
- 依赖"外部 class 改组件内部样式"、`:deep` 穿透的老写法都要改。

### 官方规则里已过期的条目

`references/official-rules/` 来自 2026-05 的仓库（仓库首页已写"推荐改用 uni-agent"），以下条目与 2026-12 的文档冲突，以文档为准：

| 官方规则原文 | 现状 |
|---|---|
| "不使用 pinia、vuex、i18n 等 uni-app x 不支持的 vue 插件" | 蒸汽模式下纯 js 逻辑库（含 pinia）支持；vue-i18n 自 HBuilderX 5.25 内置 11.4.6，App 蒸汽模式/Web/小程序可直接用官方库 |
| "uni-app x 项目使用 UTS 语言编写 script"、严格强类型 | 蒸汽模式页面默认 `ts`，弱类型 js/ts 即可；强类型规则只约束 uts 插件与 VDOM 模式 |
| "不使用 @media / @keyframes" | 官方概述称 uni-app x 相比小程序支持 css 变量、媒体查询、@keyframe 动画；用到时按具体属性的兼容性表核对 |
| "可滚动内容必须放 scroll-view/list-view" | App 蒸汽模式（5.12+）、Web、小程序页面默认可滚动 |

组件调用、事件、条件编译、api 的注意事项仍适用。任何具体 API/组件/属性的平台差异，查官方文档该条目的"兼容性"表（表头按 Web/微信/支付宝/Android/iOS/HarmonyOS 分列，按 Vapor/VDOM 分行）。

## 官方资料入口

- 概述：https://doc.dcloud.net.cn/uni-app-x/
- 升级指南：https://doc.dcloud.net.cn/uni-app-x/uniapptox.html
- 蒸汽模式：https://doc.dcloud.net.cn/uni-app-x/app-vapor.html
- 项目结构：https://doc.dcloud.net.cn/uni-app-x/project.html
- 工程化：https://doc.dcloud.net.cn/uni-app-x/worktile/index.html
- Web：https://doc.dcloud.net.cn/uni-app-x/web/index.html
- 小程序：https://doc.dcloud.net.cn/uni-app-x/mp/index.html
- CSS：https://doc.dcloud.net.cn/uni-app-x/css/index.html
- 样式隔离：https://doc.dcloud.net.cn/uni-app-x/css/common/style-isolation.html
- Vue：https://doc.dcloud.net.cn/uni-app-x/vue/index.html
- 国际化：https://doc.dcloud.net.cn/uni-app-x/i18n.html
- AI Rules 与 MCP：https://doc.dcloud.net.cn/uni-app-x/tutorial/rules_mcp.html
- uni-agent：https://doc.dcloud.net.cn/uni-app-x/ai/
- HBuilderX cli：https://hx.dcloud.net.cn/cli/README
- 示例工程：https://gitcode.com/dcloud/hello-uni-app-x
- 官方组件库 uni-ui x：https://doc.dcloud.net.cn/uni-app-x/component/uni-ui-x/index.html

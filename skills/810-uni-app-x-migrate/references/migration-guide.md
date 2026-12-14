# uni-app 升 uni-app x：官方 14 步

整理自官方指南 https://doc.dcloud.net.cn/uni-app-x/uniapptox.html（页面更新 2026-12-10）。

官方定性：大型工程，分步实施、分阶段验收；一步一个新会话，给下一步的上下文写进 md；建议先在 uni-app 下补齐自动化测试并跑通，迁移全程持续跑。

## 阶段 A：仍在 uni-app 工程里改造（第 1–4 步）

每步做完先在 uni-app 下验证正常，再进下一步。

### 1. 改造 flex 布局
全部改成 flex，不用 block 和 grid。页面原本全是 nvue 的可跳过。

### 2. 检查文字层级及样式
文字严格包在 `<text>` 里，样式不依赖从父级继承。uni-app 里借 web 文字样式继承"碰巧能用"的写法在 uni-app x 下失效。

### 3. 收敛 css 用法
- 复杂选择器改成简单的 class 写法。
- 单位只用 px、rpx、%（line-height 可用 em）。
- 不用不支持的 @rule 和 css 函数；不支持的属性/属性值换成支持的。
- App 平台暂不支持伪元素，字体图标改用 unicode 直显。
- 这一步暂不处理样式重置。

### 4. 选项式升级为 vue3 组合式
蒸汽模式不支持 vue2，也不支持 vue3 选项式。
- vuex → pinia；不再支持 mixin。
- 没有 `this`，需要时用 `getCurrentInstance()!.proxy!`。
- 通过 `getCurrentPages()` 拿 `page.$vm` 访问其他页面数据/方法的代码：组合式页面默认不对外暴露内部成员，改用 pinia、事件通信重构，不要简单替换成 `page.vm`。

## 阶段 B：构造 uni-app x 工程（第 5–7 步）

### 5. 构造 uni-app x 项目
- 新建项目，选蒸汽模式（HBuilder 5.25+ 默认）。appid 和包名可以保留，在 manifest 源码视图改回原 appid。
- manifest 结构按新规范重填；三方 sdk 的 key 在包名和签名不变时可复用，云端证书在 appid、账户不变时可复用。
- 把页面、组件、uni_modules、静态资源复制到新项目。`nativeplugins` 不带过来（只支持 uni_modules 下的 uts 插件）。
- `.vue`/`.nvue` 批量改名为 `.uvue`。HBuilder 5.31 起独立 js/ts 文件不必改后缀（5.31 以前要改成 uts）。
- `pages.json` 可直接沿用：不再支持 `plus` 节点，多了一些页面 style 和 tabbar 属性。
- `index.html`、`main.js`、`app.vue` 的内容挑着复制到新文件（网站图标、PWA 设置、全局方法等）。
- `app.uvue` 两个变化：
  - 退出方式：`onLastPageBackPress` 生命周期，自己决定连续 back 弹 toast 还是弹确认框。
  - 隐私协议：没有原生隐私弹框，自己做 uvue 页面，在 `onLaunch` 里用 `uni.getPrivacySetting` 判断后以 `dialogPage` 弹出（参考 hello uni-app x 的 `App.uvue`）。
- 先运行到 Web 和微信小程序验证。
- 推荐用 5.31+，可跳过第 14 步。

### 6. 再次适配 css
- 样式重置、样式隔离策略 2.0 这两项在 uni-app 下没有，要重新适配。
- 复查阶段 A 的遗漏；编译时控制台会提示不支持的 css。
- 暗黑模式按 uni-app x 的暗黑适配文档处理。

### 7. 适配 UniApp 对象重构
- `getApp()` 改为返回 `UniApp` 对象，Vue 实例经 `vm` 属性提供。
- 调 `App.uvue` 里的全局方法：`getApp().methodName()` → `getApp().vm?.methodName()`。
- `globalData` 仍走 `getApp().globalData`。

## 阶段 C：面向 App 的改造（第 8–14 步）

只发 Web/小程序时，8、12、13 里与 App 相关的部分可不做，但 8 的"`app-plus` 条件编译"、9 的内置组件变化仍要处理。

### 8. 改造 plus
- uni-app x 不支持 `plus.`；按官方"plus 替代"指南迁移。
- `pages.json` 里的 plus（导航栏、tabbar）改用 uni-ui x 的 `uni-nav-bar`、`uni-tab-bar` 自定义组件。
- `subNVue` 改成 `dialogPage`。
- `app-plus` 条件编译建议改成 `app`（也支持 `app-android`/`app-ios`/`app-harmony`）。

### 9. 内置组件变化
新增内置组件：`loading`、`list-view`、`waterflow`、`sticky-header`、`sticky-section`、`page-container`。

nvue → uvue 对应：
- `list`、`recycle-list` → `list-view`
- `waterfall` → `waterflow`
- `cell` → `list-item` / `flow-item`
- `barcode` → `camera`（`mode="scanCode"`）
- `refresh` → uni-ui x 的 `uni-refresh-box`

vue 页面注意：
- `v-for` 长列表：`scroll-view` → `list-view`，`v-for` 写在 `list-item` 上。
- css sticky → `sticky-header` / `sticky-section`。
- flv、rtmp/rtsp 从 `video` 移到 `live-player`。
- `canvas` 只支持微信小程序新版规范（与 W3C 拉齐）。
- `map` 只内置腾讯地图；高德用官方插件 uni-amap，百度去插件市场找。
- 不再支持 `movable-view`；在 touchmove 里用 `UniElement.style?.setProperty('transform', 'translate(...)')` 拖动。

### 10. 升级或改造前端库
- uni ui → uni-ui x（指南底部有迁移说明）。
- 其他组件库：问作者有没有 uni-app x 版本；没有就用 uni-ui x 重构。
- 内置组件够用的不必再引三方。
- 官方 uni_modules（uni-id-pages-x、uni-pay-x、uni-starter-x、升级中心等）升到支持蒸汽模式的版本。

### 11. wxs / renderjs → Element API
App 平台不再支持 wxs 和 renderjs。uni-app x 的 UNIElement API 全端统一，编译到微信/支付宝小程序时自动编译成 wxs/ajs。

### 12. mock 掉 App 原生插件的输入输出
先把非 uts 的 App 原生插件输入输出 mock 掉，验证前面几步的成果。同时检查组件库是否适配了样式隔离策略 2.0（蒸汽模式仅支持 2.0）。

### 13. 替换 App 原生插件和 uts 兼容模式组件
- uts API 插件可直接复用。
- App 原生插件要换成 uts 插件；内置 API 能替代的用内置（如内置扫码）。
- uts 组件分兼容模式和标准模式：兼容模式组件无法运行在蒸汽模式下，要用标准模式。
- 没有替代插件时用 AI 重写 uts 插件：先把 mock 的输入输出转成 `interface.uts`，再写实现。
- uni-app 的 Android 整个应用只有一个 activity，uni-app x 每个页面一个 activity，部分 uts 插件没区分这一点。
- 完成后在 iOS 和鸿蒙上验证。

### 14. 处理 uts/js/ts 差异
HBuilder 5.31 以前蒸汽模式下 uts/js/ts 都按 uts2js 编译，script 的 lang 要置空、外部文件后缀要 uts。5.31+ 可独立设置 uts/js/ts——老项目升级选 5.31+ 即可跳过本步。

## 官方给的 AI 协作经验

- 十几步每一步新起一个会话；一个会话做完会超上下文、让 AI 迷失重点。
- AI 擅长从 0 到 60；再往上要靠 review、更强的模型交叉验证、自动化测试。
- uni-app 与 uni-app x 的自动化测试用例兼容：先在 uni-app 下把用例补齐跑通，迁移时持续自动跑。

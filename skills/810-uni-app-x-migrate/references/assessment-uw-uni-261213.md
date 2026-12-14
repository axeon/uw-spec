# 迁移评估示例：uw 工作区的 -uni 项目（2026-12-13）

评估对象：`<工作区>/frontend/*-uni`。结论只代表当天核对到的文档与代码现状。

## 项目盘点

| 项目 | 状态 | 页面/组件（.vue） | 源码行数 | 当前 uni 版本 | 组件库 |
|---|---|---|---|---|---|
| guest-uni | 有代码，在发 | 126 | 105,807 | `3.0.0-5020420260813003` | uview-plus 3.x（`<u-` 49 处）、mp-html |
| ops-uni | 有代码，在发 | 66 | 41,672 | `3.0.0-5030320261023001` | `@climblee/uv-ui`（`<uv-` 266 处） |
| root-uni | 有代码，在发 | 62 | 38,481 | `3.0.0-5030320261023001` | `@climblee/uv-ui`（`<uv-` 294 处） |
| admin-uni | 空仓库（无提交） | — | — | — | — |
| saas-uni | 空仓库（无提交） | — | — | — | — |

admin-uni、saas-uni 没有任何文件，"升级"对它们等于"用 uni-app x 新建"。

三个有代码的项目共同点：

- 都是 **vite cli 工程**（`src/` + `vite.config.ts` + `package.json` 脚本），不是 HBuilderX 工程。
- 部署方式一致：CI 里 `pnpm build:prod` 出 `dist/build/h5`，打进 nginx 镜像。即**线上跑的是 H5**；guest-uni 的说明里写微信小程序是当前主要端。
- 全部页面已是 `<script setup>`，没有 `data(){}` 选项式、没有 plus/renderjs/wxs、没有 mixin/vuex——官方第 4、8（代码侧）、11、12 步的量很小。
- 本机没装 HBuilderX。

## 扫描结果（脚本正则粗扫，用于估量级，不是精确计数）

| 项 | guest-uni | ops-uni | root-uni | 对应迁移步骤 |
|---|---|---|---|---|
| `display: block/grid/inline` | 32 文件 / 91 处 | 19 / 32 | 24 / 38 | 1 flex 布局 |
| `<view>` 直接含中文（文字没进 `<text>`） | 34 文件 / 88 处 | 5 / 38 | 4 / 36 | 2 文字层级 |
| 非 class 选择器命中（tag/#id/[attr]，含误报） | 127 文件 / 907 处 | 77 / 3,493 | 64 / 2,375 | 3 收敛 css |
| tailwind 原子类使用 | 60 文件 / 256 处 | 41 / 816 | 23 / 357 | 3 收敛 css |
| `#ifdef H5` / `#ifdef MP-WEIXIN` | 15 / 9 | 10 / 3 | 10 / 3 | 条件编译核对 |
| `getCurrentPages()` | 5 文件 / 8 处 | 4 / 8 | 4 / 8 | 4 组合式跨页访问 |
| `createSelectorQuery` | 4 文件 / 6 处 | 3 / 3 | 3 / 3 | 小程序 virtualHost 影响 |
| `document.` / `window.`（Web 专属 DOM） | 4 / 10 文件 | 4 / 5 文件 | 4 / 5 文件 | 需条件编译 `#ifdef WEB` |
| vue-i18n（锁 9.1.9） | 18 文件 | 52 文件 | 49 文件 | 10 前端库 |
| mp-html | 8 文件 | 2 文件 | 2 文件 | 10 前端库 |
| echarts / qrcode / jsencrypt / vue3-lazy / vuedraggable | 各 1–5 文件 | 部分 | 部分 | 10 前端库 |
| pinia + pinia-plugin-unistorage | 3 文件 | 3 文件 | 3 文件 | 10 前端库 |

## 阻塞项

1. **工程形态要整体更换。** uni-app x 不支持 cli 创建项目、不支持 `src/dist` 形态。`vite.config.ts` 里的业务插件（weapp-tailwindcss / tailwind postcss、vite-plugin-compression、version-mark、vue-devtools）、`pnpm` 脚本体系、oxlint/oxfmt/vue-tsc 检查链都要重新落地；产物目录从 `dist/build/h5` 变成 `unpackage/dist/build/web`，Dockerfile、`.gitea/workflows/build.yml` 同步改。CI runner 要装 HBuilderX 并改用 HBuilderX cli。
2. **组件库要换。** uview-plus 3.x、`@climblee/uv-ui` 都是 uni-app 的库，不在官方列出的 uni-app x 组件库（uni-ui x、lime-UI Vapor、uView Pro X、uView Next、wot-ui-x 等）里。ops-uni/root-uni 共约 560 处 `<uv-` 标签、guest-uni 49 处 `<u-` 标签。**（261213 下午实测更正：`@climblee/uv-ui` 源码原样放进 `uni_modules/uv-ui` 即可在 uni-app x 的 Web 与微信小程序下编译渲染，root-uni 已这样做，模板未改；uview-plus 未验证。见 [root-uni-pilot-261213.md](root-uni-pilot-261213.md)。）**
3. **tailwind 用法要重做。** 三个项目大量使用原子类（ops-uni 816 处、root-uni 357 处）。uni-app x 默认 flex 纵向 + css 重置 + 仅 class 选择器，weapp-tailwindcss 这条链能否在 HBuilderX 工程里继续用未验证。
4. **布局与样式要逐页改。** 默认 flex 纵向、样式不继承、样式隔离 2.0（组件不能再引用全局 class，`:deep` 穿透失效）。只发 Web/小程序也会被 css 重置影响，页面错位要逐页看。
5. **vue-i18n 版本。** 项目锁 9.1.9；uni-app x 内置 11.4.6，`createI18n({ legacy: false })` 写法一致，但要升级并回归 119 个用到 i18n 的文件。
6. **版本门槛未核实。** Web 蒸汽模式要求 HBuilderX 5.41+；本次没能确认 5.41 是否已发布（更新日志页是前端渲染的，没取到版本列表）。三个项目的线上形态是 H5，这一条直接决定现在能不能迁。

## 值不值得迁

- 三个项目的线上形态是 **H5 + 微信小程序**，uni-app x 的渲染性能收益只在 App 端（Android/iOS/鸿蒙）。只看现在发的端，迁过去换不到性能，换来的是：统一到下一代框架、以后出 App 不用再迁一次、官方后续投入在蒸汽模式。
- 小程序侧 uni-app x 目前只支持微信、支付宝。项目 manifest 里配的百度/字节/QQ/快手/小红书/京东/快应用在迁移后不可用——要确认这些端是否真的在发。

## 建议的推进方式

1. 先确认三件事：是否要出 App；除微信外是否还发别的小程序；5.41 是否已发布。
2. 挑 **root-uni**（62 个文件，与 ops-uni 同构，量最小且无未提交改动）做试点，跑通"HBuilderX 工程 + CI 用 HBuilderX cli + 组件库替换"全链路后，再把做法复制到 ops-uni、guest-uni。guest-uni 有 2 个未提交文件，且是三个里最大、业务最重的，放最后。
3. 试点内部仍按官方顺序：先在 uni-app 工程里做第 1–4 步并逐页验证，再新建 uni-app x 工程搬代码。
4. admin-uni、saas-uni 等有业务时直接用 HBuilderX 新建 uni-app x（蒸汽模式）工程，不走迁移。

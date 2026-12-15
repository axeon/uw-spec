# uni-app x 的 Web 端运行时差异与修法（HBuilderX 5.39 vs uni-app）

与工程无关的规则都收在这一份里，迁移、改动或评审一个 `-uni` 工程时按表逐条核对。各工程的发现经过与数字见 [root-uni-pilot-261213.md](root-uni-pilot-261213.md)。

表里的 `uni-web-fix.css` 指各工程 `styles/` 下那份只对 Web 生效的全局修正样式（从 `main.ts` 以 `// #ifdef WEB` 引入）。带 `(工程名)` 的条目是在那个工程里首先发现的，规则本身对所有工程成立。 发现这些差异用的对照工具与流程见 811-uni-app-x-migrate-review。

## 一、先查构建产物

这一类一错就是全站，而截图上只表现为"样式有点不对"。改完构建要在产物 css 里核对，不要只看页面。

| 差异 | 现象 | 修法 |
|---|---|---|
| `App.uvue` 的 `<style>` 被加了作用域（guest-uni） | 写在 App.uvue 里的全局样式（组件库主题变量、基础样式、图标字体）在产物里是 `.x[data-v-…]`、`page[data-v-…]`，页面上一个都匹配不到：`<i class="iconfont">` 的图标全是空白，组件库的 `--xx-main-color` 取不到（靠回退值才看着差不多） | 全局样式一律从 `main.ts` 用 `import` 引入（`@/styles/index.scss`、组件库的 `index.scss`、图标字体样式）；`page { … }` 这类全局规则写进 tailwind 入口 css，App.uvue 不留 `<style>`。三个工程都是同一个写法，root-uni 首轮没发现是因为它的页面没用图标字体、变量又有回退值 |
| `static/` 下的 css 不参与编译（guest-uni） | `@import "@/static/font/iconfont.css"` 在 uni-app 里会被打包，x 把 `static/` 原样拷贝、不处理里面的 `@import`：产物里没有这份 `@font-face` | 要参与编译的 css 移出 `static/`（`styles/iconfont.css`），字体文件仍放 `static/`，`url()` 写相对路径。核对：产物里有 `@font-face{font-family:iconfont`，`.icon-xxx:before` 不带 `[data-v-]` |
| tailwind 4.3.3 把 `text-[32rpx]` 判成颜色（guest-uni） | 带 rpx 的任意值字号类，产物是 `color:.8125rem` 而不是 `font-size`：这些文字全部回落到继承字号，行高、换行跟着变（`h-[65rpx]`、`p-[..]` 不受影响）。4.3.2 是对的 | `tailwindcss`、`@tailwindcss/postcss` 固定 **4.3.2**（三个工程一致）。`^4.3.0` 会装到更新的小版本；装完在产物里查 `.text-_b32rpx_B{…}` 的属性名 |
| `upx` 单位不认（guest-uni） | `line-height:60upx`、`font-size:28upx` 整条被丢弃（uni-app 编译器会把 upx 当 rpx 换算）：主题卡片的文字行高 28px 变 21px | 全文换成 `rpx`：`sed -E 's/([0-9])upx\b/\1rpx/g'` |
| HTML 标签原样保留，不再编译成 uni 组件（guest-uni） | 模板里的 `div`、`p`、`h1`、`span`、`i` 在 uni-app 里被编译成 `uni-view`/`uni-text`，x 的 Web 端原样输出：`div` 按浏览器默认的 `content-box` 算，写了定宽又带边框的元素大一圈；`span`、`i` 是行内元素 | `uni-web-fix.css` 里给 `div, p, h1, h2, h3` 补 `box-sizing: border-box`。**不要**机械地把 `div` 改成 `view`：x 的 `uni-view` 默认不收缩、`uni-text` 恒为块级，改完行内文字各占一行，差异反而更多。小程序端这些标签的表现未验证 |
| Web 产物里残留原生 `rpx`（guest-uni） | 自有样式全用 `rem` 的工程，`rem2rpx: true` 会把它们转成 `rpx`；uni-app 的编译器会在 Web 端把 rpx 换算掉，x 不换，浏览器直接丢弃这些声明，组件样式全失效 | `vite.config.ts` 里 `rem2rpx: isMP`（小程序转、Web 不转），与基线 Web 产物一致 |
| 样式按页拆分时页面自有样式整体失效（guest-uni） | `cssCodeSplit: true` 的工程迁过来后，横排变竖排、按钮宽度、字号全丢：带作用域的类选择器（`.a .b .c[data-v]`）压不过运行时那条 (4,0,2) 的默认样式。weapp-tailwindcss 只在所有样式合并进一个文件时才给这些规则补 `:not(#\#)×4` | `vite.config.ts` 里 **`cssCodeSplit` 必须是 `false`** |
| weapp-tailwindcss 5.x 在 Web 端不提升优先级（guest-uni） | 升到 5.5.1 后所有 view 出 3px 黑边、uview-plus 组件没有样式：5.x 的 uni-app x 适配只对 App 端开（`enabled: isApp`），Web 端规则压不过运行时的 `border-width: medium` 等 | 留在 **weapp-tailwindcss 4.12**（三个工程一致），不要升 5.x |

## 二、运行时默认样式

| 差异 | 现象 | 修法 |
|---|---|---|
| `uni.showModal` 缺定位样式 | 弹窗贴左上角 | `styles/uni-web-fix.css` 补声明 |
| `uni-input` 默认白底 | 输入框落在灰底上多一块白框 | 同上，`background-color: transparent` |
| 全局字体栈 | x 是 `-apple-system, HelveticaNeue`，uni-app 是 `"PingFang SC"`，英文数字字形不同 | 同上，`body` 字体栈写回 |
| `uni-view`/`uni-text` 写死 `font-size:16px`、`text-align:left` | 没写自己字号的内层 view/text 丢掉外层字号 | 同上，恢复 `inherit`。选择器用 `uni-app:not(#\#)×4 uni-page-body uni-view`，优先级刚好压过运行时那条（4,0,2）、又低于带作用域属性的类选择器（4,1,0） |
| `uni-view` 默认 `flex-shrink:0`、`min-width:0` | 横排里"标签 + 可换行长值"的行，长值溢出不换行；`w-[..]` 标签格不收缩 | **只能按处修**：值单元格加 `flex-shrink:1` / `shrink`，需要时加 `min-w-[min-content]`。试过全局恢复 `flex-shrink:1`，会在竖排容器里把内容压扁（格高 62→22），不可行 |
| `uni-text` 默认 `flex-shrink:0`（261215，ops/guest 迁移时发现） | 横排容器里没写 `flex-1`/`shrink` 的文字不收缩：卡片底部"应用 / 时间"两个文字挤成一行溢出卡片、页签文字不换行。root-uni 当时是按处给值单元格加 `flex-shrink:1`，ops-uni 的页面大量只用 tailwind 原子类，按处修不过来 | `styles/uni-web-fix.css` 里全局恢复 **只对 `uni-text`**：`uni-app:not(#\#)×4 uni-page-body uni-text { flex-shrink: 1 }`（选择器比运行时那条多一级；写了 `flex-shrink-0` 类的仍由自己的类决定）。**view 不要全局恢复**（见上一行）。ops-uni 加上后桌面几何差异 327 → 197 |
| `body` 默认 8px 外边距（261215，guest-uni） | uni-app 的 Web 运行时自带 `body{margin:0}`，x 没有：整页内容往右下偏 8px | 工程的全局样式里要有 `body { margin: 0 }`（root/ops 的 `styles/base.scss` 本来就有；guest 放在 `uni-web-fix.css`） |
| `<button>` 不再是块级（261215，guest-uni / uview-plus） | uni-app 把 `<button>` 编译成块级 `uni-button`，uview-plus 普通尺寸按钮靠"块级 + 左右 auto 外边距"占满一行；x 里 uview-plus 自己的 `display:flex` 生效，按钮缩成文字宽 | `uni-web-fix.css`：`.u-button:not(#\#)×4 { margin-left: 0 !important; margin-right: 0 !important }`。**必须 `!important`**：uview-plus 给 `uni-button` 写了同优先级的 auto 外边距，而 weapp-tailwindcss 会把规则里的 `:not(#\#)` 统一改写成固定 4 个（多写不生效），两条规则先后顺序随打包不稳定 |
| `uni-text` 把子节点包进一层 `span`（261215，guest-uni） | `<text>` 里再嵌 `<text>` 或图标（原本靠行内排布并排）时，里面的子元素各占一行 | `uni-web-fix.css`：`uni-app:not(#\#)×4 uni-page-body uni-text > span:has(> uni-text, > uni-view, > uni-image) { display: flex; flex-direction: row; align-items: center }`；只含文字的 text 没有元素子节点，不受影响。uni-text 自身的 `display` 改不了（页面里写 `display: inline` 无效），要并排就让它的容器横排 |
| 输入框占位文字更深（261215，guest-uni） | uni-app 是 `gray`，x 的运行时是 `#757575` | `uni-web-fix.css`：`uni-app:not(#\#)×4 uni-page-body .uni-input-placeholder { color: gray }` |
| 运行时把 `uni-button` 的外边距重置为 0（guest-uni） | 运行时有一条 `uni-app… uni-button { margin: 0 }`，工程自有样式里给 `button` 写的左右 `auto` 外边距（用来块级撑满、或在横排容器里居中）被压掉：数字步进器的减号、加号贴到左边 | 不要去动自有样式里的 `button` 规则（它是别的场景要的）。居中的那个容器加 `justify-content: center`；uview-plus 按钮见下面 guest 专属的 `.u-button` 一段 | 
| 块级容器变成纵向 flex，行框高度变了（guest-uni） | 只含一段文字的 `view` 在 uni-app 里是块级、靠行框撑高（如 28px）；x 里它是纵向 flex 容器，文字按自身行高只有 21px，下面的内容整体上移 | 给该容器写回显式行高（量基线得到的值，如 `line-height: 50rpx`） | 
| view 默认 `flex-direction:column` | 只写了 `display:flex` 的地方横排变竖排 | 补 `flex-direction:row`（自有样式与 tailwind 类 机械补；第三方组件在页面里用 `:deep()` 补） |
| 外边距不折叠 | 相邻的 `mb-[..]` 与 `mt-[..]` 不再折叠而是叠加（`mb-[20rpx]` + `mt-[24rpx]`：13px 变 24px）；只在块级容器里出现，flex 容器本就不折叠 | 容器加类 `display:block`（如 `msc/live` 的 `.form-rows`），或给末项 `margin-bottom:0`。先用 `h5check.py mbmt <工程>` 扫出所有"mb 行后紧跟 mt 块"的位置，别靠几何比对碰运气（首屏以下的量不到） |
| `box-sizing:border-box` | uni-ui 日期弹层内容宽度按含内边距算，比 uni-app 窄 | 未处理（两版都可用，x 的更规范） |
| tailwind `font-bold`/`font-semibold`/`font-medium` 生效 | **基线在 H5 上粗体变量没生效（标题不是粗体）**：tailwind 4 的字重类最终取值是 `var(--font-weight-*)`，这组变量挂在 `page` 选择器上，H5 里匹配不到；x 的运行时能匹配到，字重就生效了 | **Web 端改回不粗**（用户 261214 决定：与线上保持一致）：`styles/uni-web-fix.css` 里给这三个类写 `font-weight:400`，选择器比 tailwind 那条多一个 `:not(#\#)`；小程序端不受影响。自有样式里写死的 `font-weight:600` 两版都生效，不用动 |

第三方组件里只写了 `display:flex` 没写方向的地方，用运行时检测找：遍历样式表里 `display` 含 flex 且同块没写 `flex-direction` 的规则，取其选择器在 DOM 里匹配到的元素，计算值是 `column`、且有 ≥2 个可见子元素分行排列的，就是候选。

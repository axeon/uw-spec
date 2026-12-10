---
name: 800-webot-dev
description: 用 uw-webot（Playwright Java 封装）开发"登录态 UI 自动化"时触发：目标系统没有接口、只能通过网页操作（登录、采集列表、界面下单、过验证码、换代理、短信码/人工介入、多账号多页签）。触发词：webot、浏览器自动化、RPA、爬取页面、界面下单、滑块/图形验证码、登录态复用、换代理。产出：站点操作类 + 业务流程 + 真实浏览器跑通的验证。
alwaysApply: false
author: "axeon(23231269@qq.com)"
version: "1.0.0"
---

# uw-webot 自动化开发

uw-webot 是登录态的 UI 自动化框架（Playwright Java 封装）：一个会话 = 一个账号的一次登录环境，独占一个线程和一个浏览器。**没有浏览器进程池、没有 Java DSL**，代码块里就是普通的 Playwright 调用。

## 1. 先定位代码

| 要找的东西 | 位置 |
|---|---|
| 框架模块 | `<工作区>/backend/uw-base/uw-webot`。先读它的 `README.md` |
| 设计依据 | 框架模块的 `docs/DESIGN-261209-webot-redesign-v2.md` |
| 可运行的示例 | `<工作区>/backend/uw-webot-test`：内置一套模拟 ERP（只有网页、没有接口）和 10 个场景，目录 `src/main/java/uw/webot/test/demo/` |
| 录制脚本转 webot | `<工作区>/backend/uw-base/uw-webot/script/codegen2webot.py`，用法见 [references/run.md](references/run.md)。选择器不想手翻时用 |

动手前读 [references/api.md](references/api.md)（API 速查）。写具体场景时对照 [references/patterns.md](references/patterns.md)：按场景组织（登录与登录态、翻页采集、下单与对账、验证码、短信码、转人工、代理切换、多页签多账号），每种写法都标了对应的示例文件，直接读示例再改。运行与排障见 [references/run.md](references/run.md)。

## 2. 开发流程

1. **摸清目标页面**（必做，不要凭猜测写选择器）：用真实浏览器打开页面，确认登录入口、登录成功的标志、目标元素、翻页方式、提交后跳到哪里。选择器优先用 `id`、`data-*`、稳定的 class；不要用会变的层级路径和文案。
2. **列要素**再写代码：账号从哪来、密码从哪来、登录态存哪、有无验证码及类型、提交类操作有哪些、事后怎么对账、哪些情况要转人工。要素不清的问题向用户确认。
3. **分两层写**：
   - 站点操作类（如示例里的 `ErpSite`）：一个目标系统一个类，收拢选择器与"登录 / 判断是否登录 / 打开某页 / 读某表"。
   - 业务流程（如示例里的 `*Scenario`）：打开会话 → 调站点操作 → 处理结局 → 关闭会话。
4. **真实跑通**：按 [references/run.md](references/run.md) 起一个最小验证（独立 main 或测试），对着真实目标系统跑，看返回的数据和证据截图。跑不通不要交付。
5. **自检清单**：会话用 try-with-resources 关闭；提交类操作走 `commit` 且有对账依据；等待都在代码块外；没有把 `Page` / `Locator` 带出代码块；凭据不写在代码里。

## 3. 硬规则

- 会话必须关闭：`try (WebotSession session = WebotManager.open(instanceKey)) { ... }`。一个会话约 340 MB。
- 代码块要短：`tab.run` / `tab.exec` 里只做一两个 Playwright 调用，不在里面写循环等待（代码块只提交到页签，没有 `session.run` / `session.exec`）。等待用 `WebotAwait`，拟人点击输入用 `WebotHuman.click(tab, ...)` 等静态方法，目标直接给 CSS 选择器。
- 下单、支付、提交这类操作用 `tab.commit(...)`，不自动重试；拿不到确定结果先对账。对账依据在下单时就写进目标系统（申请单号写进备注等）。
- 登录态（`exportState`）含登录凭据，按敏感数据存取，不进日志、不进代码。
- 项目规范照旧：不用 Lombok、手写 getter、时间用 `java.util.Date`、不写内联全限定名、类、方法、属性（含 private）都写中文 Javadoc（`@author axeon`、`@since`）。
- 只做被要求的行为：不顺手改框架模块；发现框架问题先报告。

## 4. 依赖

业务项目引入 `pub.xili:uw-webot`（版本由 uw-base 父 pom 管理）即可，Playwright 1.65.2 由父 pom 统一管理，不要在业务项目里另外声明版本。部署镜像用 `mcr.microsoft.com/playwright/java:v1.65.2`，版本必须与驱动一致。

## 5. 交付说明

交付时说明：每个场景实测的结果（返回数据、耗时）、证据截图位置、没有验证到的部分（真实站点的验证码识别率、真实代理等）。

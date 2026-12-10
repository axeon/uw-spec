# uw-webot — 登录态 UI 自动化框架

**Maven 坐标**：`pub.xili:uw-webot`（版本由 uw-base 父 pom 管理）　**配置前缀**：`uw.webot`

给没有接口的系统用：登录、刷新订单列表、通过界面下单。基于 Playwright Java 1.65.2（版本由 uw-base 父 pom 统一管理，业务项目不要另外声明）。

> ⚠️ **重要事实**
> - **没有浏览器进程池**。Playwright 驱动同一时刻只能被一个线程使用，一个 `WebotSession` 独占一个线程、一个驱动进程、一个浏览器进程。不要写"从池里借浏览器""归还复用"这类说法。
> - 会话用完必须关闭（约 340 MB 一个），用 try-with-resources。
> - 没有 Java DSL：代码块里就是普通的 Playwright 调用（`Page`、`Locator`）。
> - 1.0.25 起整体重写，API 与 1.0.24 及以前不兼容（`BrowserTab`、`SessionConfig`、`BrowserBotPool`、`createSession` 已删除）。

## AI 决策速查

| 我要做什么 | 用什么 | 关键约束 |
|-----------|--------|---------|
| 管理器 | 不用拿：`WebotManager.open(...)` 是静态方法 | 引入依赖即自动装配，业务里不注入任何对象；`uw.webot.enabled=false` 时不装配 |
| 打开会话 | `WebotManager.open(instanceKey)` / `open(WebotSessionConfig)` | 返回时已就绪；必须关闭 |
| 指定代理、设备档案、登录态 | `new WebotSessionConfig(instanceKey, profile, proxy, storageState)`，不要的传 null | `instanceKey`：账号实例的标识，决定设备档案与截图目录 |
| 执行页面操作 | `tab.run(p -> ...)`（有返回值）/ `tab.exec(p -> ...)`（无返回值） | 代码块要短，不在里面循环等待 |
| 指定超时 | `tab.run(Duration, p -> ...)` | 默认 `session.run-timeout`；超时且已开始执行会关闭整个会话，代码块不能抛受检异常 |
| 等待 | `WebotAwait.visible / hidden / urlContains / textPresent / until` | 不占用会话线程；超时抛 `WebotTimeoutException` |
| 拟人点击、输入、拖动、下拉、上传 | `WebotHuman.click/fill/type/press/drag/select/upload(tab, ...)`，全是静态方法 |
| 下载文件 | `tab.download(selector, target, timeout)` | 点击导出并保存到指定位置；超时抛 `WebotTimeoutException`，会话不受影响 | 目标直接给 CSS 选择器；按角色、文字定位时给 `p -> p.getByRole(...)` |
| 开多个页签 | `session.newTab()`，用完 `close()` | 上限 `session.max-tabs`；页签句柄可在任意线程使用 |
| 登录态 | `session.exportState()` / `importState(json)` / 建会话时 `storageState` | 含登录凭据，按敏感数据保存 |
| 换代理 | `session.switchProxy(endpoint)`，`null` 为直连 | 登录态带过去，页面自动导航回原地址；新代理不通时停在空白页；新 Context 建不起来时会话关闭并抛 `WebotException` |
| 代理池 | `WebotProxyPool.get(name)`（静态）：`next` / `reportSuccess` / `reportFailure` | 全部冷却时 `next()` 返回 null |
| 判断是不是代理的问题 | `WebotProxyErrors.isProxyFailure(e)` / `isConnectionLost(e)` | — |
| 记一步 | `tab.step(name, p -> ...)` / `execStep` | 成功打一行日志，失败时截图 |
| 提交类操作（下单、支付） | `tab.commit(name, p -> ...)` | 不重试；结果未知抛 `WebotUncertainException`，先对账 |
| 截图留证 | `tab.captureEvidence(name)` | 返回截图文件路径 |
| 图形验证码 | `WebotCaptcha.fillImageCaptcha(tab, new WebotCaptcha.ImageCaptcha(image, input, submit, refresh, passed))` | 没通过换一张重来，默认 3 次 |
| 滑块 | `WebotCaptcha.solveSlider(tab, new WebotCaptcha.SliderCaptcha(background, piece, handle, passed))` | 定位缺口后拖动 |
| 验证码通过与否 | `passed` 给判断代码块，或直接给选择器（CSS 或 `text=...`） | 出现匹配的可见元素即通过；选择器写错抛 `WebotException` |
| 读页签当前地址 | `tab.getUrl()` | 不用提交代码块 |
| 自己的长等待不被空闲回收 | `session.waitingOn(() -> ...)` 包住 | `session.otp`、`intervene().ask` 已自带；没提交过代码块的会话不回收 |
| 令牌类（reCaptcha、Turnstile、GeeTest） | `WebotCaptcha.solveToken(tab, WebotTokenTask.turnstile(url, siteKey))` + `WebotCaptcha.injectToken(tab, token)`；另有 `recaptchaV2 / recaptchaV3 / geeTest / geeTest4` | 走云端求解器 |
| 短信 / 邮件码 | `session.otp(provider, timeout)` | 传入自己实现的 `WebotOtpProvider`（不用注册）；没取到每 2 秒再取 |
| 转人工 | `session.intervene().ask(tab, reason)` | 需要注册 `WebotInterventionChannel` Bean；请求带该页签的截图；答复是文本，由程序解释 |
| 读整张表 | `tab.run(p -> p.locator("table tbody tr").evaluateAll("rows => ..."))` | 一次取完，不要逐格取 |

## 架构

```
WebotManager（Spring Bean）
    ├── 并发名额（信号量，max-sessions）、空闲回收（idle-timeout）
    └── WebotSession（N 个，彼此独立：一个线程 + 一个驱动进程 + 一个浏览器进程）
            ├── 设备档案 WebotDeviceProfile（按实例标识确定生成）
            ├── 登录态（storageState）
            ├── WebotTab（N 个；同一页签的代码块不交错，不同页签交错）
            └── intervene() / otp()
WebotCaptcha（静态方法，不属于会话；求解链由 Spring 写进它的静态字段）
WebotProxyPool（按名字静态登记，get(name) 取池，next() 取端点交给会话）
```

- 代码块经队列提交到会话线程执行；同一页签有独立的锁，不同页签之间交错执行。
- 代码块超时且已开始执行时关闭整个会话，避免卡死扩散。会话线程卡住时 `close()` 会中断它，5 秒后强制结束。
- JVM 被强杀后驱动与浏览器进程随 1 秒内消失。

## 配置（application.yml）

```yaml
uw:
  webot:
    enabled: true
    max-sessions: 8                # 同时打开的会话上限，每个约 340 MB
    acquire-timeout: 60s           # 名额满了等多久
    idle-timeout: 15m              # 多久没有提交代码块就自动关闭，0 表示不关闭
    session:
      run-timeout: 15m             # 代码块默认超时
      action-timeout: 30s          # 页签上 Playwright 动作的默认超时
      max-tabs: 20
      open-timeout: 60s
    browser:
      channel: shell               # shell | chromium
      headless: true
      args: []
      no-sandbox: false
    evidence:
      dir: /data/webot/evidence    # 默认是系统临时目录下的 uw-webot/evidence
    captcha:
      chain: [local, capsolver, twocaptcha]   # 求解顺序，前一个失败才换下一个
      solve-timeout: 3m
      poll-interval: 5s
      breaker-timeout: 5m
      local:
        enabled: true
        model-dir: /data/webot/ddddocr         # 放 ddddocr 的 common_old.onnx，模块不带模型
      providers:
        - { type: capsolver,  api-key: ${CAPSOLVER_KEY} }
        - { type: twocaptcha, api-key: ${TWOCAPTCHA_KEY} }
    proxy:
      max-failures: 3             # 连续失败几次进入冷却
      cooldown: 5m
      pools:
        cn-telecom:
          servers:
            - { scheme: http, host: 1.2.3.4, port: 8080, username: u, password: p }
    intervention:
      timeout: 10m
```

字段以 `uw.webot.conf.UwWebotProperties` 为准。没有 `stealth.*`、`bot-pool.*`、`session.default-session` 这些旧配置。

## WebotManager（`uw.webot.WebotManager`）

```java
WebotSession open(String instanceKey);              // 直连，设备档案按实例标识生成
WebotSession open(WebotSessionConfig config);
void close();
```

`open` 抛 `WebotException`：名额已满（等了 `acquire-timeout`）或打开失败（驱动、浏览器、代理不合法）。

## WebotSession（`uw.webot.WebotSession`，AutoCloseable）

没有 `run` / `exec`：页面操作都提交到页签上，操作主页签写 `session.mainTab().exec(...)`。

`mainTab()`、`newTab()`、`tabs()`、`exportState()`、`importState(json)`、`addCookies(Map)`、`switchProxy(WebotProxyEndpoint | null)`、`switchUser(instanceKey, state)`（同一个驱动和浏览器里换账号，只重建 Context）、`proxy()`、`intervene()`、`getName()`、`getInstanceKey()`、`isOpen()`、`close()`。

## WebotSessionConfig（`uw.webot.WebotSessionConfig`，记录）

```java
new WebotSessionConfig(instanceKey)                                    // 直连、默认设备档案、干净环境
new WebotSessionConfig(instanceKey, profile, proxy, storageStateJson)  // 不要的传 null
```

## WebotTab（`uw.webot.WebotTab`，AutoCloseable）

| 方法 | 说明 |
|---|---|
| `<T> T run(WebotSessionCode<T>)` / `run(Duration, WebotSessionCode<T>)` | 有返回值的代码块 |
| `exec(WebotSessionConsumer)` / `exec(Duration, WebotSessionConsumer)` | 无返回值的代码块 |
| `<T> T step(String, WebotSessionCode<T>)` / `execStep(String, WebotSessionConsumer)` | 成功打一行日志，失败时整页截图 |
| `commit(String, WebotSessionConsumer)` | 提交类操作，前后各截一张图，不重试 |
| `captureEvidence(String)` | 整页截图，返回文件路径 |
| `getTabId()` / `isClosed()` / `close()` | — |

`run` 与 `exec` 是两个名字：`tab.run(p -> p.navigate(url))` 这种单表达式同时满足两种函数接口，重载会歧义。

## 包结构

核心类在根包 `uw.webot`；其余按能力分包：`captcha`（含 `local`、`cloud`）、`human`（`WebotHuman`、`WebotAwait`）、`intervene`、`otp`（`WebotOtpProvider`）、`profile`、`proxy`、`conf`、`exception`。`WebotIntervene` 由 `session.intervene()` 取；`WebotCaptcha` 全是静态方法，直接调，不注入也不经会话（求解链由 Spring 写进它的静态字段）；取码是 `session.otp(provider, timeout)`。

## 常用写法

```java
try (WebotSession session = WebotManager.open("erp/alice")) {
    WebotTab tab = session.mainTab();
    tab.execStep("打开登录页", p -> p.navigate(loginUrl));
    WebotHuman.fill(tab, "#username", user);
    WebotHuman.click(tab, "#submit");
    WebotAwait.visible(tab, "#orderTable", Duration.ofSeconds(15));
    List<List<String>> rows = tab.run(p -> p.locator("#orderTable tbody tr")
            .evaluateAll("rows => rows.map(r => Array.from(r.cells).map(c => c.innerText.trim()))"));
    String state = session.exportState();
}
```

提交类操作：

```java
try {
    tab.commit("提交订单", p -> WebotHuman.click(tab, "#submit"));
    WebotAwait.visible(tab, "#orderNo", Duration.ofSeconds(10));
} catch (WebotUncertainException e) {
    // 结果未知，会话已不可用：重新开会话，按下单时写进目标系统的申请单号对账
}
```

## 场景化使用范例

可运行版本在 `backend/uw-webot-test`（内置模拟 ERP 与 10 个场景），逐场景的写法见 `skills/800-webot-dev/references/patterns.md`。

| 场景 | 写法要点 | 示例 |
|---|---|---|
| 登录、登录态复用 | 拟人填表后把"成功的标志"与"失败的标志"一起等；`session.exportState()` 存登录态，下次 `new WebotSessionConfig(instanceKey, null, null, state)` 免登录；打开页面后看元素判断是否已登录 | `LoginStateScenario` |
| 翻页采集 | 循环里 `execStep` 翻页 + `WebotAwait.visible` + 一段 `evaluateAll` 取整张表，看"下一页"按钮是否可用决定是否继续 | `ScrapeScenario` |
| 界面下单与对账 | `tab.commit(...)` 提交；捕获 `WebotUncertainException` 后按下单时写进目标系统的申请单号查订单，查到即成功，不要直接重发 | `OrderScenario` |
| 图形码 / 滑块 / 令牌 | `WebotCaptcha.fillImageCaptcha(...)`、`solveSlider(...)`（静态方法，直接调），要素用选择器；`WebotCaptchaUnsolvableException` 转人工。令牌类 `solveToken` + `injectToken` | `CaptchaScenario` |
| 短信码登录 | `session.otp(otpProvider, timeout)` 取码，超时（`WebotTimeoutException`）转人工 | `OtpScenario` |
| 人工审批 | `session.intervene().ask(tab, reason)` 等答复，按答复文本决定走向 | `ApproveScenario` |
| 代理切换 | `pool.next()` 开会话；`WebotProxyErrors.isProxyFailure(e)` 时 `reportFailure` + `session.switchProxy(pool.next())`，返回 null 即直连 | `ProxyScenario` |
| 多页签 / 多账号 | 一个会话里 `session.newTab()` 多个页签用 `CompletableFuture` 同时读；多账号各开一个会话并发，受 `max-sessions` 限制 | `ConcurrentScenario` |
| 浏览器常驻、定时刷新 | 间隔短于 `idle-timeout` 就不会被回收（每次提交代码块都刷新活动时间）；更长的等待用 `session.waitingOn(() -> ...)` 包住 | `WatchScenario` |
| 多账号轮流用 | 每个账号登录一次存登录态；一个会话里每次操作 `session.switchUser(user, state)`，只重建 Context；过期了重新登录并存回 | `StatePoolScenario` |

## 扩展点（注册为 Spring Bean 即接入）

| 接口 | 用途 | 内置实现 |
|---|---|---|
| `CaptchaSolver` | 验证码求解 | `LocalCaptchaSolver`、`CapsolverSolver`、`TwoCaptchaSolver` |
| `WebotOtpProvider` | 短信 / 邮件码来源；`fetch(instanceKey)` 没拿到返回 null，`session.otp` 按间隔重试 | 无 |
| `WebotInterventionChannel` | 人工介入通知；只负责送达，答复时调 `WebotInterventionRequest.answer(String)`；没注册通道时调用直接抛 `WebotException` | 无 |

## 异常（`uw.webot.exception`，5 个，都是 `WebotException` 的子类）

| 异常 | 含义 | 会话状态 |
|---|---|---|
| `WebotClosedException` | 会话或页签已关闭 | 已关闭，重新 `open` |
| `WebotTimeoutException` | 等待超时：代码块、条件等待、取码、人工介入答复 | 代码块已开始执行才超时的会话已关闭，看 `session.isOpen()` |
| `WebotUncertainException` | `commit` 结果未知，先对账 | 已关闭或浏览器连接已断 |
| `WebotCaptchaUnsolvableException` | 验证码没有解开：没有可用的求解器或全部失败 | 不受影响 |
| `WebotException` | 其余：名额或页签数已满、打开失败、被中断 | 不受影响 |

代码块里 Playwright 抛出的异常原样抛出（`PlaywrightException` 及其子类）。处理原则：能 `catch` 的只有上面这些，不要为不存在的子类写分支。

## 运行环境注意

- **浏览器缓存**：一台机器上多个工具共用 Playwright 浏览器缓存时，驱动启动会清理"没有客户端引用"的浏览器版本。开发机上运行任何用到本模块的进程都设 `PLAYWRIGHT_SKIP_BROWSER_GC=1`，并用 `PLAYWRIGHT_BROWSERS_PATH` 指到独立目录。
- **镜像**：使用方的镜像用 `mcr.microsoft.com/playwright/java:v1.65.2` 作基础镜像，版本必须与驱动一致。本模块是库，不带 `Dockerfile`。
- **首次启动**：新下载的浏览器二进制首次启动很慢（几分钟），部署后先预热一遍。
- **uw 项目**：返回页面或二进制的 Controller 要加 `@ResponseAdviceIgnore`（`uw.auth.service.annotation`），否则响应会被包成 `ResponseData`。

## 示例与文档

- 录制脚本转换：`backend/uw-base/uw-webot/script/codegen2webot.py` 把 Playwright codegen（`--target java`）的输出转成 webot 写法，转完必须通读并处理 `// TODO`。
- 可运行示例：`backend/uw-webot-test`（内置一套模拟 ERP 与 10 个场景：登录态复用、翻页采集、界面下单与对账、验证码、短信码、人工介入、代理切换、多页签多账号、常驻会话定时刷新、多账号登录态池）。
- 模块 `README.md`、`CHANGELOG.md`、`docs/DESIGN-261209-webot-redesign-v2.md`。

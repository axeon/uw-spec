# uw-webot API 速查

包名 `uw.webot`，配置前缀 `uw.webot`。引入依赖即自动装配 `WebotManager`，业务里不注入任何对象：下面的入口全是静态方法。

## 会话与页签（根包 `uw.webot`）

```java
WebotSession session = WebotManager.open("erp/alice");            // 直连；返回时会话已就绪
WebotSession session = WebotManager.open(new WebotSessionConfig("erp/alice",              // 实例标识：决定设备档案、截图目录
        WebotDeviceProfile.of("erp/alice", "zh-CN", "Asia/Shanghai"),           // 传 null 则按实例标识确定生成
        new WebotProxyEndpoint("http", "1.2.3.4", 8080, "u", "p"),            // 传 null 则直连
        savedJson));                                                        // 已保存的登录态：免登录，传 null 则干净环境

WebotTab tab = session.mainTab();          // 主页签
WebotTab tab2 = session.newTab();          // 新页签，上限 session.max-tabs；用完 close()（try-with-resources）
List<WebotTab> tabs = session.tabs();
```

没有 `session.run` / `session.exec`：页面操作都提交到页签上，操作主页签写 `session.mainTab().exec(...)`。

`WebotSession`（AutoCloseable）：`mainTab()`、`newTab()`、`tabs()`、`exportState()`、`importState(json)`、`addCookies(Map)`、`switchProxy(WebotProxyEndpoint|null)`、`switchUser(instanceKey, state)`（同一个驱动和浏览器里换账号，只重建 Context，页面变空白页）、`proxy()`、`intervene()`、`newTab()`、`mainTab()`、`tabs()`、`getName()`、`getInstanceKey()`、`isOpen()`、`close()`。

`WebotTab`（AutoCloseable）：

| 方法 | 用途 |
|---|---|
| `<T> T run(WebotSessionCode<T>)` | 有返回值的代码块，`return` 什么就返回什么 |
| `<T> T run(Duration, WebotSessionCode<T>)` | 指定超时（不指定用 `session.run-timeout`） |
| `exec(WebotSessionConsumer)` / `exec(Duration, WebotSessionConsumer)` | 无返回值的代码块 |
| `<T> T step(String, WebotSessionCode<T>)` / `execStep(String, WebotSessionConsumer)` | 成功打一行日志；失败时整页截图，异常原样抛出 |
| `commit(String, WebotSessionConsumer)` | 提交类操作：不重试，前后各截一张图 |
| `captureEvidence(String)` | 整页截图，返回文件路径 |

截图落在 `uw.webot.evidence.dir/日期/实例标识/`，文件名带步骤名：`step` 失败带 `-failed`，`commit` 带 `-before`、`-after`、`-failed`；结果未知时会话已经没了，截不到图。
| `getTabId()` / `isClosed()` / `close()` | |

```java
String title = tab.run(p -> p.title());
List<String> rows = tab.run(p -> p.locator(".row").allInnerTexts());
tab.exec(p -> p.locator("#next").click());
tab.exec(p -> p.navigate(url));
tab.exec(p -> p.selectOption("#goods", "GPU-4090"));
tab.exec(p -> p.locator("#file").setInputFiles(Path.of("/tmp/a.pdf")));   // 上传文件
byte[] pdf = tab.run(p -> p.pdf());
```

代码块里的异常原样抛出（`com.microsoft.playwright.PlaywrightException` 及其子类，如 `TimeoutError`）。代码块不能抛受检异常（Playwright 的 API 都是运行时异常）。

框架异常只有 5 个（见文末），需要区分时才 catch，不要为不存在的子类写分支。

## 拟人操作与等待（`human`）

```java
WebotHuman.fill(tab, "#username", user);      // 点击、全选删除、逐字输入（带节奏）
WebotHuman.click(tab, "#login");
WebotHuman.type(tab, "文本");
WebotHuman.press(tab, "Enter");
WebotHuman.drag(tab, "#handle", 180, 0);      // 相对位移（向右 180 像素）
WebotHuman.select(tab, "#city", "杭州");     // 原生下拉框按显示文字选；自定义下拉用 click 点开再点
WebotHuman.upload(tab, "#attach", Path.of("/data/a.pdf"));       // 上传文件
Path file = tab.download("#export", Path.of("/data/x.xlsx"), Duration.ofSeconds(120));   // 点击导出并保存
WebotHuman.click(tab, p -> p.getByRole(AriaRole.BUTTON, new Page.GetByRoleOptions().setName("登录")));   // 目标也可给"由页面得到 Locator"的函数

WebotAwait.visible(tab, "#userMenu", Duration.ofSeconds(15));
WebotAwait.hidden(tab, "#loading", Duration.ofSeconds(15));
WebotAwait.urlContains(tab, "/orders", Duration.ofSeconds(15));
WebotAwait.textPresent(tab, "第 2 /", Duration.ofSeconds(15));
WebotAwait.until(tab, "列表加载完", p -> p.locator(".order-row").count() > 0, Duration.ofSeconds(20));
```

等待超时抛 `WebotTimeoutException`。判断条件里用 `count() > 0` 先判存在再取文本，取不到文本会抛错。

## 验证码（`captcha`）

```java
// 静态方法，直接调

boolean passed = WebotCaptcha.fillImageCaptcha(tab, new WebotCaptcha.ImageCaptcha("#captchaImg",
        "#captchaInput", "#check", "#refresh",
        p -> "ok".equals(p.locator("#status").innerText())));

boolean ok = WebotCaptcha.solveSlider(tab, new WebotCaptcha.SliderCaptcha("#bg",
        "#piece", "#thumb",
        p -> "ok".equals(p.locator("#status").innerText())));

String text = WebotCaptcha.recognizeImage(tab, "#captchaImg");     // 只识别
WebotSliderSolution gap = WebotCaptcha.locateSliderGap(tab, "#bg", "#piece");
int angle = WebotCaptcha.rotateAngle(tab, "#rotateImg");

String token = WebotCaptcha.solveToken(tab, WebotTokenTask.turnstile(pageUrl, siteKey));
// 其余：WebotTokenTask.recaptchaV2(url, siteKey) / recaptchaV3(url, siteKey, action, minScore) / geeTest(url, gt, challenge) / geeTest4(url, captchaId)
//      默认用该页签所在会话的当前代理求解，要换用 .withProxy(proxy)
WebotCaptcha.injectToken(tab, token);
```

- `passed` 是"站点是否接受"的判断代码块；站点校验是异步的，框架最多等 3 秒。也可以直接给选择器：`new WebotCaptcha.ImageCaptcha("#captchaImg", "#captchaInput", "#check", "#refresh", "#userMenu")`，出现匹配的可见元素即通过，CSS 与 `text=...` 都行（精确匹配写 `text="..."`）；选择器写错了抛 `WebotException`。
- 对外类都带 `Webot` 前缀：`WebotHuman`、`WebotAwait`、`WebotCaptcha`、`WebotIntervene`、`WebotOtpProvider`、`WebotInterventionChannel`、`WebotProxyPool`、`WebotProxyEndpoint`、`WebotProxyErrors`、`WebotDeviceProfile`。
- 要素按位置传给记录的构造器：`ImageCaptcha(image, input, submit, refresh, passed[, attempts])`、`SliderCaptcha(background, piece, handle, passed[, attempts])`。`submit` 传 null 表示由程序自己提交，`refresh` 传 null 表示重试时沿用原图，`attempts` 不传默认 3。
- 求解链 `uw.webot.captcha.chain`：本地 ddddocr（图形码、滑块缺口，不出网）、Capsolver、2Captcha（令牌类）。全部失败抛 `WebotCaptchaUnsolvableException`。本地识别需要 `uw.webot.captcha.local.model-dir` 下有 `common_old.onnx`。
- 自定义求解器：实现 `CaptchaSolver` 注册为 Spring Bean。

## 短信码与人工介入（`otp`、`intervene`）

```java
@Autowired
private WebotOtpProvider smsOtpProvider;                                           // 自己实现并注册为 Bean

String code = session.otp(smsOtpProvider, Duration.ofSeconds(60));          // 取不到就每 2 秒再取，超时抛 WebotTimeoutException
String code = session.intervene().ask(tab, "请提供短信验证码");            // 等一段文本
String done = session.intervene().ask(tab, "滑块解不开，请手动处理后答复"); // 请人处理完页面再答复，同一个方法；超时抛 WebotTimeoutException
```

```java
@Service
public class SmsOtpProvider implements WebotOtpProvider {
    public String fetch(String instanceKey) { /* 没拿到返回 null，session.otp 每 2 秒重试 */ }
}

@Service
public class NotifyInterventionChannel implements WebotInterventionChannel {
    public void send(WebotInterventionRequest request) { /* 只负责送达；答复时调用 request.answer("...") */ }
}
```

取码挂在会话上：`session.otp(provider, timeout)` 按会话的实例标识取，来源由参数传入，一个项目可以注册多个 `WebotOtpProvider`。人工介入请求带着给定页签当时的截图，路径用 `WebotInterventionRequest.getEvidence()` 取。没注册通道时 `intervene().ask` 等直接抛 `WebotException`。

## 代理（`proxy`）

```java
WebotProxyPool pool = WebotProxyPool.get("cn-telecom");     // 配置在 uw.webot.proxy.pools.{name}.servers
WebotProxyEndpoint proxy = pool.next();                    // 全部在冷却或池空时返回 null
pool.reportSuccess(proxy);
pool.reportFailure(proxy);                            // 连续失败达 max-failures 进入冷却
session.switchProxy(proxy);                           // 换代理，登录态带过去；null 表示直连
WebotProxyErrors.isProxyFailure(e);                        // 异常是否代理不可用所致
WebotProxyErrors.isConnectionLost(e);                      // 浏览器连接是否断开
```

换代理、导入登录态都会重建 Context：页签句柄不变，页面自动导航回原来的地址（`tab.getUrl()` 读当前地址）；新代理不通时停在空白页；新 Context 建不起来（登录态 JSON、代理不合法）时会话随之关闭并抛 `WebotException`。带认证的 SOCKS 不支持。代码里建端点用五参构造 `new WebotProxyEndpoint(scheme, host, port, username, password)`，不要的传 null。

## 扩展点（注册为 Spring Bean 即接入）

| 接口 | 用途 | 默认实现 |
|---|---|---|
| `CaptchaSolver` | 验证码求解 | `LocalCaptchaSolver`、`CapsolverSolver`、`TwoCaptchaSolver` |
| `WebotOtpProvider` | 短信 / 邮件码来源 | 无 |
| `WebotInterventionChannel` | 人工介入通知通道 | 无 |

只有这 3 个扩展接口，没有证据存储、步骤记录之类的扩展点；需要留痕时在自己的业务代码里记。

## 异常（`exception`，都是 `WebotException` 的子类）

| 异常 | 含义 | 会话状态 |
|---|---|---|
| `WebotClosedException` | 会话或页签已关闭 | 已关闭，重新 `open` |
| `WebotTimeoutException` | 等待超时：代码块、`WebotAwait`、取码、人工介入答复 | 代码块已开始执行才超时的会话已关闭，用 `session.isOpen()` 判断 |
| `WebotUncertainException` | `commit` 的结果未知，先对账（`getStepName()`） | 已关闭或浏览器连接已断 |
| `WebotCaptchaUnsolvableException` | 验证码没有解开：没有可用的求解器或全部失败 | 不受影响 |
| `WebotException` | 其余：名额或页签数已满、打开会话失败、被中断 | 不受影响 |

## 常用配置

```yaml
uw:
  webot:
    enabled: true
    max-sessions: 8                # 每个会话约 340 MB
    idle-timeout: 15m              # 提交过代码块的会话多久没再提交就关闭，0 表示不关闭；等验证码、等人工答复期间不回收
    session:
      run-timeout: 15m             # 代码块默认超时；超时且已开始执行会关闭整个会话
      action-timeout: 30s          # 页签上 Playwright 动作的默认超时
      max-tabs: 20
      open-timeout: 60s
    browser:
      channel: shell               # shell | chromium
      headless: true
    evidence:
      dir: /data/webot/evidence
    captcha:
      chain: [local, capsolver, twocaptcha]
      local:
        model-dir: /data/webot/ddddocr
      providers:
        - { type: capsolver,  api-key: ${CAPSOLVER_KEY} }
    proxy:
      max-failures: 3
      cooldown: 5m
      pools:
        cn-telecom:
          servers:
            - { scheme: http, host: 1.2.3.4, port: 8080 }
    intervention:
      timeout: 10m
```

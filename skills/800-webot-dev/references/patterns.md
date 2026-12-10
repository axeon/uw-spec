# 常用写法

示例工程 `backend/uw-webot-test`，源码在 `src/main/java/uw/webot/test/demo/`（`scenario/` 业务流程，`support/ErpSite.java` 站点操作类）。每种写法给出处，读示例再改。

- [1. 判断是否登录、没登录就登录](#1-判断是否登录没登录就登录)
- [2. 登录态保存与复用](#2-登录态保存与复用)
- [3. 整张表一次取出、翻页采集](#3-整张表一次取出翻页采集)
- [4. 界面下单与对账](#4-界面下单与对账)
- [5. 图形验证码、滑块](#5-图形验证码滑块)
- [6. 短信验证码](#6-短信验证码)
- [7. 需要人确认时转人工](#7-需要人确认时转人工)
- [8. 代理失败就换](#8-代理失败就换)
- [9. 多页签、多账号并发](#9-多页签多账号并发)

## 1. 判断是否登录、没登录就登录

出处：`support/ErpSite.java`。不要只看 URL，看页面上的元素。

```java
public boolean isLoggedIn(WebotTab tab, String path) {
    tab.execStep("打开 " + path, p -> p.navigate(url(path)));
    WebotAwait.until(tab, "页面就绪", p -> p.locator("#orderTable").count() > 0 || p.locator("#loginForm").count() > 0, LOAD);
    return tab.run(p -> p.locator("#orderTable").count()) > 0;
}

public void login(WebotTab tab, String username) {
    tab.execStep("打开登录页", p -> p.navigate(url("/login")));
    WebotAwait.visible(tab, "#loginForm", LOAD);
    WebotHuman.fill(tab, "#username", username);
    WebotHuman.fill(tab, "#password", password);
    WebotHuman.click(tab, "#submit");
    // 成功的标志与失败的标志一起等，哪个先出现算哪个；失败时把页面上的原因抛出来
    WebotAwait.until(tab, "登录完成", p -> p.locator("#orderTable").count() > 0 || p.locator("#loginError").innerText().length() > 0, LOAD);
    String error = tab.run(p -> p.locator("#loginError").count() > 0 ? p.locator("#loginError").innerText() : "");
    if (!error.isEmpty()) {
        throw new IllegalStateException("ERP 登录失败: " + error);
    }
}
```

## 2. 登录态保存与复用

出处：`scenario/LoginStateScenario.java`。

```java
// 登录后导出，按实例标识存起来（含登录凭据，按敏感数据保管）
Files.writeString(stateFile, session.exportState());

// 下次建会话时带上：不需要登录
try (WebotSession session = WebotManager.open(new WebotSessionConfig(account, null, null, Files.readString(stateFile)))) {
    WebotTab tab = session.mainTab();
    if (!erp.isLoggedIn(tab, "/orders")) {          // 登录态可能已过期：每次都判断
        erp.openLoggedIn(tab, "/orders", account);  // 重新登录后把新登录态存回去
        Files.writeString(stateFile, session.exportState());
    }
}
```

## 3. 整张表一次取出、翻页采集

出处：`support/ErpSite.java` 的 `readOrders` / `openOrdersPage`，`scenario/ScrapeScenario.java`。

```java
// 一段 JS 把整张表取出来，不要逐行逐格地取（每次取都是一趟往返）
@SuppressWarnings("unchecked")
public List<List<String>> readOrders(WebotTab tab) {
    return (List<List<String>>) (List<?>) tab.run(p -> p.locator("#orderTable tbody tr")
            .evaluateAll("rows => rows.map(r => Array.from(r.cells).map(c => c.innerText.trim()))"));
}

List<List<String>> orders = new ArrayList<>(tab.step("读取订单第 1 页", p -> erp.readOrders(tab)));
int pages = erp.totalPages(tab);                         // 总页数从页面上读
for (int page = 2; page <= pages; page++) {
    orders.addAll(erp.openOrdersPage(tab, page));        // 导航 → 等页码显示成目标页 → 读
}
```

`page.evaluate` 返回的数值先转 `Number` 再取值（`Integer` 与 `Long` 都可能出现）。

## 4. 界面下单与对账

出处：`scenario/OrderScenario.java`。

```java
// 对账依据在下单时就写进目标系统
String requestNo = "REQ-" + System.currentTimeMillis();
WebotHuman.fill(tab, "#remark", requestNo);

String orderNo = null;
String outcome;
try {
    tab.commit("提交订单", p -> WebotHuman.click(tab, "#submit"));
    WebotAwait.visible(tab, "#orderNo", CONFIRM);
    orderNo = tab.run(p -> p.locator("#orderNo").innerText());
    outcome = "提交成功，进入订单详情页";
} catch (WebotUncertainException e) {
    outcome = "结果未知";        // 提交时代码块超时且会话被关闭、或浏览器连接断开；会话不能再用了
} catch (RuntimeException e) {
    outcome = "提交后没有拿到订单号：" + e.getClass().getSimpleName();   // 订单可能已经建了
}
if (orderNo == null) {
    // 对账：搜到了就是已经建单；没搜到才是真的没下出去，可以重新下单
    // 会话还开着就在原会话里对账；会话已经被关闭时重新开一个
    WebotSession extra = session.isOpen() ? null : WebotManager.open(account);
    try (WebotSession opened = extra) {
        orderNo = findOrderByRequestNo(opened != null ? opened.mainTab() : tab, requestNo);
    }
}
```

`findOrderByRequestNo`：按申请单号打开订单列表，等到订单行出现，读 `data-no`。没有出现（抛 `WebotTimeoutException`）才是真的没下出去。

## 5. 图形验证码、滑块

出处：`scenario/CaptchaScenario.java`。要点：`passed` 怎么判断看站点——常见是页面上的提示文字、登录按钮变为可用、或直接看是否进入了登录后的页面。这些都能直接给选择器（`"text=验证通过"`、`"#userMenu"`），不用写判断代码块。

```java
// 静态方法，直接调
boolean passed = WebotCaptcha.fillImageCaptcha(tab, new WebotCaptcha.ImageCaptcha("#captchaImg", "#captchaInput",
        "#check", "#refresh", p -> "ok".equals(p.locator("#status").innerText())));
boolean slid = WebotCaptcha.solveSlider(tab, new WebotCaptcha.SliderCaptcha("#bg", "#piece", "#thumb",
        p -> "ok".equals(p.locator("#status").innerText())));
if (!passed) {
    // 三次都没过：转人工或放弃
}
```

滑块要素：`background` 带缺口的背景图，`piece` 只显示拼图块的那一块，`handle` 要拖动的把手。背景图显示尺寸与原图不同时框架按比例换算。

## 6. 短信验证码

出处：`scenario/OtpScenario.java`、`support/DemoSmsProvider.java`。

```java
WebotHuman.click(tab, "#send");
WebotAwait.textPresent(tab, "验证码已发送", LOAD);
String code;
try {
    code = session.otp(smsOtpProvider, Duration.ofSeconds(60));   // WebotOtpProvider 没拿到返回 null，session.otp 按间隔重试
} catch (WebotTimeoutException e) {
    code = session.intervene().ask(tab, "短信验证码迟迟未到，请提供收到的验证码");   // 一直没到：转人工
}
WebotHuman.fill(tab, "#code", code);
```

## 7. 需要人确认时转人工

出处：`scenario/ApproveScenario.java`，通道实现 `support/DemoInterventionChannel.java`。

```java
if (amount > AUTO_LIMIT) {
    // 通知发出去后在这里等，直到有人答复（request.answer(...)）或超时抛 WebotTimeoutException
    String answer = session.intervene().ask(tab, "订单金额 " + amount + " 元超过自动下单上限，申请单号 " + requestNo + "。请答复 approve 或 reject");
    decision = answer.trim().equalsIgnoreCase("approve") ? "approved" : "rejected";
}
```

通道实现只负责送达，答复时在任意线程调用 `WebotInterventionRequest.answer(String)`。请求里带着当时的截图（`getEvidence()`，文件路径）。

## 8. 代理失败就换

出处：`scenario/ProxyScenario.java`。

```java
WebotProxyPool pool = WebotProxyPool.get("demo");
WebotProxyEndpoint proxy = pool.next();
try (WebotSession session = WebotManager.open(new WebotSessionConfig(account, null, proxy, null))) {
    WebotTab tab = session.mainTab();
    for (int attempt = 1; attempt <= MAX_ATTEMPTS; attempt++) {
        String current = proxy == null ? "直连" : proxy.describe();
        try {
            tab.execStep("经 " + current + " 打开登录页", p -> p.navigate(erp.url("/login")));
            WebotAwait.visible(tab, "#loginForm", LOAD);
            if (proxy != null) {
                pool.reportSuccess(proxy);
            }
            break;
        } catch (PlaywrightException e) {
            if (!WebotProxyErrors.isProxyFailure(e)) {
                throw e;                         // 不是代理的问题就不换
            }
            if (proxy != null) {
                pool.reportFailure(proxy);
            }
            proxy = pool.next();
            session.switchProxy(proxy);         // 登录态带过去，页面自动导航回原地址
        }
    }
}
```

## 9. 多页签、多账号并发

出处：`scenario/ConcurrentScenario.java`。

```java
// 一个会话多个页签：先登录（页签共用登录态），再让各页签同时干活
CompletableFuture<List<List<String>>> orders = CompletableFuture.supplyAsync(() -> scrape(ordersTab));
CompletableFuture<List<List<String>>> stock = CompletableFuture.supplyAsync(() -> {
    try (WebotTab stockTab = session.newTab()) {
        erp.openStock(stockTab);
        return erp.readStock(stockTab);
    }
});
orders.join();
stock.join();

// 多账号：每个账号一个会话，互不影响
CompletableFuture.supplyAsync(() -> {
    try (WebotSession session = WebotManager.open(account)) {
        WebotTab tab = session.mainTab();
        erp.openLoggedIn(tab, "/orders", account);
        return erp.readOrders(tab);
    }
});
```

页签句柄可以在任意线程使用，同一页签的代码块不交错。关闭页签后再提交代码块抛 `WebotClosedException`。

## 10. 浏览器常驻，定时刷新

会话一直开着，每隔一段时间刷新页面读一次。两次操作的间隔比 `uw.webot.idle-timeout` 短就不会被回收；中间要等更久（等外部任务）用 `session.waitingOn` 包住。

```java
try (WebotSession session = WebotManager.open(instanceKey)) {
    WebotTab tab = session.mainTab();
    erp.openOrders(tab);
    for (int i = 0; i < times; i++) {
        tab.execStep("刷新 " + (i + 1), p -> p.reload());
        WebotAwait.visible(tab, "#orderTable", Duration.ofSeconds(15));
        erp.readOrders(tab);
        WebotAwait.pause(intervalMillis);          // 短于 idle-timeout
    }
}
```

示例：`WatchScenario`（`watch`）。

## 11. 多个账号轮流用，每次操作换一个账号

不要每个账号开一个会话：登录态先按账号存好，一个会话里用 `session.switchUser` 换账号，只重建 Context，不新起驱动和浏览器。

```java
// 每个账号登录一次，登录态按账号存（会话用完就关）
try (WebotSession session = WebotManager.open(user)) {
    erp.openOrders(session.mainTab());
    StateStore.save(user, session.exportState());
}

// 一个会话里轮流用
try (WebotSession session = WebotManager.open(firstUser)) {
    WebotTab tab = session.mainTab();
    for (String user : users) {
        session.switchUser(user, StateStore.load(user));      // 页面变空白页，代理不变
        if (!erp.isLoggedIn(tab)) {
            erp.login(tab, user);
            StateStore.save(user, session.exportState());      // 过期了：重新登录并存回去
        }
        erp.readOrders(tab);
    }
}
```

示例：`StatePoolScenario`（`state-pool`，报告里有 `switchUser` 与重开会话的耗时对照）。

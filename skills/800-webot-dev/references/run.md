# 运行与排障

## 本机运行浏览器

开发机上多个工具共用 Playwright 浏览器缓存时，驱动启动会清理"没有客户端引用"的浏览器版本。**运行任何用到 uw-webot 的进程都带上：**

```bash
export PLAYWRIGHT_SKIP_BROWSER_GC=1 PLAYWRIGHT_BROWSERS_PATH=/tmp/w2browsers
```

uw-webot 用的 headless shell（1255）已装在该目录。新下载的浏览器二进制首次启动很慢（几分钟），部署后先预热一遍。

本地验证码识别需要模型：`WEBOT_MODEL_DIR=/tmp/w2/model`（对应配置 `uw.webot.captcha.local.model-dir`，目录下有 `common_old.onnx`）。

## 跑示例工程

示例工程 `backend/uw-webot-test` 是一个标准 uw 应用（配置来自 dev 的 nacos）。

```bash
cd backend/uw-webot-test
```

打包：

```bash
eval "$(../uw-base/script/test-env.py)" && PLAYWRIGHT_SKIP_BROWSER_GC=1 PLAYWRIGHT_BROWSERS_PATH=/tmp/w2browsers WEBOT_MODEL_DIR=/tmp/w2/model mvn -o package -Dmaven.test.skip=true
```

启动：

```bash
eval "$(../uw-base/script/test-env.py)" && PLAYWRIGHT_SKIP_BROWSER_GC=1 PLAYWRIGHT_BROWSERS_PATH=/tmp/w2browsers WEBOT_MODEL_DIR=/tmp/w2/model java -jar target/uw-webot-test-1.0.jar --spring.profiles.active=debug --server.port=18090
```

打开 `http://127.0.0.1:18090/open/demo`：点"运行"看结果；人工介入看板在这里答复。模拟 ERP 在 `/open/site/login`（账号 `alice` / `bob`，密码 `123456`）。

命令行：

```bash
curl -s http://127.0.0.1:18090/open/demo/run/scrape
```

| 场景 | 说明 | 参数 |
|---|---|---|
| `login-state` | 登录、保存登录态、带登录态免登录、过期后重新登录 | |
| `scrape` | 翻页采集订单列表 | |
| `order` | 界面下单与对账 | `lose=true` 模拟提交后响应丢失，走对账 |
| `captcha` | 图形验证码登录、滑块登录 | |
| `otp` | 短信验证码登录 | |
| `approve` | 超限下单转人工确认 | `goods`、`quantity`；金额超过 10000 时等待看板答复 |
| `proxy` | 代理失败切换（池里是两个不通的地址，最后直连） | |
| `multitab` | 多页签与多账号并发 | |
| `watch` | 浏览器常驻，定时刷新，间隔短于 `idle-timeout` 不被回收 | `times`、`intervalMillis` |
| `state-pool` | 多账号登录态池：一个会话里 `switchUser` 换账号 | `users`、`reads` |

`approve` 的答复：

```bash
curl -s -X POST http://127.0.0.1:18090/open/demo/interventions/<id> -H 'Content-Type: application/json' -d '{"text":"approve"}'
```

停止应用：`pkill -f "[u]w-webot-test-1.0.jar"`（模式里带方括号，避免匹配到自己这条命令）。

## 在业务项目里做最小验证

框架模块改过或本地仓库没有时先安装：

```bash
cd backend/uw-base/uw-webot && mvn -o install -DskipTests
```

写一个临时的 main 或 `@SpringBootTest`，只做"打开会话 → 登录 → 读一个数 → 关闭会话"，对真实目标系统跑。看返回的数据，并 `tab.captureEvidence("check")` 存一张截图打开确认页面状态。

## 框架自己的测试

```bash
cd backend/uw-base/uw-webot && eval "$(../script/test-env.py)" && WEBOT_BROWSER_TEST=1 WEBOT_MODEL_DIR=/tmp/w2/model PLAYWRIGHT_SKIP_BROWSER_GC=1 PLAYWRIGHT_BROWSERS_PATH=/tmp/w2browsers mvn -o test
```

## 常见问题

| 现象 | 原因与处理 |
|---|---|
| `WebotException: failed to open session [...] : timeout`，日志里有 `Downloading Chrome ...` | 运行时混入了别的 Playwright 驱动版本。检查依赖树里 `playwright` 是否只有一个版本（应为 1.65.2） |
| 页面返回的是 JSON 包着 HTML | uw 项目的响应通知会把返回值包成 `ResponseData`。返回页面或二进制的 Controller 加 `@ResponseAdviceIgnore`（`uw.auth.service.annotation`） |
| `WebotAwait` 一直不成立 | 条件里取文本抛了错被当成未满足。先判 `count() > 0`。用截图确认页面实际停在哪 |
| 点击后页面没反应 | 元素被遮挡或还没可交互。`WebotAwait.visible` 之后再点；确认选择器取到的是不是想要的那个 |
| 提交后一直等不到结果页 | 可能已经提交成功但响应丢了。按对账处理，不要直接重发 |
| `WebotTimeoutException` 之后会话不可用 | 代码块超时且已开始执行时框架会关闭会话。把长等待挪到代码块外，或给这一步指定更长的超时 |
| 其他工具的浏览器被删了 | 没带 `PLAYWRIGHT_SKIP_BROWSER_GC=1`。按上面方式运行 |
| 短信码一直取不到 | `WebotOtpProvider.fetch` 抛错会被包成 `WebotException`；返回 null 才是"还没到，继续等" |

## 用录制器找选择器

目标页面的选择器不想手翻时，用 Playwright 自带的录制器录一遍，再转成 webot 写法：

```bash
mvn exec:java -e -D exec.mainClass=com.microsoft.playwright.CLI -D exec.args="codegen --target java -o recorded.java <地址>"
```

```bash
python3 ../uw-base/uw-webot/script/codegen2webot.py recorded.java -o converted.java
```

转出来的是方法体。必须通读：登录换成站点操作类；`// TODO` 逐条处理（弹出新窗口、系统弹窗、非选择器目标的下载）；密码不要留在录制文件里；`hasText` 断言转成了整页 `textPresent`。对应关系见模块 README"用录制器找选择器"。


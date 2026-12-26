# uw-common-app — Web应用公共类库

**Maven 坐标**: `pub.xili:uw-common-app`

基于 uw-auth-service 和 uw-dao 的后台应用通用功能。

## AI 决策速查

| 我要做什么 | 用什么 | 关键约束 |
|-----------|--------|---------|
| 分页查询参数（SaaS 端） | `AuthPageQueryParam`（无参构造自动绑定 saasId） | 无参构造依赖登录令牌，仅限 Controller 层；分页列表只能用 `PageQueryParam` 子类 |
| 不分页查询参数（SaaS 端） | `AuthQueryParam`（自动绑定 saasId） | 用于 `queryForObject` / `update` / `delete`；**不能传给 `dao.list`** |
| 指定ID查询 | `new AuthIdQueryParam(saasId, id)` / `new AuthIdStateQueryParam(saasId, id, state)` | 显式传 saasId，任何层可用 |
| 数据历史记录 | `SysDataHistoryHelper.saveHistory(entity, remark)` | 更新前保存 |
| 取应用版本（版本号、提交号、分支） | `SysAppInfoHelper.getAppInfo()`（静态） | 不注入；版本来自构建时生成的 `git.properties` |

> 以下能力已迁移到 uw-common：常量/响应码（CommonConstants/CommonState/CommonResponseCode/ValidateResponseCode）、JSON 配置（JsonConfigHelper/JsonConfigBox/JsonConfigParam）、Schema 校验（SchemaValidateHelper）、URL 参数构建（QueryParamHelper）、校验结果（ValidateResult）——详见 [uw-common.md](uw-common.md)。

## AppBootStrap — 应用启动引导

> **包路径**：`uw.common.app.AppBootStrap`

自定义 Bean 命名策略，解决多模块同名的 Controller/Runner/Croner/Delayer 冲突。

```java
public static void main(String[] args) {
    AppBootStrap.run(MyApplication.class, args);
}
```

**命名规则**：
- 本项目包下：`$PackageInfo$` / `SwaggerConfig` / `Controller` / `Runner` / `Croner` 使用全限定类名
- 全局兼容：`ClientHttpConnectorAutoConfiguration` / `LoadBalancerAutoConfiguration` 使用全限定类名
- 其余走 Spring 默认策略

## CommonAppProperties — 配置项

> **包路径**：`uw.common.app.conf.CommonAppProperties`
> **前缀**：`uw.common.app`

| 属性 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `enableCritLog` | boolean | true | 是否开启 CritLog 数据落库 |
| `localeDefault` | Locale | zh_CN | 默认语言（Accept-Language 缺失或匹配失败时使用） |
| `localeList` | List\<Locale\> | 12 种已覆盖语言 | 可选语言列表（参与 Accept-Language 匹配，默认收窄避免全量 Locale 的 lookup 开销） |
| `disableSwagger` | boolean | false | 是否禁用 Swagger 接口 |

> **注**：优雅停机已交由 uw-nacos-client 的 `NacosGracefulShutdownDelegate` 负责（`spring.cloud.nacos.discovery.graceful-shutdown-wait-time` 控制，默认 10s），本模块不再参与。Swagger 禁用与 LB 缓存禁用由 `UwCommonAppEnvPostProcessor` 在环境准备阶段注入默认项（可被 application.yml 覆盖）。

## 预置 QueryParam

> **包路径**：`uw.common.app.dto`
> **基类**：`QueryParam` / `PageQueryParam`（来自 `uw.common.dto`）

### 继承体系

```
QueryParam (uw.common.dto)
├── IdQueryParam          — id / ids
├── IdStateQueryParam     — id / ids + state / states / stateGte / stateLte / stateGt / stateLt
├── AuthQueryParam        — saasId / mchId / userId / userType（无参构造只自动绑定 saasId，且仅 C 端/SaaS 端用户）
├── AuthIdQueryParam      — Auth + id / ids
└── AuthIdStateQueryParam — Auth + id / ids + state / states / stateGte / stateLte / stateGt / stateLt

PageQueryParam (uw.common.dto)
├── AuthPageQueryParam    — saasId / mchId / userId / userType（自动绑定）
├── SysCritLogQueryParam  — 系统关键日志查询（自带 id/mchId/userId/userType/groupId 等筛选字段）
└── SysDataHistoryQueryParam — 数据历史查询（自带 id/mchId/userId/userType/groupId 等筛选字段）
```

> ⚠️ **字段遮蔽陷阱**：自定义 QueryParam 继承 `AuthPageQueryParam` / `AuthQueryParam` 时，**切勿**重新声明 `saasId/mchId/userId/userType` 字段。`uw-dao` 的 `QueryParamUtils` 会遍历整个继承链收集 `@QueryMeta`，父子类同名字段各生成一个条件；自动绑定写的是父类字段，而 `setSaasId` 只写子类字段，结果里会多出一个来源不明的 `saas_id=?`。如需新增权限字段（如 `groupId`），使用父类未占用的名称。

### AuthQueryParam — 权限查询参数

构造：`new AuthQueryParam()` 自动注入 saasId，或 `new AuthQueryParam(saasId)` 手动指定。

**不分页**：`AuthQueryParam` 直接继承 `QueryParam`，只能传给 `queryForObject` / `update` / `delete`；分页列表要换成 `AuthPageQueryParam`。

自动绑定的范围（`Auth*QueryParam` 全系相同）：仅当当前用户类型是 C 端或 SaaS 端（`GUEST` / `SAAS` / `MCH`）时，把令牌里的 saasId 写进 `saasId`；`RPC` / `ROOT` / `OPS` / `ADMIN` 不绑定，看全部数据。`mchId` / `userId` / `userType` 不自动绑定。

链式绑定方法：`bindUserId()` / `bindMchId()` / `bindUserType()`

```java
@GetMapping("/load")
public ResponseData<Order> load(@RequestParam long id, AuthQueryParam param) {
    // SaaS 端用户已自动带 saas_id，再按主键收窄
    param.ADD_EXT_COND_PARAM("id", id);
    return dao.queryForObject(Order.class, param);
}
```

### AuthPageQueryParam — 权限分页查询参数

继承 PageQueryParam，默认构造自动绑定 saasId（范围见上）。支持 `bindUserId()` / `bindMchId()` / `bindUserType()`。

```java
@GetMapping("/list")
public ResponseData<PageList<User>> list(AuthPageQueryParam param) {
    return dao.list(User.class, param);
}

@GetMapping("/my-list")
public ResponseData<PageList<Order>> myList(AuthPageQueryParam param) {
    param.bindUserId().bindMchId();
    return dao.list(Order.class, param);
}
```

### IdQueryParam — ID查询参数

字段：`id(Serializable)` / `ids(Serializable[])`，`@QueryMeta` 自动映射 `id=?` / `id in (?)`。

### IdStateQueryParam — ID+状态查询参数

额外字段：`state` / `states` / `stateGte` / `stateLte` / `stateGt` / `stateLt`。构造器：`new IdStateQueryParam(id, state)`（单个状态）、`new IdStateQueryParam(id, states...)`（状态集合），以及 `ids` 数组版本。常用于按主键取一行：`dao.queryForObject(Class, new IdStateQueryParam(id, 0, 1))`。

### AuthIdQueryParam — Auth+ID查询参数

构造器：
- `new AuthIdQueryParam(id)` — 自动绑定 saasId
- `new AuthIdQueryParam(saasId, id)` — 手动指定 saasId
- `new AuthIdQueryParam(ids)` / `new AuthIdQueryParam(saasId, ids)` — 数组版本

### AuthIdStateQueryParam — Auth+ID+状态查询参数

构造器：
- `(id, state)` / `(id, states...)` / `(ids, state)` / `(ids, states...)` — 自动绑定
- `(saasId, id, state)` / `(saasId, id, states...)` 等 — 手动指定

额外字段：`state` / `states` / `stateGte` / `stateLte` / `stateGt` / `stateLt`，与 `IdStateQueryParam` 同义。可变参数构造器不带状态值时（`new AuthIdStateQueryParam(saasId, id)`）不生成 `state in (?)` 条件，只按 id 与 saas_id 取行；需要"已删除/未删除"这类范围时用链式 `stateGte(0)` / `stateGt(0)` / `stateLt(0)`，不要用 `ADD_EXT_COND("state>=?", 0)` 手拼。

### SysCritLogQueryParam — 系统关键日志查询

继承 AuthPageQueryParam，支持按以下条件查询（mchId/userId/userType 为继承字段，请勿重复声明）：

| 字段 | @QueryMeta 表达式 | 类型 |
|------|-------------------|------|
| id | `id=?` | Long |
| ids | `id in (?)` | Long[] |
| mchId | `mch_id=?` | Long（继承自 AuthPageQueryParam） |
| userId | `user_id=?` | Long（继承自 AuthPageQueryParam） |
| userType | `user_type=?` | Integer（继承自 AuthPageQueryParam） |
| groupId | `group_id=?` | Long |
| userName | `user_name like ?` | String |
| nickName | `nick_name like ?` | String |
| realName | `real_name like ?` | String |
| userIp | `user_ip like ?` | String |
| apiUri | `api_uri like ?` | String |
| apiName | `api_name like ?` | String |
| bizType | `biz_type like ?` | String |
| bizTypeClass | 设置 `bizType` 为类名 | Class |
| bizId | `biz_id like ?` | String |
| requestDateRange | `request_date between ? and ?` | Date[] |
| responseState | `response_state like ?` | String |
| responseCode | `response_code like ?` | String |
| responseMillis | `response_millis=?` | Long |
| responseMillisRange | `response_millis between ? and ?` | Long[] |
| statusCode | `status_code=?` | Integer |
| statusCodeRange | `status_code between ? and ?` | Integer[] |
| appInfo | `app_info like ?` | String |
| appHost | `app_host like ?` | String |

### SysDataHistoryQueryParam — 数据历史查询

继承 AuthPageQueryParam，支持按以下条件查询（mchId/userId/userType 为继承字段，请勿重复声明）：

| 字段 | @QueryMeta 表达式 | 类型 |
|------|-------------------|------|
| id | `id=?` | Long |
| ids | `id in (?)` | Long[] |
| mchId | `mch_id=?` | Long（继承自 AuthPageQueryParam） |
| userId | `user_id=?` | Long（继承自 AuthPageQueryParam） |
| userType | `user_type=?` | Integer（继承自 AuthPageQueryParam） |
| groupId | `group_id=?` | Long |
| userName | `user_name like ?` | String |
| nickName | `nick_name like ?` | String |
| realName | `real_name like ?` | String |
| entityClass | `entity_class like ?` | String / Class |
| entityId | `entity_id like ?` | String |
| entityName | `entity_name like ?` | String |
| userIp | `user_ip like ?` | String |
| createDateRange | `create_date between ? and ?` | Date[] |

## Helper 工具类

### SysAppInfoHelper — 应用版本信息

> **包路径**：`uw.common.app.helper.SysAppInfoHelper`

静态方法 `getAppInfo()` 返回 `SysAppInfo`：`appName`（`spring.application.name`）、`appVersion`、`gitCommit`、`gitBranch`、`activeProfiles`、`commitTime`、`buildTime`、`startTime`。不用注入，直接调用。

用途：核对运行中的进程对应哪次提交。两种输出，数据相同：

- **启动日志**：一行 `SysAppInfo: name=… version=… commit=… branch=… buildTime=… commitTime=… startTime=…`。
- **接口**：`GET /sys/info`，直接返回 `SysAppInfo` 的 JSON（不包 `ResponseData`，控制器加了 `@ResponseAdviceIgnore`），匿名接口（不校验 Token，不登记权限）。前端与运维直接读字段，不要按 `ResponseData` 去取 `data`。

版本数据的来源是构建时 `git-commit-id-maven-plugin` 生成的 `git.properties`。该插件在 uw-base 根 pom 的 `build/plugins` 里统一声明，应用的 pom 不要再写。没有 `.git` 的目录里构建（源码包）时 `appVersion` / `gitCommit` / `gitBranch` / `commitTime` / `buildTime` 为空，接口与日志照常可用。配置项 `uw.common.app.enableAppInfo`（默认 `true`）置为 `false` 关闭启动日志与接口。

```java
SysAppInfo info = SysAppInfoHelper.getAppInfo();
String version = info.getAppVersion();
```

### SysDataHistoryHelper — 数据历史记录

> **包路径**：`uw.common.app.helper.SysDataHistoryHelper`

全部静态方法。自动从 AuthServiceHelper 获取当前用户信息。

| 方法 | 说明 |
|------|------|
| `saveHistory(DataEntity)` | 保存实体历史（自动提取ID和名称） |
| `saveHistory(DataEntity, String remark)` | 保存 + 备注 |
| `saveHistory(entityId, dataEntity, entityName, remark)` | 完整参数 |

自动记录：saasId / mchId / userId / groupId / userType / userName / nickName / realName / userIp / entityData（JSON）/ entityUpdateInfo（差异Map）。

> ⚠️ **副作用语义**：`CLEAR_UPDATED_INFO()` 在 `dao.save(history)` **成功之后**才调用，避免落库失败时清空原实体更新信息造成副作用泄漏。落库失败不阻断主业务，仅记录 WARN 日志；`Error` 级异常（OOM 等）会重新抛出。

```java
SysDataHistoryHelper.saveHistory(user, "更新前");
ResponseData<User> result = dao.update(user);
result.onSuccess(updated -> {
    SysDataHistoryHelper.saveHistory(updated, "更新后");
});
```

## Entity 实体类

### SysCritLog — 系统关键日志

> **包路径**：`uw.common.app.entity.SysCritLog`
> **表名**：`sys_crit_log`

| 字段 | 类型 | 说明 |
|------|------|------|
| id | long | ID（主键） |
| saasId | long | SaaS ID |
| mchId | long | 商户ID |
| userId | long | 用户ID |
| userType | int | 用户类型 |
| groupId | long | 用户组ID |
| userName | String | 用户名 |
| nickName | String | 昵称 |
| realName | String | 真实名称 |
| userIp | String | 用户IP |
| apiUri | String | 请求URI |
| apiName | String | API名称 |
| bizType | String | 业务类型 |
| bizId | String | 业务ID |
| bizLog | String | 业务日志 |
| requestDate | Date | 请求时间 |
| requestBody | String | 请求参数 |
| responseState | String | 响应状态 |
| responseCode | String | 响应代码 |
| responseMsg | String | 响应消息 |
| responseBody | String | 响应内容 |
| responseMillis | long | 请求耗时(ms) |
| statusCode | int | HTTP状态码 |
| appInfo | String | 应用信息 |
| appHost | String | 应用主机 |

### SysDataHistory — 系统数据历史

> **包路径**：`uw.common.app.entity.SysDataHistory`
> **表名**：`sys_data_history`

| 字段 | 类型 | 说明 |
|------|------|------|
| id | long | ID（主键） |
| saasId | long | SaaS ID |
| mchId | long | 商户ID |
| userId | long | 用户ID |
| userType | int | 用户类型 |
| groupId | long | 用户组ID |
| userName | String | 用户名 |
| nickName | String | 昵称 |
| realName | String | 真实名称 |
| entityClass | String | 实体类名 |
| entityId | String | 实体ID |
| entityName | String | 实体名 |
| entityData | String | 实体数据（JSON） |
| entityUpdateInfo | String | 修改信息（JSON） |
| remark | String | 备注 |
| userIp | String | 用户IP |
| createDate | Date | 创建日期 |

## 开发约定与常见陷阱

### QueryParam 字段遮蔽（高频陷阱）

自定义 QueryParam 继承 `AuthPageQueryParam` / `AuthQueryParam` 时，**禁止**重新声明 `saasId` / `mchId` / `userId` / `userType` 字段及其 `@QueryMeta`/getter/setter。

- `uw-dao` 的 `QueryParamUtils.loadQueryParamMetaInfo` 会遍历整个继承链收集 `@QueryMeta`，子类与父类同名字段各生成一个条件：自动绑定写父类字段、`setXxx` 写子类字段，两条条件的取值来源不同，排查"WHERE 里为什么有两个 `saas_id`"非常绕。
- 如需新增权限维度（如 `groupId`），使用父类未占用的名称。

### 关键日志（CritLog）可靠性

`SysCritLogStorageService` 通过虚拟线程异步落库，应用关闭时 `@PreDestroy shutdown` 会调用 `awaitTermination(10s)` 等待未完成任务完成；超时则 `shutdownNow` 并打印告警。落库失败仅记录错误日志，不影响主流程。可通过 `uw.common.app.enableCritLog=false` 关闭。

### Nacos 依赖为可选

`CommonAppAutoConfiguration` 通过 `ObjectProvider` 注入 `NacosAutoServiceRegistration`，**未启用 Nacos 服务发现的应用（如非 cloud 应用、本地测试）也能正常装配**。优雅停机逻辑在无 Nacos 时自动跳过。

### i18n 资源覆盖

默认 `localeList` 仅包含 i18n 资源实际覆盖的 12 种语言（zh_CN/zh_TW/en/ja/ko/de/fr/it/es/ru/pt/ar）。`uw_common` 与 `uw_validate` 两套资源均已覆盖这 12 种。新增语言时需同步补充资源文件并扩展默认列表。

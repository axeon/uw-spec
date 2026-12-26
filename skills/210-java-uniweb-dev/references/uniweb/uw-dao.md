# uw-dao — 数据访问层

**Maven 坐标**: `pub.xili:uw-dao`
**入口包**: `uw.dao`
**配置前缀**: `uw.dao`

> 本文档与 `uw-dao` 源码严格对齐，所有方法签名、字段名均为真实 API。

## 最小配置

```yaml
uw:
  dao:
    conn-pool:
      root:
        driver: com.mysql.cj.jdbc.Driver
        url: jdbc:mysql://localhost:3306/mydb?useSSL=false&serverTimezone=Asia/Shanghai
        username: root
        password: secret
        min-conn: 1
        max-conn: 10
```

## AI 决策速查

| 我要做什么 | 用什么 | 关键约束 |
|-----------|--------|---------|
| 获取实例 | `DaoManager.getInstance()` | 每次返回新实例，勿作共享单例跨线程使用 |
| 拿 SQL 失败的原因（错误码、报错） | `DaoManager.getLatestErrors()`（静态） | 紧跟失败的 dao 调用、同一线程上取，最后一条是这次失败；见「取 SQL 失败原因」 |
| 保存 | `dao.save(entity)` | 先 `entity.setId(dao.getSequenceId(Class))`，再设 `createDate` |
| 批量保存 | `dao.save(List<Entity>)` | 单条 INSERT VALUES 多行 |
| 更新(主键) | `dao.update(entity)` | 差量更新：仅写 setter 触发过的字段；需先 `load` 再改 |
| 条件更新 | `dao.update(entity, QueryParam)` | entity 字段全量写入 SET，QueryParam 生成 WHERE |
| 按ID加载 | `dao.load(Class, id)` | 走**读库**（未配读库时回退写库）；加载后 `_IS_LOADED=true` |
| 分页列表 | `dao.list(Class, PageQueryParam)` | 参数是 `PageQueryParam` 子类，`$rt` 决定查数据 / 计数；见「Controller 分页列表」 |
| 取全部行(不加 limit) | `dao.list(Class, "SELECT * FROM t WHERE ...", params)` 或 `dao.list(Class, queryParam)`（`QueryParam` 子类） | 不分页、不计数、不看 `$rt` |
| SQL 分页 | `dao.list(Class, sql, params, startIndex, resultNum, autoCount)` | 不看 `$rt`，分页与计数全靠入参 |
| 条件取值/单行/更新/删除 | `dao.queryForObject(Class, queryParam)`、`dao.queryForValue(Class, queryParam)`、`dao.update(entity, queryParam)`、`dao.delete(Class, queryParam)` | WHERE 由 QueryParam 生成 |
| 查单条 | `dao.queryForObject(Class, QueryParam)` 或 `dao.queryForObject(Class, sql, params)` | 禁止 list + get(0) |
| 查计数值 | `dao.queryForValue(Long.class, "SELECT COUNT(*) ...", params)` | 包装类型 NULL 返回 null；禁止 list+size() |
| 查值列表 | `dao.queryForValueList(Class, "SELECT col ...", params)` | 多行单列 |
| 查行列结果 | `dao.queryForRowSet("SELECT ...", params)` | 弱类型 `PageRowSet`，灵活但无类型安全 |
| 执行DML | `dao.execute(sql, params)` | 返回影响行数 |
| 删除(主键) | `dao.delete(entity)` | 实体须已设主键 |
| 条件删除 | `dao.delete(Class, QueryParam)` | — |
| 序列ID | `dao.getSequenceId(Class)` | 插入前必须调用 |
| 批量更新 | `dao.beginBatchUpdate()` + `dao.beginTransaction()` | **必须先开事务** |

**SaaS多租户安全规则**：仅当实体表含 `saas_id` 时适用。load/list 默认不自动带 saasId 过滤，需在 QueryParam 中显式声明 `@QueryMeta(expr="saas_id=?")` 或用 `AuthIdQueryParam`。

**无数据时的返回值（重要，源自 `DaoManager` 源码）**：不同方法在"无数据/0 行"时返回语义不同，写判定逻辑前必须区分：

| 方法 | 无数据 / 0 行时 | 说明 |
|---|---|---|
| `load(Class, id)` | **`warn`**（`DATA_NOT_FOUND_WARN`，data=null） | 主键查不到 |
| `queryForObject(...)` / `queryForValue(...)` | **`warn`**（data=null） | 单条/标量查不到 |
| `list(...)` / `queryForList(...)` | **`success`**（空 `PageList`，非 null） | 列表为空仍是成功 |
| `execute(update/delete SQL)` 影响行数 < 1 | **`warn`**（data=effectedNum） | 0 行更新/删除 |
| `save(entity)` / `update(entity)` / `delete(entity)` 影响行数 < 1 | **`warn`** | 写入未生效 |

根因：`DaoManager.responseData(null)` 对 null 统一返回 `warnCode(DATA_NOT_FOUND_WARN)`；所有写操作在 `effectedNum < 1` 时也返回该 warn。

**判定方法选择（强制）**：`isNotSuccess()` 对 **warn 和 error 都为 true**。

| 业务语义 | 判定方法 |
|---|---|
| "查到走 A，查不到走 B（新建/判无重复）" | **`isError()`**（仅 error 才中断，warn 时 `getData()==null` 继续走新建分支） |
| "查不到=告知调用方数据不存在" | `isNotSuccess()` 或链式 `onSuccess`（warn 即"未找到"，合理回传） |
| 写操作"必须成功否则中止" | `isNotSuccess()` |

> **关键陷阱**：在"查无数据需要新建"的分支误用 `isNotSuccess()`，warn 会被当成失败直接 return，**新建分支永远走不到**（如任务首次注册：库里本就没记录→queryForObject 返 warn→误判失败→永远注册不进去，id 恒为 0）。凡 `load`/`queryForObject`/`execute` 后跟 `if (查到) {...} else {新建}` 结构的，判定必须用 `isError()`。

## 两个入口：DaoManager vs DaoFactory

> **推荐 `DaoManager`**。`DaoFactory` 为传统入口，仅供历史代码兼容，新代码统一用 `DaoManager`。

| 对比项 | `DaoManager`（推荐） | `DaoFactory`（传统，不推荐） |
|--------|--------------|--------------|
| 获取 | `DaoManager.getInstance()` | `DaoFactory.getInstance()` |
| 返回 | `ResponseData<T>` | 直接返回值 |
| 异常 | 封装在 ResponseData 中 | 抛 `TransactionException` |
| 更新0行 | `ResponseData.warn(DATA_NOT_FOUND_WARN)` | 返回 `0` |
| 异常提示 | 非 dev/debug/test 环境只返回固定错误文案，不泄漏 SQL；dev/debug/test 环境提示语带完整堆栈。需要原因时用 `DaoManager.getLatestErrors()` | 抛异常含完整信息 |
| 事务/批量 | `dao.beginTransaction()` / `dao.beginBatchUpdate()` | `dao.beginTransaction()` |
| 适用 | Controller/Service/Helper（推荐） | 历史代码、细粒度异常控制 |

两者均**每次 getInstance() 返回新实例**，持有独立的事务/批量状态，禁止作为共享 Bean 跨线程使用。

## DaoManager 核心方法

> **包路径**：`uw.dao.DaoManager`，构造：`DaoManager.getInstance()`

| 方法 | 返回类型 | 说明 |
|------|---------|------|
| `getSequenceId(Class<?>)` | long | 分布式序列（实体类名） |
| `getSequenceId(String seqName)` | long | 自定义序列名 |
| `save(T entity)` | `ResponseData<T>` | 单条保存 |
| `save(List<T>)` | `ResponseData<List<T>>` | 批量保存 |
| `update(T entity)` | `ResponseData<T>` | 主键差量更新 |
| `update(T entity, QueryParam)` | `ResponseData<Integer>` | 条件更新 |
| `delete(T entity)` | `ResponseData<Integer>` | 删除 |
| `delete(Class<T>, QueryParam)` | `ResponseData<Integer>` | 条件删除 |
| `load(Class<T>, Serializable id)` | `ResponseData<T>` | 按主键加载 |
| `list(Class<T>, String sql)` / `list(Class<T>, String sql, Object[])` | `ResponseData<PageList<T>>` | 全部行，不分页、不计数、不看 `$rt` |
| `list(Class<T>, String sql, int startIndex, int resultNum[, boolean autoCount])` | `ResponseData<PageList<T>>` | 手给分页参数，不看 `$rt` |
| `list(Class<T>, PageQueryParam)` | `ResponseData<PageList<T>>` | **分页列表用这个**，按 `$rt` 查数据 / 计数 |
| `queryForObject(Class<T>, String sql, Object[])` | `ResponseData<T>` | 查单条 |
| `queryForObject(Class<T>, QueryParam)` | `ResponseData<T>` | QueryParam查单条 |
| `queryForValue(Class<T>, String sql, Object[])` | `ResponseData<T>` | 查标量值 |
| `queryForValueList(Class<T>, String sql, Object[])` | `ResponseData<List<T>>` | 查值列表 |
| `queryForRowSet(String sql, Object[])` | `ResponseData<PageRowSet>` | 查行列结果 |
| `queryForList(...)` | `ResponseData<PageList<T>>` | list() 的别名重载集，语义相同 |
| `update(T entity, QueryParam)` | `ResponseData<Integer>` | 条件更新（WHERE 由 QueryParam 生成） |
| `queryForValue(Class<T>, QueryParam)` / `queryForValueList(Class<T>, QueryParam)` | `ResponseData<T>` / `ResponseData<List<T>>` | 标量 / 值列表，须先设 `SELECT_SQL` |
| `execute(String sql, Object[])` | `ResponseData<Integer>` | 执行DML |
| `getLatestErrors()`（静态） | `List<Throwable>` | 取走当前线程上报错的 dao 调用的原始异常，见「取 SQL 失败原因」 |

> 所有方法均支持 `String connName` 首参重载（指定数据源）与 `String tableName` 重载（指定分表）。
> `queryForList` 是 `list` 的语义别名，16 个重载完全委托到对应 `list`。

## 链式调用设计（ResponseData）

DaoManager 所有方法返回 `ResponseData<T>`（来自 `uw-common`），支持链式后处理。Controller 可直接 `return dao.xxx()`。

**设计理念**：
- **零中间变量**：`return dao.list(Class, param)` 直接返回前端
- **链式后处理**：`onSuccess` / `onError` / `onWarn` / `onNotSuccess` 在返回前做额外操作
- **自动短路**：链中任一步非 success，后续 `onSuccess` 自动跳过，不会 NPE

### 直接返回模式

```java
@GetMapping("/list")
public ResponseData<PageList<User>> list(UserQueryParam param) {
    return dao.list(User.class, param);
}

@GetMapping("/load")
public ResponseData<User> load(long id) {
    return dao.load(User.class, id);
}

@PostMapping("/save")
public ResponseData<User> save(@RequestBody User user) {
    user.setId(dao.getSequenceId(User.class));
    user.setCreateDate(SystemClock.nowDate());
    return dao.save(user);
}
```

### 链式后处理模式

```java
// 保存成功后清缓存（Function 形式可转换返回类型）
@PostMapping("/save")
public ResponseData<User> save(@RequestBody User user) {
    user.setId(dao.getSequenceId(User.class));
    user.setCreateDate(SystemClock.nowDate());
    return dao.save(user).onSuccess(saved -> {
        FusionCache.invalidate(User.class, saved.getId());
    });
}

// 条件更新 + 日志（Consumer 形式）
@PostMapping("/enable")
public ResponseData<Integer> enable(long id) {
    return dao.load(User.class, id).onSuccess(user -> {
        user.setState(CommonState.ENABLED.getValue());
        user.setModifyDate(SystemClock.nowDate());
        dao.update(user);
    });
}
```

### 链式数据组装（父子表联查）

```java
@GetMapping("/listEx")
public ResponseData<PageList<OrderEx>> listEx(OrderQueryParam param) {
    return dao.list(OrderEx.class, param).onSuccess(orders -> {
        if (orders.isEmpty()) return;
        long[] ids = orders.stream().mapToLong(OrderEx::getId).toArray();
        String inSql = "SELECT * FROM order_item WHERE order_id IN ("
            + StringTools.buildPlaceholders(ids.length) + ")";
        dao.list(OrderItem.class, inSql, ids).onSuccess(items -> {
            Map<Long, List<OrderItem>> itemMap = items.stream()
                .collect(Collectors.groupingBy(OrderItem::getOrderId));
            orders.forEach(o -> o.setItemList(itemMap.getOrDefault(o.getId(), List.of())));
        });
    });
}
```

## DataEntity 接口与差量更新

> **包路径**：`uw.dao.DataEntity`

实体类须实现此接口 + `@TableMeta` + `@ColumnMeta`，并声明两个 `transient` 字段以支持差量更新。

| 接口方法 | 返回类型 | 说明 |
|---------|---------|------|
| `ENTITY_TABLE()` | String | 表名 |
| `ENTITY_NAME()` | String | 实体名称（日志用） |
| `ENTITY_ID()` | Serializable | 主键值 |
| `GET_UPDATED_INFO()` | DataUpdateInfo | 字段变更信息 |
| `CLEAR_UPDATED_INFO()` | void | 清除变更信息 |

**差量更新机制**：
1. 框架 `load` 后反射置 `_IS_LOADED=true`
2. 此后每次 setter 调用 `DataUpdateInfo.addUpdateInfo(info, "col", oldVal, newVal, _IS_LOADED)` 记录变更
3. `update(entity)` 仅对有变更的字段生成 `SET col=?`，未改字段不入 SQL
4. 非 load 来源（`_IS_LOADED=false`）的 entity，`addUpdateInfo` 不记录（初始赋值），update 时会写全部非主键字段

**实体类标准模板**：

```java
@TableMeta(tableName = "user", tableType = "table")
public class User implements DataEntity {

    // 框架 load 后置 true，触发差量更新；勿手动改
    private transient boolean _IS_LOADED;
    // 变更追踪，transient 防止序列化
    private transient DataUpdateInfo _UPDATED_INFO;

    @ColumnMeta(columnName = "id", primaryKey = true)
    private long id;

    @ColumnMeta(columnName = "user_name", dataSize = 50, nullable = false)
    private String userName;

    @ColumnMeta(columnName = "create_date")
    private Date createDate;

    @Override public String ENTITY_TABLE() { return "user"; }
    @Override public String ENTITY_NAME() { return "用户"; }
    @Override public Serializable ENTITY_ID() { return id; }
    @Override public DataUpdateInfo GET_UPDATED_INFO() { return _UPDATED_INFO; }
    @Override public void CLEAR_UPDATED_INFO() { _UPDATED_INFO = null; }

    public User setUserName(String userName) {
        // 第5个参数 _IS_LOADED 控制：load 后才追踪变更
        this._UPDATED_INFO = DataUpdateInfo.addUpdateInfo(_UPDATED_INFO, "user_name", this.userName, userName, _IS_LOADED);
        this.userName = userName;
        return this;
    }
    // 其他 getter/setter 同理
}
```

> `@ColumnMeta.columnName` 大小写不敏感：框架内部统一用小写做列名匹配，无论注解写大写小写都能正确映射。

## QueryParam / PageQueryParam

> **包路径**：`uw.common.dto.QueryParam` / `uw.common.dto.PageQueryParam`（位于 uw-common）；鉴权系子类在 `uw.common.app.dto`（uw-common-app）；`@QueryMeta` 在 `uw.dao.annotation`（uw-dao）。

查询参数是"把筛选、排序、分页写成类型化对象，由 uw-dao 生成 `WHERE`/`ORDER BY`/分页"的唯一机制：条件全部参数化、排序列走白名单、分页与计数由框架按 `$rt` 执行。**能用 QueryParam 表达的查询不要手拼 WHERE。**

### 类体系与选型

```
QueryParam<Self>                      不分页：queryForObject / update / delete 的条件；用 SELECT_SQL 后可查任意 SQL
├── PageQueryParam                    分页：list / queryForList；链式方法返回 PageQueryParam（不是子类）
├── IdQueryParam                      id / ids
│   └── IdStateQueryParam             + state / states / stateGte / stateLte / stateGt / stateLt
└── AuthQueryParam                    + saasId / mchId / userId / userType（无参构造自动绑定 saasId）
    ├── AuthPageQueryParam            分页版
    ├── AuthIdQueryParam              Auth + id / ids
    │   └── AuthIdStateQueryParam     + state / states / stateGte / stateLte / stateGt / stateLt
    ├── SysCritLogQueryParam          关键操作日志（分页）
    └── SysDataHistoryQueryParam      数据历史（分页）
```

| 我要做什么 | 用什么 | 说明 |
|-----------|--------|------|
| Controller 分页列表 | 生成的 `XxxQueryParam`（或 `AuthPageQueryParam` 子类）+ `dao.list(Class, queryParam)` | 见下节，**强制** |
| 按主键取一行（无 saas_id 的表） | `dao.queryForObject(Class, new IdStateQueryParam(id, 0, 1))` | 带 state 限定；只按 id 用 `new IdQueryParam(id)`；无 state 要求直接 `dao.load(Class, id)` |
| 按主键取 SaaS 实体的一行 | `dao.queryForObject(Class, new AuthIdStateQueryParam(saasId, id, state))` | 自动拼 `id=? and state=? and saas_id=?`，不手写 SQL |
| 按条件取一行 | `dao.queryForObject(Class, queryParam)` | 生成 SQL 后自动加 `limit 1` |
| 条件更新 / 条件删除 | `dao.update(entity, queryParam)` / `dao.delete(Class, queryParam)` | WHERE 由 QueryParam 生成 |
| 服务端临时追加筛选 | `ADD_EXT_COND*` / `ADD_SORT` / `SELECT_SQL` | 网络传不进来，只能代码里设 |

构造器两类语义不同：**无参构造**（`AuthQueryParam` / `AuthPageQueryParam` 及调用 `bindSaasId()` 的重载）从登录令牌取 saasId，依赖鉴权上下文，只能在 Controller 或已有令牌的调用链里用；**带 saasId 的构造器**只是普通赋值，Helper、定时任务、RPC 里都能用。

### Controller 分页列表（强制）

**分页列表接口的参数类型必须是 `PageQueryParam` 的子类，查询走 `dao.list(Class, queryParam)`。** 不用零散 `@RequestParam` 接筛选条件再手拼 SQL，也不在 Controller 里自己取 `START_INDEX()`/`RESULT_NUM()` 再把计数写死。

`$rt`（`REQUEST_TYPE`，默认 1）的三种语义：

| `$rt` | 含义 | 是否查数据 | 是否计数 | 响应 |
|------|------|-----------|---------|------|
| `0` | 仅计数 | 否（框架短路，不执行数据查询） | 是 | `list=[]`、`size=0`、`sizeAll=总数` |
| `1` | 仅数据（默认） | 是 | 否 | `list=当页数据`、`sizeAll=0` |
| `2` | 数据 + 计数 | 是 | 是 | `list=当页数据`、`sizeAll=总数` |

前端 `useCrud` 的约定：首次加载先发 `$rt=1`，不满一页时直接用 `size` 当总数，满了再发 `$rt=0` 取 `sizeAll`；ES 日志类页面配 `isCombinedFetch`，固定发 `$rt=2` 一次取回。后端只要如实按 `$rt` 执行，两种前端都成立。

**只有接收 `PageQueryParam` 的重载才处理 `$rt`**：

| 重载 | 分页 | 计数 | 处理 `$rt` |
|------|------|------|-----------|
| `dao.list(Class, PageQueryParam)`（及带 `tableName` / `connName` 的同族）、`queryForList` 同族 | 是 | 随 `$rt` | **是** |
| `dao.queryForRowSet(QueryParam)` | 是（是 `PageQueryParam` 时） | 随 `$rt`（`$rt=0` 不短路） | 部分 |
| `dao.list(Class, sql)` / `dao.list(Class, sql, params)` | **否，返回全部行** | 否 | 否 |
| `dao.list(Class, sql, startIndex, resultNum[, autoCount])` | 是 | 取决于 `autoCount` | 否 |

SQL 版重载里没有 `PageQueryParam`，`$rt` 无从生效。**生成代码之外的 SQL 版列表调用，绝大多数是想分页却漏了分页参数**（返回全表且 `sizeAll=0`，分页器显示"共 0 条"）。

**筛选条件无法用 `@QueryMeta` 表达、必须手拼 SQL 时**（动态表名、跨表子查询、按参数增减整段条件），照样接收 `PageQueryParam`，自己按 `$rt` 分流：

```java
public ResponseData<PageList<Xxx>> list(String name, PageQueryParam pageQueryParam) {
    StringBuilder sql = new StringBuilder("select * from t_xxx where 1=1");
    List<Object> params = new ArrayList<>();
    if (StringUtils.isNotBlank(name)) {
        sql.append(" and name like ?");
        params.add(name);
    }
    //仅计数（$rt=0）：与 dao.list(Class, queryParam) 的短路语义对齐，不查数据
    if (pageQueryParam.CHECK_ONLY_COUNT()) {
        return dao.queryForValue(Integer.class, "select count(1) from (" + sql + ") must_alias", params.toArray())
                .onSuccess(size -> {
                    return ResponseData.success(new PageList<>(null, pageQueryParam.START_INDEX(), pageQueryParam.RESULT_NUM(), size == null ? 0 : size));
                });
    }
    sql.append(" order by id desc");
    //计数随 $rt（$rt=1 只取数据、$rt=2 数据带总数），不得写死 true
    return dao.list(Xxx.class, sql.toString(), params.toArray(), pageQueryParam.START_INDEX(), pageQueryParam.RESULT_NUM(),
            pageQueryParam.CHECK_AUTO_COUNT());
}
```

先分流再追加 `order by`（计数子查询不需要排序）。参考实现：`MwActivityController.list`（uw-ops-center）、`MydbDataSchemaController`（uw-mydb-center，分表 UNION）、`ShardingTableUtils.listShardUnion`（uw-dao，跨分表分页管线，自带仅计数短路）。

**`PageList` 响应字段**：`list`（数据）、`size`（当页条数）、`sizeAll`（总数）、`startIndex`、`resultNum`、`page`、`pageCount`。`list` 恒为数组（无数据是 `[]`），`sizeAll` 只在计数时非零。

### @QueryMeta 表达式

字段为 `null` 时该条件不出现（唯一的开关就是 null / 非 null）。表达式里的占位符按下面的规则绑定：

| 表达式 | 字段类型 | 生成的条件 | 说明 |
|--------|---------|-----------|------|
| `"col=?"` | 任意 | `and col=?` | 等值 |
| `"col<>?"` / `"col>?"` / `"col>=?"` / … | 数值 / 日期 | `and col>=?` | 范围比较 |
| `"col like ?"` | String | `and col like ?` | 模糊，规则见下节 |
| `"col in (?)"` | 数组 / `List` | `and col in (?,?,?)` | 值个数多于占位符时自动展开占位符 |
| `"col between ? and ?"` | 长度 2 的数组 | `and col between ? and ?` | 区间 |
| `"c1 like ? or c2 like ?"` | String | 同一个值绑定到每个占位符 | 多列 OR |
| `"create_date >= ? and create_date <= ?"` | 单值 | 同一个值绑定两次 | — |
| `"state>=0"` | 任意 | `and state>=0` | 无占位符：字段非 null 即生效 |

生成规则（`QueryParamUtils.parseQueryParam`）：

- 主体是 `SELECT_SQL`；没设则取实体的 `select * from 表名`（分表时用 `tableName` 重载）。
- 之后恒接 ` where 1=1`，再把各条件依次接上，所以每个条件都要写成 `and` 可接的形式（表达式自带 `and` 时结果会出现 `and and`）。
- 条件顺序：先本类的 `@QueryMeta` 字段、再父类的（沿继承链向上），最后是 `EXT_COND_MAP`，**`EXT_COND_SQL` 永远在最后**（要覆盖前面条件的 `or` 逻辑只能写在这里）。
- 多个条件之间恒为 `and`；需要 `or` 就写进同一个表达式（`(a=? or b=?)`）。

### like 规则

- 通配符由调用方给（前端 `request/params.ts` 对白名单关键字字段自动包成 `%值%`；Java 调用方自己拼 `%`），框架不加。
- **值长度 ≤ `LIKE_QUERY_PARAM_MIN_LEN`（默认 3）时，`like` 自动降级为 `=`，并去掉值里的 `%`**（`%ab%` 长度 4 仍是 like，`%a%` 长度 3 变成 `= 'a'`）。目的是让短关键词走索引。
- `LIKE_QUERY_ENABLE(false)`：该参数对象里所有 `like` 一律降级为 `=`（同样去掉 `%`），用于精确匹配场景。

### 集合与空值

- `in (?)` 的值是数组或 `List` 时按实际个数展开占位符；**空数组 / 空 `List` 不展开，会留下一个没有值的 `?`，执行时参数个数不符报错**——调用前先判空（空集合语义上是"查不到任何行"，应直接返回空结果，不要带这个条件去查）。
- 单值的占位符多于 1 个时（`between ? and ?` 给了标量），同一个值重复绑定。
- `ADD_EXT_COND(expr, null)` / `ADD_EXT_COND_PARAM(col, null)` 的值是 null 时该条件被跳过，可以直接写 `queryParam.ADD_EXT_COND_PARAM("state", state)` 而不用先判 state 是否为 null。

### 附加条件（只能代码里设，网络传不进来）

| 方法 | 作用 | 备注 |
|------|------|------|
| `SELECT_SQL(String)` | 替换主体 SQL | 数据源按 SQL 里的表名路由；`queryForValue(Class, QueryParam)` / `queryForValueList(Class, QueryParam)` 没有实体参数，**必须先设 `SELECT_SQL`** |
| `ADD_EXT_COND(String expr, Object value)` | 参数化条件，如 `"create_date>=?"` | 同一个表达式只能有一个值：**再次用相同表达式调用是覆盖，不是追加** |
| `ADD_EXT_COND_PARAM(String col, Object value)` | 等值条件，等价 `ADD_EXT_COND(col + "=?", value)` | — |
| `ADD_EXT_COND_SQL(String sql)` | 无参数的条件片段，多次调用以 `and` 连接 | 片段里不要以 `and` 开头 |
| `CLEAR_EXT_COND_SQL()` / `CLEAR_EXT_COND_MAP()` | 清除附加条件 | — |

值只能走 `?` 绑定。确需拼进 SQL 的只有表名、列名这类**不由请求决定的**标识符；来自请求的值一律经 `?` 绑定。

### 排序

- 子类覆写 `ALLOWED_SORT_PROPERTY()`，返回 `Java 属性名 → 列名` 的映射；**不覆写就没有任何排序**（`$sn` 被静默忽略），映射里没有的排序名也直接跳过——这是防排序注入的白名单，列名只能写在这里。
- 代码里：`queryParam.ADD_SORT("createDate", QueryParam.SORT_DESC).ADD_SORT("id", QueryParam.SORT_ASC)`，生成 `order by create_date desc, id asc`；`CLEAR_SORT()` 清除（用来强制固定排序）。
- 排序追加在整条 SQL 的最后；手拼 SQL 时自己写 `order by`，排序列不得来自请求。

### 鉴权字段的自动绑定

`saasId` / `mchId` / `userId` / `userType` 四个字段是**筛选条件**（`@QueryMeta`），不是自动生效的隔离：

- `Auth*QueryParam` 的无参构造只做一件事：当前用户类型是 C 端或 SaaS 端（`GUEST`、`SAAS`、`MCH`）时，把令牌里的 saasId 写进**父类声明的** `saasId` 字段；平台侧（`RPC`、`ROOT`、`OPS`、`ADMIN`）不写，**看全部数据**。
- `mchId` / `userId` / `userType` 不自动绑定，需要时调 `bindMchId()` / `bindUserId()` / `bindUserType()`，或用 `setXxx(...)` 显式赋值。
- 无鉴权上下文（单测、定时任务）里调无参构造会抛 `UnsupportedOperationException`，用带 saasId 的构造器。
- 自定义类继承 `Auth*QueryParam` 后**禁止重新声明这四个字段**。uw-dao 沿继承链收集 `@QueryMeta`，父子类同名字段各算一个条件：自动绑定写的是父类字段，而 `setSaasId` 只写子类字段，SaaS 端用户访问时会出现 `saas_id=令牌的` 与 `saas_id=请求的` 两个条件（子类字段为 null 时才不出现），排查"为什么多了一个 saas_id 条件"非常绕。需要按 saasId 筛选的平台侧列表，继承 `PageQueryParam` 后自己声明 `saasId`（不自动绑定，纯筛选条件），不要既继承 `Auth*` 又重新声明。
### HTTP 绑定与 RPC 客户端传参

- 服务端：Spring 按方法参数绑定，别名靠 setter 名——`set$pg` / `set$rn` / `set$si` / `set$rt` / `set$sn(String...)` / `set$st(Integer...)`，业务字段走各自的 setter（`setUserName` 等）。数组类字段前端传逗号串（`states=0,-1`）。
- 客户端：`QueryParamHelper.buildUriWithParams(url, queryParam)` 把参数对象展开成查询串。**自动剔除 `saasId` / `userId` / `mchId` / `userType` 与内部字段**——这些由被调方按它自己的令牌重新绑定，调用方设了也不会传出去；需要传时用 RPC 接口自己的显式参数。数组与 `List` 按同名多值展开（`ids=1&ids=2`）。

### 陷阱清单

| 陷阱 | 正确做法 |
|------|---------|
| 分页接口手拼 SQL，计数写死 `true`、不看 `$rt` | 接收 `PageQueryParam`，`CHECK_ONLY_COUNT()` 时只跑 count，计数传 `CHECK_AUTO_COUNT()` |
| 用 `dao.list(Class, sql, params)` 当分页列表 | 它返回全部行且不计数；分页用 `dao.list(Class, queryParam)` 或带上 `startIndex` / `resultNum` |
| 分页查询类没覆写 `ALLOWED_SORT_PROPERTY()` | 前端传了 `$sn` 也无效；补上映射 |
| `in (?)` 传空数组 | 先判空，空集合直接返回空结果 |
| `ADD_EXT_COND` 用同一表达式追加多个值 | 相同表达式是覆盖；多值用数组 / `List` 配 `in (?)` |
| `extends PageQueryParam<Self>` | `PageQueryParam` 不是泛型类，写成 `extends PageQueryParam`；链式 `PAGE()` / `RESULT_NUM()` / `ADD_SORT()` 返回的是 `PageQueryParam`，要继续调子类方法就分开写 |
| 生成类里 `extends PageQueryParam` 后写 `queryParam.PAGE(2).userName("x")` | 同上，链不到子类方法；改用 setter |
| 以为 `Auth*QueryParam` 会自动隔离 mchId / userId | 只自动绑定 saasId，且平台侧用户不绑；其余显式 `bind*()` |
| Helper 里用无参构造的 `Auth*QueryParam` | 无令牌会抛异常；用带 saasId 的构造器或 `AuthIdStateQueryParam(saasId, id, state)` |
| `queryForValue(Class, queryParam)` 不设 `SELECT_SQL` | 生成的 SQL 没有主体；先 `SELECT_SQL("select count(1) from t")` |
| 以为不设排序时结果按 id 倒序 | 没有排序就没有顺序保证；要固定顺序就 `ADD_SORT` 或手写 `order by` |

## 批量更新（BatchUpdateManager）

> **包路径**：`uw.dao.BatchUpdateManager`，获取：`dao.beginBatchUpdate()`

⚠️ **批量更新必须在事务中运行**：`beginBatchUpdate()` 前必须先 `beginTransaction()`，否则
`PreparedStatement` 处于 autoCommit，addBatch 数据被立即提交，框架抛 `TransactionException`。

| 方法 | 说明 |
|------|------|
| `setBatchSize(int)` | 每批条数（默认 100），满则自动 executeBatch |
| `getBatchList()` | 待执行 SQL 列表 |
| `submit()` | 提交剩余批次，返回 `Map<SQL, List<行数>>` |

```java
DaoManager dao = DaoManager.getInstance();
TransactionManager tx = dao.beginTransaction();      // 必须先开事务
BatchUpdateManager batch = dao.beginBatchUpdate();
batch.setBatchSize(500);
try {
    for (User u : userList) {
        dao.save(u);   // 框架自动判批量模式，等价 addBatch
    }
    batch.submit();
    tx.commit();
} catch (Exception e) {
    tx.rollback();
    throw e;
}
```

> MySQL 连接 URL 须加 `rewriteBatchedStatements=true` 才能真正合并批处理。
> `submit()` 后 batchSize 重置为默认值 100，连续批量提交需重新 setBatchSize。

## 序列发号（SequenceFactory）

> **包路径**：`uw.dao.SequenceFactory`（统一入口）

```java
long id = SequenceFactory.getSequenceId(User.class);      // 序列名 = 类名
long id2 = SequenceFactory.getSequenceId("order_seq");   // 自定义序列名
long cur = SequenceFactory.getCurrentId("order_seq");    // 查看当前号（不消耗）
```

**实现选择**（自动）：配置了 `uw.dao.redis` 且 Redis 可用时用 `FusionSequenceFactory`（Redis 段缓存，高吞吐），
否则用 `DaoSequenceFactory`（DB 乐观锁）。Redis 故障/未初始化时自动降级到 DB 实现，保证发号不中断。

**getCurrentId 语义**：返回"最近已发号"，非 DB 真值；未初始化返回 0。仅用于观测，不可作为下一待发号或业务判断。

**DB 表**（`sys_seq`）：`seq_name / seq_id / seq_desc / increment_num / create_date / last_update`。
`increment_num` 越大 DB 访问越少（tps ≈ increment_num × 100），但宕机会留更大空档。

## 多数据源路由

框架据 SQL 中**表名前缀**路由到连接池，SELECT→读池，INSERT/UPDATE/DELETE/REPLACE/MERGE/CREATE→写池：

```yaml
uw:
  dao:
    conn-route:
      root:
        write-pools: [root]
        read-pools: [root]
      list:
        order_:
          write-pools: [order-write]
          read-pools: [order-read]
```

- `order_` 前缀匹配 `order_2024`、`order_item` 等
- 未配 read-pools 时读操作自动回退 write-pools
- 手动指定：`dao.load("order-write", User.class, id)` 等所有方法均有 connName 首参重载

## 分表（Table Sharding）

```yaml
uw:
  dao:
    table-shard:
      log_access:
        shard-type: date       # date | id
        shard-rule: day        # date: day/month/year；id: 每片ID数（整数）
        auto-gen: true         # 后台每小时预建当天+次日分表
```

```java
String table = ShardingTableUtils.getTableNameByDate("log_access", new Date());  // log_access_20240101
String table2 = ShardingTableUtils.getTableNameById("user_profile", 1500000L);   // user_profile_1
dao.save(log, table);
```

### 跨分表 UNION 查询（ShardingTableUtils）

| 我要做什么 | 用什么 | 关键约束 |
|-----------|--------|---------|
| 表名推导 | `getTableNameByDate(name, date)` / `getTableNameById(name, id)` | day/month/year 规则由配置定 |
| 跨分表 UNION（**确知全部分表存在**） | `unionAllShards(name, start, end, innerSelect, params, extraCond, extraCondParams)` | 盲拼窗口内全部分表名——引用缺失历史分表（升级首月/保留清理后）整条 1146 |
| 分表存在性探测 | `getExistingShards(tableName)` | **一次 `show tables like '基名\_%'` 整体拉取**，绝不逐表探测；探测失败返回 null |
| 窗口内实际存在的分表 | `getExistingShards(tableName, start, end)` | 窗口推导+一次探测过滤；当期窗口（全落当期分表且自动预建）免探测短路；未配置分片直返基表名 |
| 按表名清单拼 UNION | `unionShards(tables, start, end, innerSelect, params, extraCond, extraCondParams)` | 纯拼装（不探测）；每表全窗口过滤 create_date 与逐表 clamp 等价（分表只存自身日期段数据）；tables 空数组由调用方短路 |
| 跨分表分页查询管线 | `listShardUnion(entityClass, tableName, selectColumns, queryParam, start, end)` | 探测+过滤+UNION+动态条件/排序白名单/分页+仅计数短路；窗口无存在分表返回空分页 |

```java
// 常态：分页统计查询（存在性过滤 + 分页一步到位）
return ShardingTableUtils.listShardUnion(OpsRedisStats.class, "ops_redis_stats",
        STATS_SELECT_COLUMNS, queryParam, start, end);

// 自组 SQL（趋势线等）：探测一次 + 拼装
String[] tables = ShardingTableUtils.getExistingShards("ops_rabbit_stats", start, end);
List<Object> params = new ArrayList<>();
String union = ShardingTableUtils.unionShards(tables, start, end, STATS_SELECT_COLUMNS, params, extraCond, condParams);
```

## SQL 执行统计

```yaml
uw:
  dao:
    sql-stats:
      enable: true
      sql-cost-min: 100      # 仅记录 >=100ms 的慢SQL
      data-keep-days: 100    # 按天分表，自动清理超期表
```

写入 `dao_sql_stats_yyyyMMdd`，后台每30s批量写、每天清理超期分表。代码内调试：

```java
DaoManager dao = DaoManager.getInstance();
dao.enableSqlExecuteStats();
// ... 执行操作 ...
dao.getSqlExecuteStatsList().forEach(s -> log.info(s.genFullSqlInfo()));
dao.disableSqlExecuteStats();
```

## Helper 使用示例

```java
// Helper 风格（纯静态工具类，禁止 @Service/@Component）
public class UserHelper {
    private static final DaoManager dao = DaoManager.getInstance();

    public static ResponseData<User> createUser(User user) {
        user.setId(dao.getSequenceId(User.class));
        user.setCreateDate(SystemClock.nowDate());
        return dao.save(user);
    }

    public static ResponseData<User> updateUser(User user) {
        user.setModifyDate(SystemClock.nowDate());
        return dao.update(user);
    }

    public static ResponseData<PageList<User>> listByStatus(int status) {
        return dao.list(User.class, "SELECT * FROM user WHERE status=?", new Object[]{status});
    }

    public static ResponseData<Long> countByStatus(int status) {
        return dao.queryForValue(Long.class,
            "SELECT COUNT(*) FROM user WHERE status=?", new Object[]{status});
    }
}
```

## 事务管理

`TransactionManager` 与 Spring 事务体系独立。DaoManager 已委派事务 API，直接调用即可：

```java
DaoManager dao = DaoManager.getInstance();
TransactionManager tx = dao.beginTransaction();
try {
    dao.save(order);
    dao.save(orderItem);
    tx.commit();
} catch (Exception e) {
    tx.rollback();
    throw e;
}
```

隔离级别：`tx.setTransactionIsolation(TransactionManager.TRANSACTION_READ_COMMITTED)`
（仅显式调用后才应用到连接，未设置则保持驱动默认）。

## nacos 热更新（5.3.69）

`uw.dao.*` 原地重绑：连接路由（connRoute）/分表映射（tableShard）/环境标记即时生效（清路由缓存）；连接池参数（connPool）变更仅告警需重启；`UwDaoProperties`/`DaoPropertiesManager`（util 包）为属性与静态访问入口。

## 取 SQL 失败原因（`getLatestErrors`，5.3.82）

非 dev/debug/test 环境的 `ResponseData.msg` 恒为固定文案"数据库操作执行失败！"。后台程序需要失败原因时（如把原因写进业务记录），
在 dao 调用返回失败后取 `DaoManager.getLatestErrors()`，dao 调用的写法不变：

```java
ResponseData<Integer> r = dao.execute(connName, sql);
if (r.isError()) {
    List<Throwable> errors = DaoManager.getLatestErrors();   // 紧跟失败的 dao 调用、在同一线程上取
    Throwable err = errors.get(errors.size() - 1);            // 最后一条就是这次失败
    log.error("执行失败", err);                                  // 完整堆栈进日志
    String reason = err instanceof SQLException sql ? sql.getErrorCode() + ": " + sql.getMessage() : r.getMsg();
    return ResponseData.errorMsg("clone备份执行失败：" + reason);
}
```

| 关注点 | 语义 |
|---|---|
| 取到什么 | 驱动或连接池抛给 dao 的原始异常（带堆栈），即 `TransactionException` 的 cause；没有 cause 时是 dao 自己的异常（message 带连接池名、SQL 与参数） |
| 什么时候记 | 只有报错（`isError()`）的 dao 调用才记，warn（如影响 0 行）不记；每个报错的响应对应刚记下的一条 |
| 返回 | 按发生顺序的列表，可为空列表（不为 null），是副本；取走即清 |
| 记在哪 | 当前线程上。必须在执行 dao 调用的同一线程取；另起的线程、线程池里提交的任务取不到（虚拟线程记在虚拟线程自己身上） |
| 线程复用 | 线程池的线程上，此前没人取的失败会一并取到，取走后这个线程才干净。取之前不要隔着别人的代码（回调、拦截器）也在这个线程上跑 dao |
| 上限 | 每线程最多留 8 条，满了丢最早的；软引用持有，内存紧张时被回收，此时取到空列表 |
| 开销 | 只在失败路径上占内存（每条约 1~2 KB，取决于栈深），成功路径零开销 |

- **两种取法**：失败后立即取，最后一条就是这次失败；连续多条 dao 调用也可以都执行完再统一取（不超过 8 条时一条不丢）。
- **连接池建不起来**：最外层是连接池自己的异常（非 `SQLException`），驱动的报错在它的 cause 里，要沿异常链找 `SQLException`。
- **池取不到连接**：连接池抛的 `SQLException` 文案以连接池名开头，写进业务记录前去掉。
- **安全**：堆栈与 dao 自己异常的 message 会暴露类名、SQL 与参数，只用于记日志或按类型、错误码判断，不写进对外响应；
  写进业务记录的文本自己从异常里取（错误码、报错）。驱动报错原文可能带库账号名、主机、表名和它引用的一小段 SQL。
- **判定唯一键冲突**：取到的最后一条是 `SQLException` 且 `getErrorCode()==1062` 即唯一键冲突（非 dev 环境提示语是固定文案，不能靠 `msg` 判断）。


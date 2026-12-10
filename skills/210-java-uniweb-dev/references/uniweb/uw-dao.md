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
| 列表查询(QueryParam) | `dao.list(Class, QueryParam)` 或 `dao.queryForList(Class, QueryParam)` | QueryParam 仅限 Controller 层 |
| 列表查询(SQL) | `dao.list(Class, "SELECT * FROM t WHERE ...", params)` | SQL 以 SELECT * FROM 开头 |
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
| `list(Class<T>, String sql)` | `ResponseData<PageList<T>>` | SQL列表 |
| `list(Class<T>, String sql, Object[])` | `ResponseData<PageList<T>>` | 带参SQL列表 |
| `list(Class<T>, PageQueryParam)` | `ResponseData<PageList<T>>` | QueryParam列表 |
| `queryForObject(Class<T>, String sql, Object[])` | `ResponseData<T>` | 查单条 |
| `queryForObject(Class<T>, QueryParam)` | `ResponseData<T>` | QueryParam查单条 |
| `queryForValue(Class<T>, String sql, Object[])` | `ResponseData<T>` | 查标量值 |
| `queryForValueList(Class<T>, String sql, Object[])` | `ResponseData<List<T>>` | 查值列表 |
| `queryForRowSet(String sql, Object[])` | `ResponseData<PageRowSet>` | 查行列结果 |
| `queryForList(...)` | `ResponseData<PageList<T>>` | list() 的别名重载集 |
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

> **包路径**：`uw.common.dto.QueryParam` / `uw.common.dto.PageQueryParam`（位于 uw-common）

自定义查询参数类继承 `PageQueryParam<Self>`（带分页）或 `QueryParam<Self>`，用 `@QueryMeta` 标注查询字段。

**QueryParam 常量与链式方法**：

| 项 | 说明 |
|----|------|
| `SORT_NONE=0` / `SORT_ASC=1` / `SORT_DESC=2` | 排序常量 |
| `ADD_SORT(name, type)` | 链式追加排序（返回 self） |
| `SORT_NAME(String...)` / `SORT_TYPE(Integer...)` | 批量设排序 |
| `SELECT_SQL(String)` | 覆盖默认 `select * from table`（禁止网络传入） |
| `LIKE_QUERY_ENABLE(boolean)` | 开关 like 查询（默认 true） |
| `LIKE_QUERY_PARAM_MIN_LEN(int)` | like 最小长度（默认3，短于此转 = 查询） |
| `ADD_EXT_COND_SQL(String)` | 追加无参数 where 片段 |
| `ADD_EXT_COND(expr, value)` | 追加参数化 where（expr 含 `?`） |
| `ADD_EXT_COND_PARAM(col, value)` | 追加 `col=?` 等值条件 |
| `ALLOWED_SORT_PROPERTY()` | 覆盖：返回 `Java属性名 -> 列名` 映射（防排序注入） |

**PageQueryParam 分页字段**（HTTP 参数别名 `$pg/$rn/$si/$rt`）：

| 字段 | 别名 | 默认 | 说明 |
|------|------|------|------|
| `PAGE` | `$pg` | 1 | 页码（从1起） |
| `RESULT_NUM` | `$rn` | 10 | 每页条数 |
| `START_INDEX` | `$si` | 0 | 起始偏移（优先于 PAGE） |
| `REQUEST_TYPE` | `$rt` | 1 | 0=仅计数, 1=仅数据, 2=数据+计数 |

链式：`param.PAGE(2).RESULT_NUM(20).REQUEST_TYPE(PageQueryParam.REQUEST_ALL)`

**@QueryMeta 表达式**：

```java
@QueryMeta(expr = "user_name like ?")                 // LIKE（受最小长度保护）
@QueryMeta(expr = "status = ?")                       // 等值
@QueryMeta(expr = "create_date >= ?")                 // 范围
@QueryMeta(expr = "create_date >= ? and create_date <= ?")  // 双占位符，同一值绑定两次
@QueryMeta(expr = "id in (?)")                        // IN（List/数组自动展开占位符）
@QueryMeta(expr = "age between ? and ?")              // BETWEEN（长度2数组）
@QueryMeta(expr = "state >= 0")                       // 无占位符（字段非null即激活）
```

**QueryParam 定义示例**：

```java
public class UserQueryParam extends PageQueryParam<UserQueryParam> {

    @QueryMeta(expr = "user_name like ?")
    private String userName;

    @QueryMeta(expr = "status = ?")
    private Integer status;

    @QueryMeta(expr = "create_date >= ?")
    private Date createDateBegin;

    @QueryMeta(expr = "create_date <= ?")
    private Date createDateEnd;

    @Override
    public Map<String, String> ALLOWED_SORT_PROPERTY() {
        Map<String, String> map = new LinkedHashMap<>();
        map.put("createDate", "create_date");
        map.put("id", "id");
        return map;
    }
    // getter/setter ...
}
```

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


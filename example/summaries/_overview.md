# 项目架构讲解

## 模块概览

| 文件 | 职责 |
|------|------|
| `async_pool.ts` | 通用异步任务池，管理并发执行、优先级队列、自动重试 |
| `data_pipeline.py` | 数据处理管道，实现责任链模式，支持数据加载、清洗、转换、去重 |
| `server.go` | HTTP 服务端，实现基于令牌桶的速率限制中间件 |

## 跨文件调用关系

### 1. 核心关系：三个文件之间**无直接调用**

- **调用方** → **被调用方**：无
- **为什么不需要调用**：这三个文件是**独立可复用的基础设施组件**，分别解决不同领域的问题。`async_pool.ts` 管理异步并发，`data_pipeline.py` 处理数据流，`server.go` 提供 HTTP 服务。它们被设计为可以被任意上层业务代码引用，但彼此之间没有依赖。
- **耦合评估**：**零耦合**，这是理想的解耦状态。每个组件可以独立测试、独立部署、独立演进。

### 2. 隐式关系：三者通过**共同的数据契约**耦合

- **调用方** → **被调用方**：`data_pipeline.py` 的 `Record` 类型 → `async_pool.ts` 的 `Task` 类型 → `server.go` 的 `APIResponse` 类型
- **为什么存在隐式耦合**：虽然代码层面没有 import，但在实际业务场景中，这三个组件通常会串联使用：
  1. `server.go` 接收 HTTP 请求，解析出数据
  2. 将数据包装为 `Record` 传给 `data_pipeline.py` 处理
  3. 将处理结果包装为 `Task` 提交给 `async_pool.ts` 执行异步操作
  4. 最终返回 `APIResponse`
- **耦合评估**：**数据契约耦合**，属于可接受的弱耦合。但如果 `Record` 的字段结构发生变化，需要同步修改其他组件的解析逻辑。这种耦合可以通过引入共享的 protobuf/JSON Schema 来进一步解耦。

### 3. 内部调用关系：data_pipeline.py 的责任链模式

- **调用方** → **被调用方**：`Pipeline.run()` → `PipelineStep.process()` → 具体步骤的 `execute()`
- **为什么需要这个调用**：实现了**责任链模式**，每个步骤只关心自己的处理逻辑，通过链式调用组合成完整的数据处理流程。这种设计使得：
  - 可以动态增删处理步骤（如添加/移除去重）
  - 每个步骤可独立测试
  - 错误处理可以集中管理
- **数据如何流动**：`Record` 对象依次经过 `NullFilter → TypeCaster → Deduplicator → FieldMapper`，每个步骤要么返回修改后的 Record，要么返回 None（丢弃该记录）
- **耦合评估**：**低耦合**。每个步骤只依赖 `Record` 接口，不依赖具体步骤实现。新增步骤只需继承 `PipelineStep` 并实现 `execute()` 方法。

### 4. 内部调用关系：async_pool.ts 的事件驱动

- **调用方** → **被调用方**：`submit()` → `enqueue()` → `drain()` → `execute()`
- **为什么需要这个调用**：实现了**生产者-消费者模式**：
  - `submit()` 是生产者，将任务加入优先级队列
  - `drain()` 是调度器，控制并发数
  - `execute()` 是消费者，实际执行任务并处理重试
- **耦合评估**：**中等耦合**。`execute()` 方法同时负责执行任务、处理重试、触发事件，职责过重。如果任务执行逻辑需要变更（如增加超时控制），需要修改 `execute()` 方法。

### 5. 内部调用关系：server.go 的中间件模式

- **调用方** → **被调用方**：`main()` → `RateLimitMiddleware()` → `limiter.Allow()` → `gcLoop()`
- **为什么需要这个调用**：实现了**装饰器模式**，将速率限制逻辑与业务处理解耦。中间件在请求进入业务 handler 之前进行限流检查。
- **耦合评估**：**低耦合**。中间件只依赖 `RateLimiter` 接口，可以轻松替换为其他限流策略（如滑动窗口、漏桶）。

## 关键数据流

### 数据流 1: 从 HTTP 请求到异步任务执行

```
HTTP Request
  → server.go: RateLimitMiddleware 检查令牌桶
    → 如果超限，返回 429 Too Many Requests
    → 如果允许，进入业务 handler
      → 解析请求体，构造 Record 对象
        → data_pipeline.py: Pipeline.run() 处理 Record
          → NullFilter: 检查必填字段
          → TypeCaster: 转换字段类型
          → Deduplicator: 基于 key 去重
          → FieldMapper: 重命名字段
        → 处理后的 Record 包装为 Task
          → async_pool.ts: submit() 加入优先级队列
            → enqueue(): 按优先级插入
            → drain(): 检查并发数，取出任务
            → execute(): 执行异步操作
              → 成功: 触发 complete 事件
              → 失败: 重试（指数退避）或触发 failed 事件
  → 返回 APIResponse 给客户端
```

**为什么需要每一步**：
- 限流：防止恶意请求或突发流量打垮后端
- 数据清洗：确保下游处理的数据格式正确
- 去重：避免重复处理相同数据（如幂等性要求）
- 优先级队列：确保高优先级任务（如付费用户请求）优先处理
- 重试机制：处理临时性故障（如数据库连接超时）

### 数据流 2: 文件数据批量处理

```
CSV/JSONL 文件
  → data_pipeline.py: load_csv()/load_jsonl() 逐行读取
    → 每行数据包装为 Record 对象
      → Pipeline.run() 处理
        → 同上清洗流程
      → 清洗后的 Record 写入数据库/消息队列
  → 统计信息: summary() 输出处理结果
```

**为什么需要这个数据流**：这是离线批处理场景，与在线请求处理形成互补。`load_csv` 和 `load_jsonl` 作为数据源适配器，将不同格式的数据统一为 `Record` 对象，使得管道可以处理多种数据源。

## 架构评估

### 做得好的地方

1. **关注点分离**：三个组件分别处理并发控制、数据转换、网络服务，职责清晰
2. **可扩展性**：
   - `data_pipeline.py` 的责任链模式允许动态添加处理步骤
   - `async_pool.ts` 的优先级队列支持不同优先级的任务
   - `server.go` 的中间件模式可以轻松添加认证、日志等其他中间件
3. **错误处理**：
   - `async_pool.ts` 实现了指数退避重试
   - `data_pipeline.py` 的 `Record.add_error()` 保留了错误信息，便于调试
   - `server.go` 的限流返回明确的错误码
4. **资源管理**：
   - `async_pool.ts` 控制并发数，防止资源耗尽
   - `server.go` 的 `gcLoop()` 定期清理过期令牌桶，防止内存泄漏
   - `data_pipeline.py` 的 `Deduplicator` 使用滑动窗口控制内存

### 可以改进的地方

1. **循环依赖风险**：`async_pool.ts` 的 `execute()` 方法在失败时调用 `enqueue()` 重新入队，这可能导致**无限重试循环**。虽然 `maxRetries` 限制了次数，但如果 `maxRetries` 设置过大且任务持续失败，会导致队列无限增长。

2. **隐式依赖**：三个组件之间没有显式依赖，但实际使用时需要手动编排。建议引入一个**编排层**（如 `Orchestrator` 类）来管理组件间的协作。

3. **类型安全**：
   - `async_pool.ts` 使用 `unknown` 类型，丢失了类型信息
   - `data_pipeline.py` 的 `Record.payload` 是 `dict[str, Any]`，运行时可能出错
   - 建议使用泛型或 Pydantic 模型增强类型安全

4. **测试性**：
   - `server.go` 的 `gcLoop()` 使用 `time.Ticker`，难以单元测试
   - `async_pool.ts` 的 `delay()` 使用 `setTimeout`，测试时需要 mock 时间
   - 建议将时间依赖注入，便于测试

5. **配置管理**：硬编码了 `retryDelay: 1000ms`、`cleanup: 5min` 等参数，建议通过环境变量或配置文件管理

## 新人上手指南

### 从哪里开始看

1. **先看 `data_pipeline.py`**：这是最核心的组件，理解 `Record` 和 `PipelineStep` 的契约
2. **再看 `async_pool.ts`**：理解 `Task` 的生命周期和并发控制
3. **最后看 `server.go`**：理解如何将前两个组件串联起来

### 容易踩坑的地方

1. **`data_pipeline.py` 的 `Deduplicator` 内存泄漏**：
   - 如果 `window_size` 设置过大，`_seen` 字典会占用大量内存
   - 滑动窗口的清理策略（取中位数）可能导致某些 key 长期驻留
   - **建议**：使用 Redis 或数据库实现分布式去重

2. **`async_pool.ts` 的优先级反转**：
   - 低优先级任务可能被高优先级任务无限阻塞（饥饿）
   - 如果高优先级任务持续提交，低优先级任务永远得不到执行
   - **建议**：实现老化机制，提升等待时间过长的任务优先级

3. **`server.go` 的 `X-Forwarded-For` 信任问题**：
   - 直接信任客户端提供的 `X-Forwarded-For` 头，可能被伪造
   - 攻击者可以伪造 IP 绕过限流
   - **建议**：只信任反向代理（如 Nginx）添加的 `X-Real-IP` 头

4. **跨语言协作的序列化问题**：
   - TypeScript 和 Python 使用不同的 JSON 序列化方式
   - 日期格式、浮点数精度、特殊字符处理可能不一致
   - **建议**：定义共享的 JSON Schema，并使用对应的验证库

### 修改建议

- **如果要添加新功能**：先在 `data_pipeline.py` 中添加新的 `PipelineStep` 子类
- **如果要优化性能**：关注 `async_pool.ts` 的并发控制和 `Deduplicator` 的内存管理
- **如果要增加安全性**：修改 `server.go` 的 IP 提取逻辑，添加认证中间件
- **如果要增加可观测性**：在三个组件中添加结构化日志和指标收集
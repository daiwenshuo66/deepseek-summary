# async_pool.ts 模块摘要

## 模块职责
提供一个支持优先级排序、自动重试和并发控制的异步任务池，用于管理 Promise 的执行并发度。

## 依赖
- `events` (Node.js 内置) — 提供事件发射能力，用于通知任务完成/重试/失败

## 导出接口
- `class AsyncPool` — 异步任务池主类，继承 EventEmitter

## 函数与类型

### `interface Task<T = unknown>`
- **职责**：描述一个待执行的任务单元
- **关键字段**：
  - `id: string` — 唯一标识（使用 crypto.randomUUID）
  - `fn: () => Promise<T>` — 实际要执行的异步函数
  - `resolve/reject` — 用于将任务结果回传给 submit 返回的 Promise
  - `priority: number` — 优先级（数值越大优先级越高）
  - `retries: number` — 当前已重试次数
  - `maxRetries: number` — 最大允许重试次数

### `interface PoolOptions`
- **职责**：构造 AsyncPool 时的配置选项
- **关键字段**：
  - `concurrency: number` — 最大并发数
  - `maxRetries?: number` — 默认 3，单个任务最大重试次数
  - `retryDelay?: number` — 默认 1000ms，重试基础延迟

### `class AsyncPool extends EventEmitter`
- **职责**：管理异步任务的并发执行、优先级调度和自动重试
- **关键字段**：
  - `queue: Task[]` — 待执行任务队列
  - `running: number` — 当前正在执行的任务数
  - `concurrency/maxRetries/retryDelay` — 从 options 中读取的配置

- **关键方法**：

  - `submit<T>(fn: () => Promise<T>, priority = 0) -> Promise<T>`
    - **功能**：提交一个异步任务到池中执行，返回该任务的结果 Promise
    - **关键逻辑**：将 fn 包装成 Task 对象，包含 resolve/reject 回调，按优先级入队后触发 drain
    - **注意事项**：返回的 Promise 在任务成功/最终失败时才会 resolve/reject

  - `enqueue(task: Task) -> void`
    - **功能**：将任务按优先级插入队列
    - **关键逻辑**：使用 `findIndex` 找到第一个优先级低于当前任务的位置并插入，保持队列按优先级降序排列

  - `drain() -> void`
    - **功能**：尝试从队列中取出任务执行，直到达到并发上限或队列为空
    - **关键逻辑**：循环检查 `running < concurrency` 且队列非空，每次取出队首任务执行

  - `execute(task: Task) -> Promise<void>`
    - **功能**：执行单个任务，处理成功/失败/重试逻辑
    - **关键逻辑**：
      - 成功：调用 task.resolve 并发射 'complete' 事件
      - 失败且未达重试上限：递增 retries，发射 'retry' 事件，等待指数级延迟后重新入队
      - 失败且已达重试上限：调用 task.reject，发射 'failed' 事件
      - finally：减少 running 计数并调用 drain 以启动下一个任务

  - `delay(ms: number) -> Promise<void>`
    - **功能**：工具方法，返回一个在指定毫秒后 resolve 的 Promise

  - `get pending() -> number`
    - **功能**：返回当前队列中等待执行的任务数

  - `get active() -> number`
    - **功能**：返回当前正在执行的任务数

## 内部设计决策
1. **优先级队列使用线性插入而非二叉堆**：由于任务数量通常不大，线性插入的 O(n) 复杂度可接受，且实现更简单。高优先级任务会插入到队列前端，确保优先执行。
2. **重试延迟采用线性增长（retryDelay * retryCount）而非固定间隔**：给失败任务更多时间恢复，避免立即重试仍失败的情况，同时比指数退避更简单可控。
3. **Task 对象持有 resolve/reject 引用**：这是典型的“Promise 外部化”模式，使得 submit 返回的 Promise 可以在任务实际完成（或最终失败）时才被解决，而非在入队时。
4. **drain 在 execute 的 finally 中递归调用**：确保每次任务完成（无论成功/失败/重试）后都会尝试启动新任务，维持并发水位。
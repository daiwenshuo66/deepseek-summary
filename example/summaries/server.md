# server.go 模块摘要

## 模块职责
实现一个基于令牌桶算法的 HTTP 速率限制中间件，用于保护后端服务免受请求洪泛攻击。

## 依赖
- `encoding/json` — JSON 序列化/反序列化
- `fmt` — 格式化输出
- `log` — 日志记录
- `net/http` — HTTP 服务器与中间件
- `sync` — 互斥锁保护并发安全
- `time` — 时间计算与定时清理

## 导出接口
- `NewRateLimiter(rate, capacity int) *RateLimiter` — 创建速率限制器
- `RateLimitMiddleware(limiter *RateLimiter) func(http.Handler) http.Handler` — 创建 HTTP 中间件
- `APIResponse` 结构体 — 统一 API 响应格式

## 函数与类型

### `NewRateLimiter(rate, capacity int) *RateLimiter`
- **功能**：初始化一个带后台垃圾回收协程的速率限制器
- **关键逻辑**：`rate` 是每秒补充的令牌数，`capacity` 是桶的最大容量（即突发请求上限）
- **注意事项**：启动后台 goroutine 执行 `gcLoop`，调用者无需手动管理清理

### `(rl *RateLimiter) Allow(key string) bool`
- **功能**：检查给定 key 是否允许通过一个请求
- **关键逻辑**：基于令牌桶算法，每次调用时根据时间差 `elapsed` 计算应补充的令牌数，然后消耗 1 个令牌。如果令牌不足则拒绝。
- **注意事项**：线程安全（使用 `sync.Mutex`），首次访问的 key 自动创建新桶

### `(rl *RateLimiter) gcLoop()`
- **功能**：定期清理超过 `cleanup` 时间（5 分钟）未活动的 key 对应的桶
- **关键逻辑**：使用 `time.Ticker` 周期性扫描，删除 `lastFill` 早于 `now - cleanup` 的桶，防止内存泄漏

### `jsonResponse(w http.ResponseWriter, status int, resp APIResponse)`
- **功能**：统一写入 JSON 格式的 HTTP 响应
- **注意事项**：自动设置 `Content-Type: application/json` 头

### `RateLimitMiddleware(limiter *RateLimiter) func(http.Handler) http.Handler`
- **功能**：返回一个标准的 HTTP 中间件函数
- **关键逻辑**：优先使用 `X-Forwarded-For` 头作为客户端标识（支持反向代理场景），否则使用 `RemoteAddr`
- **注意事项**：超出速率限制时返回 429 Too Many Requests 状态码

### `struct RateLimiter`
- **职责**：管理所有客户端令牌桶的全局状态
- **关键字段**：
  - `tokens map[string]*bucket` — 客户端 key 到令牌桶的映射
  - `rate int` — 令牌补充速率（每秒）
  - `capacity int` — 桶容量（最大突发令牌数）
  - `cleanup time.Duration` — 空闲桶清理间隔

### `struct bucket`
- **职责**：单个客户端的令牌桶状态
- **关键字段**：
  - `tokens float64` — 当前可用令牌数（支持小数，实现精确时间补偿）
  - `lastFill time.Time` — 上次补充令牌的时间

### `struct APIResponse`
- **职责**：统一 API 响应结构
- **关键字段**：
  - `OK bool` — 请求是否成功
  - `Data interface{}` — 成功时的数据
  - `Error string` — 失败时的错误信息

### `func main()`
- **功能**：启动 HTTP 服务器，注册 `/health` 端点并应用速率限制中间件
- **关键逻辑**：创建速率限制器（10 令牌/秒，容量 20），监听 8080 端口

## 内部设计决策

1. **令牌桶算法而非固定窗口**：令牌桶允许突发请求（最多 `capacity` 个），同时长期平均速率受 `rate` 限制，比固定窗口更平滑，用户体验更好。
2. **使用 `float64` 而非 `int` 计算令牌**：时间差 `elapsed` 可能是小数秒，使用浮点数可以精确累积亚秒级令牌，避免整数截断导致的速率偏差。
3. **后台 GC 而非主动删除**：采用惰性创建 + 定期清理策略，避免每次请求都检查过期桶，同时防止长期不活跃客户端占用内存。
4. **中间件模式**：遵循 Go 标准库 `http.Handler` 接口，可轻松与其他中间件链式组合，符合 Go 社区惯用设计。
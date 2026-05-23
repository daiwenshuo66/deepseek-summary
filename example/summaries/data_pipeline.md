# data_pipeline.py 模块摘要

## 模块职责
提供基于责任链模式的可插拔数据处理管道，支持从 CSV/JSONL 加载数据，经过类型转换、空值过滤、去重、字段映射等步骤后输出清洗后的记录。

## 依赖
- `csv`, `json`, `logging`, `time`, `abc`, `dataclasses`, `pathlib`, `typing` — 标准库，无外部依赖

## 导出接口
- `Record` — 管道中流转的数据记录 dataclass
- `PipelineStep` — 管道步骤抽象基类
- `TypeCaster` — 类型转换步骤
- `NullFilter` — 空值过滤步骤
- `Deduplicator` — 去重步骤
- `FieldMapper` — 字段映射步骤
- `Pipeline` — 管道编排类
- `load_csv(filepath, source_name)` — CSV 加载器
- `load_jsonl(filepath, source_name)` — JSONL 加载器
- `build_default_pipeline(...)` — 快速构建常用管道的工厂函数

## 函数与类型

### `class Record`
- **职责**：管道中流转的核心数据单元，携带 payload 和 metadata，支持错误追踪
- **关键字段**：
  - `id: str` — 记录唯一标识
  - `source: str` — 数据来源标记
  - `payload: dict[str, Any]` — 实际数据负载
  - `metadata: dict[str, Any]` — 处理过程中附加的元信息
  - `_errors: list[str]` — 内部错误列表，不参与 repr
- **关键方法**：
  - `is_valid -> bool` — 属性，检查是否有错误
  - `add_error(msg: str) -> None` — 记录错误并更新 metadata 中的 last_error
  - `get_field(key, default) -> Any` — 安全获取 payload 字段

### `class PipelineStep(ABC)`
- **职责**：责任链模式中的抽象节点，定义处理接口和链式调用机制
- **关键逻辑**：`process()` 方法实现模板方法模式，先调用子类的 `execute()`，若返回非 None 则传递给下一个步骤。异常处理通过可选的 `_error_handler` 回调实现，避免中断整个管道
- **关键方法**：
  - `set_next(step) -> PipelineStep` — 设置下一个步骤，返回该步骤以支持链式调用
  - `set_error_handler(handler) -> None` — 设置错误处理器
  - `process(record) -> Record | None` — 执行处理链，返回 None 表示丢弃记录
  - `execute(record) -> Record | None` — 抽象方法，子类实现具体逻辑

### `class TypeCaster(PipelineStep)`
- **功能**：将 payload 中指定字段转换为目标类型
- **关键逻辑**：遍历 schema 字典，对每个字段尝试类型转换，失败时通过 `add_error` 记录而非抛出异常，保证管道继续处理

### `class NullFilter(PipelineStep)`
- **功能**：丢弃必填字段为空的记录
- **关键逻辑**：返回 None 表示丢弃记录，后续步骤不会收到该记录

### `class Deduplicator(PipelineStep)`
- **功能**：基于指定字段组合值去重，使用滑动窗口控制内存
- **关键逻辑**：用 `|` 拼接字段值作为 key，存入 `_seen` 字典。当字典大小超过 `window_size` 时，按时间戳中位数裁剪旧记录，平衡去重效果与内存占用

### `class FieldMapper(PipelineStep)`
- **功能**：重命名或转换字段
- **关键逻辑**：mapping 支持两种模式：`str` 表示重命名，`callable` 表示转换。未在 mapping 中的字段保留原样

### `class Pipeline`
- **职责**：编排多个 PipelineStep，提供统一的运行入口和统计信息
- **关键方法**：
  - `add_step(step) -> Pipeline` — 添加步骤并自动链接，返回 self 支持链式调用
  - `run(records) -> Generator[Record]` — 遍历输入记录，依次通过管道步骤，yield 通过的记录
  - `summary() -> str` — 返回处理统计摘要

### `load_csv(filepath: Path, source_name: str = "csv") -> Generator[Record, None, None]`
- **功能**：从 CSV 文件逐行读取，生成 Record
- **关键逻辑**：使用 `csv.DictReader`，每行作为一个 Record，id 格式为 `{source_name}_{行号}`

### `load_jsonl(filepath: Path, source_name: str = "jsonl") -> Generator[Record, None, None]`
- **功能**：从 JSONL 文件逐行读取，生成 Record
- **关键逻辑**：跳过空行，每行 JSON 解析为一个 Record

### `build_default_pipeline(...) -> Pipeline`
- **功能**：工厂函数，快速构建包含 NullFilter + 可选 TypeCaster + 可选 Deduplicator + 可选 FieldMapper 的管道
- **设计意图**：覆盖 80% 的常见数据处理场景，减少样板代码

## 内部设计决策

1. **责任链模式而非硬编码步骤列表**：允许动态插拔处理步骤，每个步骤独立可测试，且新增步骤无需修改现有代码
2. **Record 使用 dataclass 而非 dict**：提供类型安全的字段访问，内置错误追踪机制，metadata 可携带处理过程中的上下文信息
3. **步骤返回 None 表示丢弃**：而非抛出异常，避免异常处理开销，同时保持管道流程清晰
4. **Deduplicator 的滑动窗口策略**：使用时间戳中位数裁剪而非 LRU，避免维护双向链表的复杂度，在内存和去重效果之间取得平衡
5. **错误处理分离**：每个步骤可设置独立的错误处理器，而非统一在 Pipeline 层处理，提供更细粒度的错误恢复能力
6. **Generator 作为输出**：`Pipeline.run()` 返回 Generator，支持流式处理大文件，避免一次性加载全部数据到内存
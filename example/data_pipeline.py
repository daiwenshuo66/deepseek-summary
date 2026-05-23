"""
数据处理管道 - 从多个数据源加载、清洗、转换并输出数据
采用责任链模式，支持动态插拔处理步骤
"""

from __future__ import annotations

import csv
import json
import logging
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Generator, Iterable

logger = logging.getLogger(__name__)


@dataclass
class Record:
    """管道中流转的数据记录"""
    id: str
    source: str
    payload: dict[str, Any]
    metadata: dict[str, Any] = field(default_factory=dict)
    _errors: list[str] = field(default_factory=list, repr=False)

    @property
    def is_valid(self) -> bool:
        return len(self._errors) == 0

    def add_error(self, msg: str) -> None:
        self._errors.append(msg)
        self.metadata["last_error"] = msg

    def get_field(self, key: str, default: Any = None) -> Any:
        return self.payload.get(key, default)


class PipelineStep(ABC):
    """管道步骤基类 - 责任链中的一个节点"""

    def __init__(self, name: str | None = None):
        self.name = name or self.__class__.__name__
        self._next: PipelineStep | None = None
        self._error_handler: Callable[[Record, Exception], None] | None = None

    def set_next(self, step: PipelineStep) -> PipelineStep:
        self._next = step
        return step

    def set_error_handler(self, handler: Callable[[Record, Exception], None]) -> None:
        self._error_handler = handler

    def process(self, record: Record) -> Record | None:
        try:
            result = self.execute(record)
            if result is not None and self._next is not None:
                return self._next.process(result)
            return result
        except Exception as e:
            if self._error_handler:
                self._error_handler(record, e)
                return None
            raise

    @abstractmethod
    def execute(self, record: Record) -> Record | None:
        ...


class TypeCaster(PipelineStep):
    """类型转换步骤 - 将指定字段转为目标类型"""

    def __init__(self, schema: dict[str, type]):
        super().__init__("TypeCaster")
        self.schema = schema

    def execute(self, record: Record) -> Record | None:
        for field_name, target_type in self.schema.items():
            if field_name in record.payload:
                try:
                    record.payload[field_name] = target_type(record.payload[field_name])
                except (ValueError, TypeError) as e:
                    record.add_error(f"类型转换失败 {field_name}: {e}")
        return record


class NullFilter(PipelineStep):
    """空值过滤器 - 丢弃必填字段为空的记录"""

    def __init__(self, required_fields: list[str]):
        super().__init__("NullFilter")
        self.required_fields = required_fields

    def execute(self, record: Record) -> Record | None:
        for f in self.required_fields:
            val = record.get_field(f)
            if val is None or (isinstance(val, str) and val.strip() == ""):
                logger.debug("记录 %s 缺少必填字段 %s，已丢弃", record.id, f)
                return None
        return record


class Deduplicator(PipelineStep):
    """去重步骤 - 基于指定字段的组合值去重，使用滑动窗口控制内存"""

    def __init__(self, key_fields: list[str], window_size: int = 10000):
        super().__init__("Deduplicator")
        self.key_fields = key_fields
        self.window_size = window_size
        self._seen: dict[str, float] = {}

    def _make_key(self, record: Record) -> str:
        parts = [str(record.get_field(f, "")) for f in self.key_fields]
        return "|".join(parts)

    def execute(self, record: Record) -> Record | None:
        key = self._make_key(record)
        now = time.monotonic()

        if len(self._seen) >= self.window_size:
            cutoff = sorted(self._seen.values())[len(self._seen) // 2]
            self._seen = {k: v for k, v in self._seen.items() if v > cutoff}

        if key in self._seen:
            return None

        self._seen[key] = now
        return record


class FieldMapper(PipelineStep):
    """字段映射 - 重命名/转换字段"""

    def __init__(self, mapping: dict[str, str | Callable]):
        super().__init__("FieldMapper")
        self.mapping = mapping

    def execute(self, record: Record) -> Record | None:
        new_payload = {}
        for old_key, transform in self.mapping.items():
            if old_key not in record.payload:
                continue
            if isinstance(transform, str):
                new_payload[transform] = record.payload[old_key]
            elif callable(transform):
                new_payload[old_key] = transform(record.payload[old_key])
        for k, v in record.payload.items():
            if k not in self.mapping:
                new_payload[k] = v
        record.payload = new_payload
        return record


class Pipeline:
    """数据处理管道 - 串联多个 PipelineStep"""

    def __init__(self, steps: list[PipelineStep] | None = None):
        self.steps: list[PipelineStep] = steps or []
        self.stats = {"processed": 0, "passed": 0, "failed": 0}

    def add_step(self, step: PipelineStep) -> Pipeline:
        if self.steps:
            self.steps[-1].set_next(step)
        self.steps.append(step)
        return self

    def run(self, records: Iterable[Record]) -> Generator[Record, None, None]:
        if not self.steps:
            yield from records
            return

        for record in records:
            self.stats["processed"] += 1
            try:
                result = self.steps[0].process(record)
                if result is not None:
                    self.stats["passed"] += 1
                    yield result
                else:
                    self.stats["failed"] += 1
            except Exception as e:
                self.stats["failed"] += 1
                logger.error("管道处理失败 record=%s: %s", record.id, e)

    def summary(self) -> str:
        total = self.stats["processed"]
        if total == 0:
            return "管道未处理任何记录"
        rate = self.stats["passed"] / total * 100
        return (
            f"处理完成: {total} 条记录, "
            f"{self.stats['passed']} 通过 ({rate:.1f}%), "
            f"{self.stats['failed']} 失败"
        )


def load_csv(filepath: Path, source_name: str = "csv") -> Generator[Record, None, None]:
    with open(filepath, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for i, row in enumerate(reader):
            yield Record(id=f"{source_name}_{i}", source=source_name, payload=dict(row))


def load_jsonl(filepath: Path, source_name: str = "jsonl") -> Generator[Record, None, None]:
    with open(filepath, encoding="utf-8") as f:
        for i, line in enumerate(f):
            line = line.strip()
            if not line:
                continue
            data = json.loads(line)
            yield Record(id=f"{source_name}_{i}", source=source_name, payload=data)


def build_default_pipeline(
    required_fields: list[str],
    type_schema: dict[str, type] | None = None,
    dedup_keys: list[str] | None = None,
    field_mapping: dict[str, str | Callable] | None = None,
) -> Pipeline:
    """快速构建一个常用的数据处理管道"""
    pipe = Pipeline()
    pipe.add_step(NullFilter(required_fields))

    if type_schema:
        pipe.add_step(TypeCaster(type_schema))

    if dedup_keys:
        pipe.add_step(Deduplicator(dedup_keys))

    if field_mapping:
        pipe.add_step(FieldMapper(field_mapping))

    return pipe

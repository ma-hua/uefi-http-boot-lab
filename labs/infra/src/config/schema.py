"""将安全加载的 YAML 绑定到 dataclass。仅处理结构，不读取实验资源。"""
from dataclasses import MISSING, fields, is_dataclass
import re
from types import UnionType
from typing import Annotated, Literal, Union, get_args, get_origin

import yaml


class Loader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        result = super().construct_mapping(node, deep)
        if len(result) != len(node.value):
            raise ValueError(f"第 {node.start_mark.line + 1} 行附近有重复键或合并键")
        return result


def require(condition, message):
    if not condition:
        raise ValueError(message)


def bind(schema, value, path="lab.yaml"):
    """按类型声明递归绑定。精确比较标量类型，避免把 true 当成整数 1。"""
    origin, args = get_origin(schema), get_args(schema)
    if origin is Annotated:
        base, constraint = args
        bind(base, value, path)
        if isinstance(constraint, range):
            require(value in constraint, f"{path} 必须在 {constraint.start} 至 {constraint.stop - 1} 之间")
        else:
            require(re.fullmatch(constraint, value), f"{path} 格式错误 {value!r}")
        return value
    if origin is Literal:
        require(any(type(value) is type(v) and value == v for v in args), f"{path} 必须为 {args} 之一")
        return value
    if origin in (UnionType, Union):
        if type(None) in args:
            (inner,) = (arg for arg in args if arg is not type(None))
            return None if value is None else bind(inner, value, path)
        # 磁盘、DHCP 和发布声明用不同的键区分类型。新增类型不能与已有结构重叠。
        require(isinstance(value, dict), f"{path} 应为映射")
        matches = []
        for cls in args:
            spec = fields(cls)
            required = {f.name for f in spec if f.default is MISSING}
            if required <= value.keys() <= {f.name for f in spec}:
                matches.append(cls)
        if len(matches) != 1:
            choices = [" + ".join(f.name for f in fields(cls)) for cls in args]
            raise ValueError(f"{path} 字段组合无效，应为 {' 或 '.join(choices)}")
        return bind(matches[0], value, path)
    if origin is list:
        require(isinstance(value, list), f"{path} 应为列表")
        return [bind(args[0], item, f"{path}[{i}]") for i, item in enumerate(value)]
    if origin is dict:
        require(isinstance(value, dict), f"{path} 应为映射")
        return {bind(args[0], k, f"{path} 的键 {k!r}"): bind(args[1], v, f"{path}.{k}")
                for k, v in value.items()}
    if is_dataclass(schema):
        require(isinstance(value, dict), f"{path} 应为映射")
        spec = {f.name: f for f in fields(schema)}
        missing = {k for k, f in spec.items() if f.default is MISSING} - value.keys()
        extra = value.keys() - spec.keys()
        require(not missing, f"{path} 缺少字段 {missing}")
        require(not extra, f"{path} 未知字段 {extra}")
        for key in value:
            if spec[key].default is None:
                require(value[key] is not None, f"{path}.{key} 可省略，但不允许显式 null")
        return schema(**{k: bind(spec[k].type, v, f"{path}.{k}") for k, v in value.items()})
    require(type(value) is schema, f"{path} 应为 {schema.__name__}")
    return value

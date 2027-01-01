"""合并公共、实验和机器声明，检查资源路径和脚本格式。"""
from copy import deepcopy
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path

import yaml

from config.declarations import Lab, Ovmf
from config.resolve import ResolvedLab, resolve
from config.schema import Loader, bind, require

DEFAULTS = Path("../defaults.yaml")


def source(value, directory):
    p = Path(value)
    require(p.parts[0] == directory and p.is_file() and p.resolve().is_relative_to(Path.cwd()),
            f"找不到本实验 {directory} 中的文件 {p}")
    return p


def digest(path):
    h = sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def firmware_inputs(spec: Lab) -> set[str]:
    paths = set()
    for machine in spec.machines.values():
        fw = machine.firmware
        if isinstance(fw, Ovmf):
            paths.update((fw.code, fw.template))
        else:
            paths.add(fw.image)
        if machine.nic.rom:
            paths.add(machine.nic.rom)
    return paths


def binary_inputs(lab: ResolvedLab) -> set[str]:
    return firmware_inputs(lab.spec) | {str(a.source) for a in lab.assets.values() if a.copy_verbatim}


def verify_sources(lab: ResolvedLab):
    spec = lab.spec
    for path in firmware_inputs(spec):
        source(path, "firmware")
    if spec.storage:
        source(spec.storage.esp.source, "src")
    for asset in lab.assets.values():
        source(asset.source, asset.directory)
        if asset.kind == "ipxe":
            require(asset.source.read_text().startswith("#!ipxe\n"), f"{asset.source} 缺少 iPXE 脚本头")


def merge(base: dict, overrides: dict) -> dict:
    result = deepcopy(base)
    for key, value in overrides.items():
        old = result.get(key)
        if isinstance(old, dict) and isinstance(value, dict):
            # OVMF 和 SeaBIOS 有不同的必填字段，切换类型时不能继承旧固件参数。
            if key != "firmware" or value.get("type", old.get("type")) == old.get("type"):
                result[key] = merge(old, value)
                continue
        result[key] = deepcopy(value)
    return result


def expand(defaults: dict, local: dict) -> dict:
    require(isinstance(defaults, dict), "defaults.yaml 应为映射")
    require(isinstance(local, dict), "lab.yaml 应为映射")
    extra = defaults.keys() - {"hostUser", "platform", "network", "machineDefaults"}
    require(not extra, f"defaults.yaml 未知字段 {extra}")
    data = merge(defaults, local)
    common = data.pop("machineDefaults", {})
    require(isinstance(common, dict), "machineDefaults 应为映射")
    require(isinstance(data.get("machines"), dict), "machines 应为映射")
    for name, machine in data["machines"].items():
        require(isinstance(machine, dict), f"machines.{name} 应为映射")
        data["machines"][name] = merge(common, machine)
    return data


def resolve_config(data: dict) -> ResolvedLab:
    return resolve(bind(Lab, data))


def declaration(path=Path("lab.yaml")) -> tuple[dict, ResolvedLab]:
    defaults = yaml.load((path.parent / DEFAULTS).read_text(encoding="utf-8"), Loader=Loader)
    local = yaml.load(path.read_text(encoding="utf-8"), Loader=Loader)
    data = expand(defaults, local)
    lab = resolve_config(data)
    for name, machine in lab.spec.machines.items():
        if machine.platform is not None:
            data["machines"][name]["platform"] = asdict(lab.spec.platform_for(name))
    return data, lab


def read_yaml(path=Path("lab.yaml")):
    return declaration(path)[0]


def resolved_yaml(data: dict) -> str:
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True)


def validate(cfg: dict) -> ResolvedLab:
    lab = resolve_config(cfg)
    verify_sources(lab)
    return lab

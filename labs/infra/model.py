"""合并公共、实验和机器声明，检查资源及文件完整性。"""
from copy import deepcopy
from dataclasses import asdict, replace
from hashlib import sha256
from pathlib import Path

import yaml

from declarations import Lab, Machine, MachineName, Network, Ovmf
from network import render_dhcp
from resolve import ResolvedLab, resolve, resolve_network
from schema import Loader, bind, require
from service import hook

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
    pins = set()
    for machine in spec.machines.values():
        fw = machine.firmware
        if isinstance(fw, Ovmf):
            pins.update((fw.code, fw.template))
        else:
            pins.add(fw.image)
        if machine.nic.rom:
            pins.add(machine.nic.rom)
    return pins


def binary_inputs(lab: ResolvedLab) -> set[str]:
    return firmware_inputs(lab.spec) | {str(a.source) for a in lab.assets.values() if a.kind == "file"}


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
    pins = binary_inputs(lab)
    require(spec.sha256.keys() == pins, "sha256 必须覆盖且仅覆盖全部二进制输入")
    for path in pins:
        require(digest(path) == spec.sha256[path], f"{path} SHA-256 不符")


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
    extra = defaults.keys() - {"hostUser", "platform", "network", "machineDefaults", "sha256"}
    require(not extra, f"defaults.yaml 未知字段 {extra}")
    data = merge(defaults, local)
    common = data.pop("machineDefaults", {})
    require(isinstance(common, dict), "machineDefaults 应为映射")
    require(isinstance(data.get("machines"), dict), "machines 应为映射")
    for name, machine in data["machines"].items():
        require(isinstance(machine, dict), f"machines.{name} 应为映射")
        data["machines"][name] = merge(common, machine)
    return data


def resolve_config(data: dict, root: Path = Path(".")) -> ResolvedLab:
    lab = resolve(bind(Lab, data))
    if lab.spec.services:
        hook(lab.spec, "validate", {
            "machines": data["machines"],
            "dhcp": data["network"]["dhcp"],
            "assets": {name: asset.kind for name, asset in lab.assets.items()},
        }, root)
    return lab


def declaration(path=Path("lab.yaml")) -> tuple[dict, ResolvedLab]:
    defaults = yaml.load((path.parent / DEFAULTS).read_text(encoding="utf-8"), Loader=Loader)
    local = yaml.load(path.read_text(encoding="utf-8"), Loader=Loader)
    data = expand(defaults, local)
    lab = resolve_config(data, path.parent)
    required = binary_inputs(lab)
    # 公共摘要是候选集；实验自己声明的多余摘要仍然视为错误。
    pins = {k: v for k, v in lab.spec.sha256.items() if k in required or k in local.get("sha256", {})}
    require(pins.keys() == required, "sha256 必须覆盖且仅覆盖全部二进制输入")
    data["sha256"] = pins
    for name, machine in lab.spec.machines.items():
        if machine.platform is not None:
            data["machines"][name]["platform"] = asdict(lab.spec.platform_for(name))
    return data, replace(lab, spec=replace(lab.spec, sha256=pins))


def read_yaml(path=Path("lab.yaml")):
    return declaration(path)[0]


def resolved_yaml(data: dict) -> str:
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True)


def validate(cfg) -> ResolvedLab:
    lab = resolve_config(cfg)
    verify_sources(lab)
    return lab


def load_lab() -> ResolvedLab:
    _, lab = declaration()
    verify_sources(lab)
    return lab


# 保留旧接口，调用者可修改展开后的字典再校验。
def load():
    cfg, lab = declaration()
    verify_sources(lab)
    return cfg


def resolved(cfg) -> ResolvedLab:
    return cfg if isinstance(cfg, ResolvedLab) else resolve_config(cfg)


def target(cfg, name, mode):
    lab = resolved(cfg)
    if mode == "ipxe" and lab.network.ipxe_url:
        return lab.network.ipxe_url
    return lab.entries[name][mode].url


def endpoint(cfg):
    return resolve_network(bind(Network, cfg["network"])).endpoint


def dhcp_config(cfg):
    """旧调用者可以只传网络声明。按能力分派时不需要机器列表。"""
    plan = resolve_network(bind(Network, cfg["network"]))
    machines = bind(dict[MachineName, Machine], cfg.get("machines", {}), "machines")
    return render_dhcp(plan, machines)

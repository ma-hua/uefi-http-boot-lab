"""声明入口和文件完整性检查。旧的字典 API 仅供原有调用者使用。"""
from hashlib import sha256
from pathlib import Path

import yaml

from declarations import Lab, Machine, MachineName, Network
from network import render_dhcp
from resolve import ResolvedLab, resolve, resolve_network
from schema import Loader, bind, require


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


def verify_sources(lab: ResolvedLab):
    spec = lab.spec
    fw = spec.platform.firmware
    pins = {fw.code, fw.template}
    for machine in spec.machines.values():
        if machine.bios:
            pins.update((machine.bios.image, machine.bios.rom))
    for path in pins:
        source(path, "firmware")
    if spec.storage:
        source(spec.storage.esp.source, "src")
    for asset in lab.assets.values():
        source(asset.source, asset.directory)
        if asset.kind == "ipxe":
            require(asset.source.read_text().startswith("#!ipxe\n"), f"{asset.source} 缺少 iPXE 脚本头")
        if asset.kind == "file":
            pins.add(str(asset.source))
    require(spec.sha256.keys() == pins, "sha256 必须覆盖且仅覆盖全部二进制输入")
    for path in pins:
        require(digest(path) == spec.sha256[path], f"{path} SHA-256 不符")


def read_yaml():
    return yaml.load(Path("lab.yaml").read_text(encoding="utf-8"), Loader=Loader)


def validate(cfg) -> ResolvedLab:
    lab = resolve(bind(Lab, cfg))
    verify_sources(lab)
    return lab


def load_lab() -> ResolvedLab:
    return validate(read_yaml())


# 保留旧接口，调用者可修改 YAML 字典后再次校验。CLI 始终使用 load_lab。
def load():
    cfg = read_yaml()
    validate(cfg)
    return cfg


def resolved(cfg) -> ResolvedLab:
    return cfg if isinstance(cfg, ResolvedLab) else resolve(bind(Lab, cfg))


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

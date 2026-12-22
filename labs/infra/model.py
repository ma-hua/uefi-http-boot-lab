"""只读声明和派生值。plan、构建和运行复用同一份解析逻辑。"""
from hashlib import sha256
from ipaddress import IPv4Address, IPv4Interface
from pathlib import Path
import re
import uuid

import yaml


class Loader(yaml.SafeLoader):
    """重复的键会悄悄覆盖前一台机器或配置，直接拒绝。"""

    def construct_mapping(self, node, deep=False):
        result = super().construct_mapping(node, deep)
        if len(result) != len(node.value):
            raise ValueError(f"第 {node.start_mark.line + 1} 行附近有重复键或合并键")
        return result


def require(condition, message):
    if not condition:
        raise ValueError(message)


def fields(data, path, required, optional=""):
    require(isinstance(data, dict), f"{path} 应为映射")
    missing = set(required.split()) - data.keys()
    extra = data.keys() - set((required + " " + optional).split())
    require(not missing, f"{path} 缺少字段 {missing}")
    require(not extra, f"{path} 未知字段 {extra}")


def match(pattern, value, path):
    require(isinstance(value, str) and re.fullmatch(pattern, value), f"{path} 格式错误 {value!r}")


def number(value, path, maximum=2**31 - 1):
    require(type(value) is int and 0 < value <= maximum, f"{path} 必须在 1 至 {maximum} 之间")


def relative(value):
    match(r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]*(/[a-zA-Z0-9_-][a-zA-Z0-9_.-]*)*", value, "路径")


def source(value, directory):
    relative(value)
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


def validate_storage(s):
    fields(s, "storage", "format interface snapshot sizeMiB partitionTable esp system disks")
    require(s["format"] == "raw" and s["interface"] == "virtio" and s["snapshot"] is True
            and s["partitionTable"] == "gpt", "仅支持 GPT、raw、virtio 和独立快照")
    number(s["sizeMiB"], "sizeMiB")
    esp, system = s["esp"], s["system"]
    common = "startMiB endMiB filesystem label "
    fields(esp, "storage.esp", common + "loader source")
    fields(system, "storage.system", common + "stateFile")
    for part in (esp, system):
        for key in ("startMiB", "endMiB"):
            number(part[key], key)
    require(esp["startMiB"] < esp["endMiB"] <= system["startMiB"] < system["endMiB"] < s["sizeMiB"],
            "分区越界或重叠，GPT 末尾需保留空间")
    # 这是 GRUB 策略读取的固定接口。若要改动，需同时更新策略。
    require((esp["filesystem"], esp["label"], esp["loader"]) ==
            ("fat16", "LABESP", "/EFI/BOOT/BOOTX64.EFI"), "ESP 与 GRUB 约定不一致")
    require((system["filesystem"], system["label"], system["stateFile"]) ==
            ("ext4", "LABSYS", "/etc/boot-lab/installation.env"), "系统分区与 GRUB 约定不一致")
    source(esp["source"], "src")
    disks = s["disks"]
    require(isinstance(disks, dict) and disks, "storage.disks 不能为空")
    for name, d in disks.items():
        match(r"[a-z0-9_-]+", name, "磁盘名称")
        require(isinstance(d, dict), name)
        if "blank" in d:
            fields(d, name, "blank")
            require(d["blank"] is True, name + " 应声明 blank: true")
        elif "copyOf" in d:
            fields(d, name, "copyOf marker")
            base = disks.get(d["copyOf"])
            require(isinstance(base, dict) and "version" in base, name + " 必须复制安装状态盘")
            match(r"[a-z0-9_-]+\.flag", d["marker"], name + ".marker")
        else:
            fields(d, name, "role version status")
            for key, value in d.items():
                match(r"[a-zA-Z0-9_.-]+", value, f"{name}.{key}")


def endpoint(cfg):
    net = cfg["network"]
    ip = IPv4Interface(net["address"]).ip
    port = net["httpPort"]
    return str(ip) if port == 80 else f"{ip}:{port}"


def target(cfg, name, mode):
    if mode == "uri":
        return cfg["machines"][name]["httpBootUrl"]
    dhcp = cfg["network"]["dhcp"]
    if "bootRules" in dhcp:
        file = dhcp["bootRules"]["uefiX64Pxe" if mode == "pxe" else mode]
    else:
        file = dhcp["bootFiles"][name][mode]
    if mode == "pxe":
        return f"tftp://{IPv4Interface(cfg['network']['address']).ip}/{file}"
    return f"http://{endpoint(cfg)}/{file}"


def validate(cfg):
    fields(cfg, "lab.yaml", "lab hostUser platform network publish machines sha256", "storage registration")
    if "registration" in cfg:
        require(cfg["registration"] == "memory", "registration requires memory")
    match(r"[A-Za-z0-9_-]+", cfg["lab"], "lab")
    match(r"[a-z_][a-z0-9_-]*", cfg["hostUser"], "hostUser")
    require(cfg["hostUser"] != "root", "客户机应由普通用户运行")
    p = cfg["platform"]
    fields(p, "platform", "machine accelerator cpu video display serial firmware")
    require(p["machine"] == "q35" and p["accelerator"] == "kvm", "当前平台为 q35/KVM")
    require(p["display"] in ("none", "gtk", "sdl") and p["serial"] == "mon:stdio"
            and p["video"] == "VGA", "请核对显示与串口配置")
    match(r"[A-Za-z0-9_.-]+", p["cpu"], "cpu")
    fw = p["firmware"]
    fields(fw, "platform.firmware", "code template setup")
    require(fw["setup"] in ("ui-app", "paused-monitor", "paused-serial"), "未知固件设置方式")
    pins = {fw["code"], fw["template"]}
    require(len(pins) == 2, "固件代码与变量模板不可相同")
    for path in pins:
        source(path, "firmware")

    net = cfg["network"]
    fields(net, "network", "bridge address httpPort dhcp")
    match(r"[a-zA-Z][a-zA-Z0-9_-]{0,14}", net["bridge"], "bridge")
    number(net["httpPort"], "httpPort", 65535)
    iface = IPv4Interface(net["address"])
    dhcp = net["dhcp"]
    fields(dhcp, "network.dhcp", "enabled pool lease", "bootFiles bootRules")
    require(("bootFiles" in dhcp) != ("bootRules" in dhcp), "choose bootFiles or bootRules")
    policy = dhcp.get("bootRules")
    if "bootRules" in dhcp:
        fields(policy, "bootRules", "ipxe uefiX64Pxe")
        require(dhcp["enabled"], "bootRules requires DHCP")
    require(type(dhcp["enabled"]) is bool, "dhcp.enabled 必须是布尔值")
    require(isinstance(dhcp["pool"], list) and len(dhcp["pool"]) == 2, "地址池需要首尾两个地址")
    start, end = map(IPv4Address, dhcp["pool"])
    subnet = iface.network
    require(subnet.network_address < start <= end < subnet.broadcast_address
            and subnet.network_address < iface.ip < subnet.broadcast_address
            and not start <= iface.ip <= end, "地址池越界或包含服务器地址")
    match(r"[1-9][0-9]*[mhs]", dhcp["lease"], "lease")
    machines, rules = cfg["machines"], dhcp.get("bootFiles", {})
    require(isinstance(machines, dict) and machines, "machines 不能为空")
    require(isinstance(rules, dict) and rules.keys() <= machines.keys(), "DHCP 指向未知机器")
    require(dhcp["enabled"] or not rules, "关闭 DHCP 后不能指定启动文件")
    if "storage" in cfg:
        validate_storage(cfg["storage"])
    assets = cfg["publish"]
    require(isinstance(assets, dict) and assets, "publish 不能为空")
    for dest, recipe in assets.items():
        relative(dest)
        fields(recipe, dest, "", "efi grub file")
        require(len(recipe) == 1, f"{dest} 必须指定一种构建方式")
        kind, path = next(iter(recipe.items()))
        if kind == "efi":
            require(source(path, "src").suffix == ".c", path)
        elif kind == "file" and path.startswith("optional/"):
            source(path, "optional")
            pins.add(path)
        elif kind == "file" and dest.endswith(".ipxe"):
            script = source(path, "config")
            require(script.suffix == ".ipxe" and script.read_text().startswith("#!ipxe\n"), path)
        else:
            require(source(path, "config").suffix == ".cfg", path)
    for m in machines.values():
        if "bios" in m:
            fields(m["bios"], "bios", "image rom")
            for path in m["bios"].values():
                source(path, "firmware")
                pins.add(path)
    require(set(cfg["sha256"]) == pins, "sha256 必须覆盖且仅覆盖全部二进制输入")
    for path in pins:
        require(digest(path) == cfg["sha256"][path], f"{path} SHA-256 不符")

    if policy:
        loader = policy["uefiX64Pxe"]
        require(loader.endswith(".efi") and "file" in assets.get(loader, {}), "missing UEFI loader")
        scripts = [policy["ipxe"]]
        if "registration" in cfg:
            scripts.extend(["default.ipxe", "gamma.ipxe", "delta.ipxe", "maintenance.ipxe"])
        for script in scripts:
            require(script.endswith(".ipxe") and "file" in assets.get(script, {}), "missing script " + script)

    taps, macs = {net["bridge"], "lo"}, set()
    for name, m in machines.items():
        match(r"C[1-9][0-9]*", name, "机器名称")
        fields(m, name, "vcpus memoryMiB nic bootOrder disk", "httpBootUrl smbios bios")
        for key in ("vcpus", "memoryMiB"):
            number(m[key], f"{name}.{key}")
        nic = m["nic"]
        fields(nic, name + ".nic", "tap mac model pciSlot ipv4")
        match(r"[a-zA-Z][a-zA-Z0-9_-]{0,14}", nic["tap"], name + ".tap")
        match(r"([0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}", nic["mac"], name + ".mac")
        require(nic["tap"] not in taps and nic["mac"].lower() not in macs, name + " 网卡名或 MAC 重复")
        taps.add(nic["tap"])
        macs.add(nic["mac"].lower())
        number(nic["pciSlot"], name + ".pciSlot", 30)
        require(nic["model"] == "virtio-net-pci" and nic["ipv4"] == "dhcp", name + " 不支持该网卡或 IP 模式")
        require(m["disk"] is None or m["disk"] in cfg.get("storage", {}).get("disks", {}), name + " 未声明磁盘")
        if "smbios" in m:
            fields(m["smbios"], name + ".smbios", "manufacturer product serial uuid")
            uuid.UUID(m["smbios"]["uuid"])
            for value in m["smbios"].values():
                match(r"[A-Za-z0-9_. -]+", value, name + ".smbios")
        order = m["bootOrder"]
        require(isinstance(order, list) and order and len(order) == len(set(order))
                and (order == ["ipxe"] if "bios" in m else set(order) <= {"uri", "http", "pxe"}),
                name + " 启动顺序错误")
        require(("uri" in order) == ("httpBootUrl" in m), name + " 固件 URL 与启动项不对应")
        expected = set(order) - {"uri"}
        if policy:
            require(order in (["uri"], ["ipxe"], ["pxe"]), "unsupported bootRules mode")
            if expected and "registration" in cfg:
                require("smbios" in m, name + " requires SMBIOS")
                for key in ("product", "serial"):
                    match(r"[A-Za-z0-9_-]+", m["smbios"][key], name + "." + key)
        else:
            require("ipxe" not in expected and (name in rules) == bool(expected)
                    and set(rules.get(name, {})) == expected, name + " DHCP 文件与启动项不对应")
        for mode in set(order) - {"ipxe"}:
            url = target(cfg, name, mode)
            prefix = f"http://{endpoint(cfg)}/" if mode != "pxe" else f"tftp://{iface.ip}/"
            file = url.removeprefix(prefix)
            loader = mode == "pxe" and policy is not None and file.endswith(".efi") and "file" in assets.get(file, {})
            require(url.startswith(prefix) and file in assets and (loader or "efi" in assets[file] or "grub" in assets[file]),
                    f"{name} {mode} 的启动地址没有对应的 EFI 资源 {url}")


def load():
    cfg = yaml.load(Path("lab.yaml").read_text(), Loader=Loader)
    validate(cfg)
    return cfg


def dhcp_config(cfg):
    net = cfg["network"]
    dhcp = net["dhcp"]
    iface = IPv4Interface(net["address"])
    pool = ",".join([*dhcp["pool"], str(iface.netmask), dhcp["lease"]])
    lines = ["port=0", "interface=" + net["bridge"], "bind-interfaces", "dhcp-range=" + pool,
             "dhcp-option=3", "dhcp-option=6", "log-dhcp", "log-facility=-"]
    if "bootRules" in dhcp:
        policy = dhcp["bootRules"]
        lines += ["enable-tftp", "dhcp-userclass=set:ipxe,iPXE",
                  "dhcp-vendorclass=set:pxe,PXEClient",
                  "dhcp-match=set:x64,option:client-arch,7",
                  f"dhcp-boot=tag:ipxe,http://{endpoint(cfg)}/{policy['ipxe']}",
                  f"dhcp-boot=tag:pxe,tag:x64,tag:!ipxe,{policy['uefiX64Pxe']},,{iface.ip}"]
        return "\n".join(lines) + "\n"
    rules = dhcp["bootFiles"]
    if any("http" in rule for rule in rules.values()):
        lines += ["dhcp-no-override", "dhcp-vendorclass=set:web,HTTPClient",
                  "dhcp-option-force=tag:web,60,HTTPClient"]
    if any("pxe" in rule for rule in rules.values()):
        lines += ["enable-tftp", "dhcp-vendorclass=set:pxe,PXEClient"]
    for name, rule in rules.items():
        lines.append(f"dhcp-mac=set:{name},{cfg['machines'][name]['nic']['mac']}")
        if "http" in rule:
            lines.append(f"dhcp-boot=tag:web,tag:{name},{target(cfg, name, 'http')}")
        if "pxe" in rule:
            lines.append(f"dhcp-boot=tag:pxe,tag:{name},{rule['pxe']},,{iface.ip}")
    return "\n".join(lines) + "\n"

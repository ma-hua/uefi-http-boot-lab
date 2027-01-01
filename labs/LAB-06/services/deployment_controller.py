"""LAB-06 Deployment Controller: product discovery and boot-time deployment decisions."""
from dataclasses import dataclass
from functools import partial
from http.server import SimpleHTTPRequestHandler
from io import BytesIO
from pathlib import Path
import re
from typing import Annotated

import yaml

from config.declarations import Name
from config.schema import Loader, bind, require

MANIFEST = Path("deployment-manifest.yaml")
VERSION = r"(?:0|[1-9][0-9]{0,8})(?:\.(?:0|[1-9][0-9]{0,8})){2}"


Version = Annotated[str, VERSION]
Image = Annotated[str, r"/images/[A-Za-z0-9_.-]+\.img"]


@dataclass(frozen=True)
class DeploymentManifest:
    productAssignments: dict[Name, list[Name]]
    desiredVersions: dict[Name, Version]
    releases: dict[Name, dict[Version, Image]]

    def product_for(self, device: str) -> str | None:
        return next((p for p, devices in self.productAssignments.items() if device in devices), None)


def load_deployment_manifest() -> DeploymentManifest:
    data = yaml.load(MANIFEST.read_text(encoding="utf-8"), Loader=Loader)
    manifest = bind(DeploymentManifest, data, str(MANIFEST))
    seen = set()
    for product, devices in manifest.productAssignments.items():
        require(product in manifest.desiredVersions, f"{product}: 未声明目标版本")
        for device in devices:
            require(device not in seen, f"{device}: 重复分配设备")
            seen.add(device)
    for product, version in manifest.desiredVersions.items():
        require(version in manifest.releases.get(product, {}), f"{product}: 未发布版本 {version}")
    return manifest


def validate(config, machines, dhcp, assets):
    manifest = load_deployment_manifest()
    require("ipxe" in dhcp["bootRules"], "缺少 iPXE 入口")
    require(assets.get("preboot.efi") == "grub", "缺少通用启动前代理")
    for machine in machines.values():
        identity = machine["smbios"]
        require(identity and manifest.product_for(identity["serial"]), "未声明设备序列号")
    require(assets.get("report-state.cfg") == "grubConfig", "缺少观测状态上报脚本")
    for product in manifest.productAssignments:
        path = f"{product}/inspect-state.cfg"
        require(assets.get(path) == "grubConfig", f"缺少探测脚本 {path}")


def evaluate_deployment(desired_version, product, role, observed_version, install_status, loader):
    if product != role:
        return "STOP", "PRODUCT_MISMATCH"
    if install_status == "uninstalled" and observed_version == "none" and loader == "present":
        return "INSTALL", "NOT_INSTALLED"
    if install_status != "complete" or loader != "present" or observed_version == "none":
        return "STOP", "INCOMPLETE_DISK"
    if observed_version == desired_version:
        return "LOCAL", "VERSION_CURRENT"
    if tuple(map(int, observed_version.split("."))) > tuple(map(int, desired_version.split("."))):
        return "STOP", "DOWNGRADE_BLOCKED"
    return "UPDATE", "VERSION_OUTDATED"


class DeploymentRequestHandler(SimpleHTTPRequestHandler):
    # Firmware HTTP can probe with HEAD before GET; both need identical metadata.
    def send_head(self):
        if not self.path.startswith("/api/"):
            return super().send_head()
        endpoint, *fields = self.path.removeprefix("/api/").split("/")
        if endpoint not in ("product-discovery", "deployment-decision"):
            self.send_error(404, "Unknown API")
            return
        discovery = endpoint == "product-discovery"
        if len(fields) != (1 if discovery else 6) or not re.fullmatch(r"[A-Za-z0-9_-]+", fields[0]):
            self.send_error(400, "Invalid request")
            return
        device = fields[0]
        try:
            manifest = load_deployment_manifest()
        except (OSError, ValueError, yaml.YAMLError) as error:
            self.log_error("%s: %s", MANIFEST, error)
            self.send_error(503, "Invalid manifest")
            return
        product = manifest.product_for(device)
        if product is None:
            self.log_error("Unknown device: %s", device)
            return self.reply("set reason=UNKNOWN_DEVICE\nset action=STOP\n")
        if discovery:
            if self.command == "GET":
                self.log_message("[PRODUCT_DISCOVERY] device=%s product=%s", device, product)
            return self.reply(f"set product={product}\n")

        desired_version = manifest.desiredVersions[product]
        reported_product, role, observed_version, install_status, loader = fields[1:]
        if observed_version != "none" and not re.fullmatch(VERSION, observed_version):
            self.send_error(400, "Invalid version")
            return
        if reported_product != product:
            action, reason = "STOP", "ASSIGNMENT_CHANGED"
        else:
            action, reason = evaluate_deployment(desired_version, product, role,
                                                 observed_version, install_status, loader)
        if self.command == "GET":
            self.log_message("[DEPLOYMENT_DECISION] device=%s product=%s observed=%s desired=%s action=%s reason=%s",
                             device, product, observed_version, desired_version, action, reason)
        # GRUB executes this response. Never interpolate raw request fields.
        image = manifest.releases[product][desired_version] if action in ("INSTALL", "UPDATE") else "-"
        return self.reply(f"set desired_version={desired_version}\nset image={image}\n"
                          f"set reason={reason}\nset action={action}\n")

    def reply(self, script):
        data = script.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        return BytesIO(data)


def configure_http(server, config):
    server.RequestHandlerClass = partial(DeploymentRequestHandler, directory="build/www")

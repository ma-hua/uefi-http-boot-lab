# 实验基础设施

每个实验的 `lab.sh` 先切换到自己的目录，再调用 `../infra/lab.py`。声明和资源随实验保存，Python 在内存中建立执行计划。构建输出放在 `build/`，运行记录放在 `evidence/`。

## 默认配置与覆盖顺序

按优先级从低到高读取 [公共默认配置](../../../labs/defaults.yaml)、实验 `lab.yaml`、`machines.<名称>`。`hostUser`、`platform`、`network`、`machineDefaults` 和 `sha256` 可在实验中覆盖。两层 `machineDefaults` 先合并，再独立应用到每台机器；单机的 `platform` 覆盖实验平台。MAC、TAP、启动方式、发布资源和 DHCP 分派规则保留在实验内。

例如在 [LAB-04B](../../../labs/LAB-04B/lab.yaml) 的现有声明中，只需给 C2 添加以下两个字段，就能把内存改为 2 GiB 并移除继承的磁盘；C1 仍用 1 GiB 和 `recovery`：

```yaml
machines:
  C2:
    memoryMiB: 2048
    disk: null
```

映射逐层合并，列表和标量整体替换。省略表示继承，`false` 和允许为空的字段中的 `null` 都是显式覆盖。改变 `firmware.type` 会替换整个固件对象，不能把 OVMF 的参数带给 SeaBIOS。未知字段、重复键、非法类型和不完整的最终声明会报错。资源路径相对实验目录；公共摘要只继承实际引用的项，实验显式提供的多余摘要会报错。

`bash lab.sh plan --resolved` 单独输出可解析的完整 YAML，检查声明和资源引用，不读取二进制。普通 `plan`、`build` 和 `check` 还会核对文件。构建清单记录 `../defaults.yaml` 和 `lab.yaml` 的输入摘要以及 `build/resolved.yaml` 的输出摘要；会话保存两份输入和展开结果。改动公共配置后，重新构建要运行的实验。

## 机器声明与注册策略

[迁移前审计](AUDIT.md)记录了原先写在 Python 中的机器参数和实验约定。六组实验已迁移到新结构；旧的 `platform.firmware`、`machines.*.bios` 和 `registration: memory` 不再使用。修改后重新构建，不要复用旧清单。

- `platform` 是共享默认值，`machines.<名称>.platform` 只写需要覆盖的字段，例如 `{accelerator: tcg, cpu: max, display: none}`。`defaultDevices: false` 和 `reboot: false` 分别生成 `-nodefaults` 和 `-no-reboot`。`--headless` 仍优先于显示声明。
- `machines.<名称>.firmware` 默认继承公共 OVMF 的 `code`、`template`、`setup`，按 `bootOrder` 生成变量。切换到 `type: seabios` 时使用 `image`，不生成 OVMF 变量。
- SeaBIOS 的 `bootDevices` 是硬件尝试顺序，`network` 对应 `n`，`disk` 对应 `c`。当前 BIOS 实验是网卡 ROM 启动，需包含 `network`，`bootOrder: [ipxe]` 描述网络阶段。`menu: firmware-default` 不附加菜单参数，`enabled` 可配 `menuTimeoutMs`，`disabled` 关闭菜单。`serialPort: null` 不注入串口控制台；填写标准 COM1–COM4 端口时，为每台机器单独生成 `build/vars/<名称>-sercon.bin`，对应宿主串口后端由 `serial` 选择。
- `nic.rom: null` 禁用网卡 ROM；指定文件时在 `sha256` 中登记。`nic.disableLegacy: null` 沿用设备默认值，布尔值仅适用于 virtio。LAB-05 的 C2 需要 `true`，因为随实验固定的 ROM 匹配现代 virtio PCI ID。`nic.ipv4` 默认为 `dhcp`；固定 URI 的 OVMF 客户机可以声明 `ipv4: static` 和 `staticIpv4: {address: 192.0.2.13/24, gateway: 192.0.2.1}`，参见 [LAB-01](../../../labs/LAB-01/lab.yaml)。静态地址必须位于实验子网、避开服务器和 DHCP 池，且不可重复；网关须为同网段其他主机地址。构建写入并读回 OVMF 网卡配置，但不能保证 HTTP Boot 使用该地址，须结合[实验手册](../../lab-01/manual.html)检查实际流量及启动后变量。
- 不声明 `services` 时只提供静态下载。自定义服务在 `services.http.provider` 指定本实验 `services/` 下的单个 Python 文件，在 `services.http.config` 填写该服务的配置。提供者文件计入本实验构建清单。只运行可信实验：`plan --resolved` 也会以普通用户执行提供者校验。

### HTTP 扩展

`service.py` 在独立进程中调用 `validate(config, machines, dhcp, assets)` 校验配置和资源引用（`assets` 为发布名到类型的映射）。构建 iPXE 文件时，公共层替换 `@SERVER@`，再调用 `render_ipxe(config, template)` 返回文本。HTTP 绑定端口并降权后调用 `configure_http(server, config)`，不传机器清单。`lab.sh service -- ...` 在当前会话网络中以普通用户调用 `command(address, port, *args)`。

[LAB-05 服务](../../../labs/LAB-05/services/registry.py) 自行定义 `initialScript`、`maintenanceScript` 和 `products` 映射，校验身份并展开 `@PRODUCT@`、`@ROLE@`。实验自己的 `lab.sh` 保留 `maintenance --mac` 入口。注册状态只在内存中保存。

在实验目录运行 `bash lab.sh plan --commands` 查看合并后的机器参数。只检查一台时加 `--machine C2`。示例见 [LAB-05 声明](../../../labs/LAB-05/lab.yaml) 和 [初次注册模板](../../../labs/LAB-05/config/default.ipxe)。

## DHCP 分派

`network.dhcp` 继承 [公共默认值](../../../labs/defaults.yaml)。`matches` 的键是标签名，每项指定一个 `vendorClass`、`userClass` 或 `clientArch`（0–65535）。`bootTags` 按启动方式列出必须同时满足的标签，`"!标签"` 表示排除，需加引号。只生成实际下发文件所用的匹配条件。

- `bootFiles` 按机器指定 HTTP/PXE 文件，额外匹配机器 MAC。MAC 标签默认是机器名，可用 `macTags: {C1: desk}` 改名。`bootFiles: {}` 只分配地址。
- `bootRules` 按请求能力指定文件，不匹配 MAC，与 `bootFiles` 互斥。按声明顺序输出规则，重叠条件应显式排除。[LAB-05](../../../labs/LAB-05/lab.yaml) 用 `pxe: [pxe, x64, "!ipxe"]` 避免重复加载第一阶段，原 `bootRules.uefiX64Pxe` 改为 `bootRules.pxe`。只需改变架构码时，覆盖 `matches: {x64: {clientArch: 9}}` 即可。
- `pxe` 文件启用 TFTP；`http` 和 `ipxe` 使用实验 HTTP 地址。`forceOptions` 按标签强制下发选项；任一生效匹配声明 `noOverride: true` 时，dnsmasq 全局启用 `dhcp-no-override`。`suppressOptions` 和 `logDhcp` 分别控制不下发的默认选项和 DHCP 日志。

## 从 YAML 追踪一次启动

以 LAB-05 的 C3 为例，先读 [LAB-05 的声明](../../../labs/LAB-05/lab.yaml)中的 `machines.C3`、`network.dhcp.bootRules` 和 `publish`。

1. `declarations.py` 定义了 `Lab`、`Machine` 和两种 DHCP 策略。字段名保留 YAML 的拼写。`schema.py` 检查重复键，将展开后的声明绑定到 dataclass，检查字段集合、标量类型、范围和枚举。C3 从公共配置继承 `disk: null`，即无盘。
2. `resolve.py` 的 `resolve()` 检查跨资源引用。`bootRules` 选择按请求能力分派的策略，C3 先通过 TFTP 获取 `snponly.efi`，进入 iPXE 后再通过 HTTP 获取 `entry.ipxe`。这一步不访问磁盘或启动进程。
3. `model.py` 的 `declaration()` 读取、合并、绑定和解析声明，返回展开的字典和 `ResolvedLab`。`verify_sources()` 检查文件和摘要。旧的 `load()` 仍返回可修改的完整字典。
4. `plan.py` 展示计划，`build.py` 编排构建。`publish.py` 复制加载器并渲染脚本，`firmware.py` 写入并读回 C3 的 OVMF 变量。C2 通过 SeaBIOS 加载网卡 ROM，不生成 OVMF 变量。需要磁盘的实验由 `storage.py` 制作样本。
5. `lab.py` 处理命令行、权限和锁。`runtime.py` 管理会话与进程，`network.py` 配置网桥、TAP、dnsmasq 和 HTTP 服务，`qemu.py` 为计划与启动生成相同的虚拟机参数。LAB-05 的 HTTP 扩展在同一端口提供静态下载和内存注册，只接受来自服务自身地址的改派请求。

## 扩展规则

- 增加已有类型的资源时，修改对应实验的声明和输入即可。
- 增加一种结构时，先在 `declarations.py` 声明字段，再加入对应联合类型。各分支通过必填和可选字段区分，只有一个分支匹配时才会接受输入。
- 把资源间的约束与派生值放在 `resolve.py`。例如 `asset()` 统一解释旧格式的 `file`，将其区分为原样复制的二进制、GRUB 配置和 iPXE 脚本。具体命令放在对应的构建模块，并核对 `toolchain.lock`。
- 给新行为增加正反两类测试。例如临时切换首选启动项可以改变顺序，但必须保留原有 Boot 编号。

## 验证

在 Ubuntu 22.04 的 `labs/infra` 目录中运行。第一条只读取实验声明，无需固件、构建产物或 root。

```bash
python3 -B -m unittest discover -s tests -v
```

按仓库说明准备好固定版本的固件和二进制后，可以查看完整计划。

```bash
(cd ../LAB-05 && bash lab.sh plan --commands)
```

构建清单包含 `labs/infra` 顶层的 Python 文件。修改后需重新构建要运行的实验。以下命令会替换各实验的 `build/`，需要保留旧产物时请在独立副本中执行。

```bash
set -e
for lab in ../LAB-*/; do
    (cd "$lab" && bash lab.sh build && bash lab.sh check)
done
python3 -B ../test_infra.py
```

服务端转发正在增长的日志时，WSL 的 Windows 挂载目录偶尔会返回 `ENODATA`（Errno 61）。此时会提示并短暂重试；持续失败或其他读取错误仍会报错并停止服务，不影响保存在会话目录中的原始日志。

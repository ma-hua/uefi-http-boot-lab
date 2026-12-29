# 实验基础设施

每个实验的 `lab.sh` 先切换到自己的目录，再调用 `../infra/src/lab.py`。声明和资源随实验保存，Python 在内存中建立执行计划。构建输出放在 `build/`，运行记录放在 `evidence/`。

## 源码分层

从 [src/lab.py](../../../labs/infra/src/lab.py) 进入。它负责命令行、权限和命令分发，是 `src/` 顶层唯一的 Python 文件。

| 目录 | 职责 | 可依赖的其他层 |
|---|---|---|
| [config](../../../labs/infra/src/config) | 绑定声明、合并默认值、校验引用，生成 `ResolvedLab` | 无 |
| [providers](../../../labs/infra/src/providers) | 实现固件、虚拟机、网络、磁盘、发布和服务能力 | config |
| [orchestration](../../../labs/infra/src/orchestration) | 生成计划、编排构建、管理会话和进程 | config、providers |

[单元测试](../../../labs/infra/test/unit)包含目录和依赖方向检查。[集成测试](../../../labs/infra/test/integration)使用六个实验的构建产物。运行命令见下文。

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

`bash lab.sh plan --resolved` 单独输出可解析的完整 YAML，检查声明和资源引用，不读取二进制。普通 `plan`、`build` 和 `check` 还会核对文件。计划与客户端共用 `ResolvedLab.selection()` 选择有效平台、启动顺序、磁盘和 OVMF 模板。使用 `plan --no-dhcp` 可以预览 `server --no-dhcp` 的效果，dnsmasq 提供的 DHCP 和 TFTP 都会关闭。构建清单记录 `../defaults.yaml` 和 `lab.yaml` 的输入摘要以及 `build/resolved.yaml` 的输出摘要；会话保存两份输入和展开结果。改动公共配置后，重新构建要运行的实验。

## 机器声明与注册策略

[技术债务清单](AUDIT.md)列出了当前的实验耦合、重构成本和验收条件。六组实验已迁移到新结构；旧的 `platform.firmware`、`machines.*.bios` 和 `registration: memory` 不再使用。修改后重新构建，不要复用旧清单。

- `platform` 是共享默认值，`machines.<名称>.platform` 只写需要覆盖的字段，例如 `{accelerator: tcg, cpu: max, display: none}`。`defaultDevices: false` 和 `reboot: false` 分别生成 `-nodefaults` 和 `-no-reboot`。`--headless` 仍优先于显示声明。
- 机器和磁盘使用相同的资源名规则。首字符为字母、数字或下划线，后续还可用点和连字符，支持中文。名称同时进入命令行和文件路径，不能使用路径分隔符或逗号。纯数字和 YAML 布尔词要加引号。避免在不区分大小写的文件系统上使用仅大小写不同的文件名。
- `bash lab.sh plan --machine edge-node` 查看计划，`bash lab.sh run --machine edge-node` 启动。保留 `bash lab.sh C1` 这类简写。与内置命令或实验脚本命令同名时使用显式入口，例如 `bash lab.sh run --machine build`。修改机器名时同步修改 `bootFiles` 和显式 `macTags` 的键。
- `machines.<名称>.firmware` 默认继承公共 OVMF 的 `code`、`template`、`setup`，按 `bootOrder` 生成变量。切换到 `type: seabios` 时使用 `image`，不生成 OVMF 变量。
- SeaBIOS 的 `bootDevices` 是硬件尝试顺序，`network` 对应 `n`，`disk` 对应 `c`。当前支持网卡 ROM 启动，需包含 `network`。`bootOrder` 描述 ROM 的一个入口，`[ipxe]` 取脚本，`[pxe]` 取 BIOS 网络加载器，实际能力取决于 ROM。`menu: firmware-default` 不附加菜单参数，`enabled` 可配 `menuTimeoutMs`，`disabled` 关闭菜单。`serialPort: null` 不注入串口控制台；填写标准 COM1–COM4 端口时，为每台机器单独生成 `build/vars/<名称>-sercon.bin`，对应宿主串口后端由 `serial` 选择。
- `nic.rom: null` 禁用网卡 ROM；指定文件时在 `sha256` 中登记。`nic.disableLegacy: null` 沿用设备默认值，布尔值仅适用于 virtio。LAB-05 的 C2 需要 `true`，因为随实验固定的 ROM 匹配现代 virtio PCI ID。`nic.ipv4` 默认为 `dhcp`；固定 URI 的 OVMF 客户机可以声明 `ipv4: static` 和 `staticIpv4: {address: 192.0.2.13/24, gateway: 192.0.2.1}`，参见 [LAB-01](../../../labs/LAB-01/lab.yaml)。静态地址必须位于实验子网、避开服务器和 DHCP 池，且不可重复；网关须为同网段其他主机地址。构建通过 `ip4config.py` 编码静态配置，由 `varstore.py` 按名称和 GUID 写入并读回 OVMF 变量，但不能保证 HTTP Boot 使用该地址，须结合[实验手册](../../lab-01/manual.html)检查实际流量及启动后变量。
- 不声明 `services` 时只提供静态下载。自定义服务在 `services.http.provider` 指定本实验 `services/` 下的单个 Python 文件，在 `services.http.config` 填写该服务的配置。提供者文件计入本实验构建清单。只运行可信实验：`plan --resolved` 也会以普通用户执行提供者校验。

服务在隔离网络内等待 HTTP 扩展初始化、抓包文件头和启用的 DHCP/TFTP 端口就绪，然后才发布会话。子进程退出或 10 秒内未就绪时，检查对应会话目录的日志。

### 磁盘样本

[LAB-04](../../../labs/LAB-04/lab.yaml) 和 [LAB-04B](../../../labs/LAB-04B/lab.yaml) 的 `storage.disks` 支持三种样本。以下片段位于 `storage` 内。

```yaml
disks:
  empty: {blank: true}
  outdated:
    grubEnv:
      device_role: gamma
      installed_version: "1.0.0"
      install_status: complete
  recovery:
    copyOf: outdated
    espFiles:
      recovery.flag: "recovery.flag\n"
```

- `blank` 生成指定容量的全零文件。`grubEnv` 将非空映射写到 `system.stateFile` 指定的镜像内绝对路径。键使用字母或下划线开头的标识符，值为仅含字母、数字、点、下划线和连字符的字符串。数字版本请加引号。
- `copyOf` 直接引用一张 `grubEnv` 盘，声明顺序不限。`espFiles` 在克隆盘 ESP 根目录写 UTF-8 文本，不自动追加换行。空映射 `{}` 只复制。文件名由字母、数字、下划线和连字符组成，可用点分段，不允许路径、大小写冲突或占用 `esp.loader` 的首个路径分量。加载器路径为 ESP 内的绝对路径，自动创建父目录。x86-64 默认回退路径为 `/EFI/BOOT/BOOTX64.EFI`，自定义路径需要实验自行安排引导。
- `esp.label` 最长 11 个字符，使用大写字母、数字、下划线或连字符。`system.label` 最长 16 个字符，也支持小写字母。修改卷标、路径、环境键或标记时，同步修改本实验的 GRUB 读取逻辑。旧的 `role/version/status` 和 `marker` 声明已移除。

### 发布配方

`publish` 的键只决定站点路径。值从下表选一种配方，源文件路径相对实验目录。改发布名时同步调整引用，处理方式保持不变。

| 配方 | 示例 | 处理方式 |
|---|---|---|
| `efi` | `{efi: src/one.c}` | 编译 C 代码生成 EFI |
| `grub` | `{grub: config/grub.cfg}` | 检查、渲染并打包为独立 EFI |
| `grubConfig` | `{grubConfig: config/desired.cfg}` | 替换服务器地址，检查并发布 GRUB 文本 |
| `ipxe` | `{ipxe: config/entry.ipxe}` | 校验脚本头，替换服务器地址，可选服务渲染 |
| `prebuiltEfi` | `{prebuiltEfi: optional/snponly.efi}` | 按摘要校验，原样复制，允许作为 EFI 启动目标 |
| `biosPxe` | `{biosPxe: optional/undionly.kpxe}` | 按摘要校验并复制 BIOS PXE 网络加载器 |
| `file` | `{file: optional/data.bin}` | 按摘要校验并原样复制，不可作为启动目标 |

源文件目录分别为 `src/`、`config/` 和 `optional/`，由构建清单跟踪。处理方式由配方指定，源文件可无后缀。`grub` 可用 `modules: [normal, serial, echo]` 指定预加载模块，省略时沿用 grub-mkstandalone 的默认行为，模块名 `"true"` 要加引号。

OVMF 固定 URI、HTTP 和 PXE 入口均接受 `efi`、`grub` 或 `prebuiltEfi`，SeaBIOS 的 PXE 入口要求 `biosPxe`，iPXE 规则要求 `ipxe`。`prebuiltEfi` 是对文件用途的声明，摘要校验不验证固件兼容性。旧的 `file: config/…` 需改用 `grubConfig` 或 `ipxe`。旧的 `file: optional/…` 若用于启动，改为 `prebuiltEfi`，保留原 `sha256`。

### HTTP 扩展

仅提供 HTTP 路由时只需实现 `configure_http(server, config)`，在绑定端口并降权后执行。`service.py` 在独立普通用户进程中检查入口。若提供 `validate(config, machines, dhcp, assets)`，同时校验配置与资源引用，`assets` 将发布名映射到上表配方名。维护操作通过 `lab.sh service -- ...` 调用提供者的 `command(address, port, *args)`。

只有明确标注 `renderer: service` 的 iPXE 资源才调用 `render_ipxe(config, template)`。例如 `default.ipxe: {ipxe: config/default.ipxe, renderer: service}`。未声明服务时解析失败，缺少方法时 CLI 的扩展校验失败。`model.declaration()` 和 `model.resolve_config()` 不执行实验脚本。CLI 在声明解析后单独调用 `service.validate(lab, data)`，包括 `plan --resolved`。公共层先替换 `@SERVER@`，然后按需调用扩展。输出应保留 `#!ipxe` 首行，残留的 `@NAME@` 形式大写占位符会让构建失败。

[LAB-05 服务](../../../labs/LAB-05/services/registry.py) 自行定义 `initialScript`、`maintenanceScript` 和 `products` 映射，校验身份并展开 `@PRODUCT@`、`@ROLE@`。实验自己的 `lab.sh` 保留 `maintenance --mac` 入口。注册状态只在内存中保存。

在实验目录运行 `bash lab.sh plan --commands` 查看合并后的机器参数。只检查一台时加 `--machine C2`。示例见 [LAB-05 声明](../../../labs/LAB-05/lab.yaml) 和 [初次注册模板](../../../labs/LAB-05/config/default.ipxe)。

## DHCP 分派

`network.dhcp` 继承 [公共默认值](../../../labs/defaults.yaml)。`matches` 的键是标签名，每项指定一个 `vendorClass`、`userClass` 或 `clientArch`（0–65535）。`bootTags` 按启动方式列出必须同时满足的标签，`"!标签"` 表示排除，需加引号。只生成实际下发文件所用的匹配条件。

- `bootFiles` 按机器指定 HTTP/PXE 文件，额外匹配机器 MAC。默认标签由 MAC 地址生成，如 `mac-525400420001`，机器改名不改变默认标签，可用 `macTags: {C1: desk}` 改名。`bootFiles: {}` 只分配地址。
- `bootRules` 按请求能力指定文件，不匹配 MAC，与 `bootFiles` 互斥。按声明顺序输出规则，重叠条件应显式排除。[LAB-05](../../../labs/LAB-05/lab.yaml) 用 `pxe: [pxe, x64, "!ipxe"]` 避免重复加载第一阶段，原 `bootRules.uefiX64Pxe` 改为 `bootRules.pxe`。只需改变架构码时，覆盖 `matches: {x64: {clientArch: 9}}` 即可。
- `pxe` 文件启用 TFTP；`http` 和 `ipxe` 使用实验 HTTP 地址。`forceOptions` 按标签强制下发选项；任一生效匹配声明 `noOverride: true` 时，dnsmasq 全局启用 `dhcp-no-override`。`suppressOptions` 和 `logDhcp` 分别控制不下发的默认选项和 DHCP 日志。

## 从 YAML 追踪一次启动

以 LAB-05 的 C3 为例，先读 [LAB-05 的声明](../../../labs/LAB-05/lab.yaml)中的 `machines.C3`、`network.dhcp.bootRules` 和 `publish`。

1. `declarations.py` 定义了 `Lab`、`Machine` 和两种 DHCP 策略。字段名保留 YAML 的拼写。`schema.py` 检查重复键，将展开后的声明绑定到 dataclass，检查字段集合、标量类型、范围和枚举。C3 从公共配置继承 `disk: null`，即无盘。
2. `resolve.py` 的 `resolve()` 检查跨资源引用。C3 的机器入口是 PXE，目标为 `snponly.efi`。网络级 `bootRules` 在收到符合条件的 iPXE 请求时提供 `entry.ipxe`。是否出现第二次请求需核对抓包。这一步不访问磁盘或启动进程。
3. [model.py](../../../labs/infra/src/config/model.py) 的 `declaration()` 读取、合并、绑定和解析声明，返回展开的字典和 `ResolvedLab`。`verify_sources()` 检查文件和摘要。
4. `plan.py` 展示计划，`build.py` 编排构建。`publish.py` 复制加载器并渲染脚本，`firmware.py` 写入并读回 C3 的 OVMF 变量。C2 通过 SeaBIOS 加载网卡 ROM，不生成 OVMF 变量。需要磁盘的实验由 `storage.py` 制作样本。
5. `lab.py` 处理命令行、权限和锁。`runtime.py` 管理会话与进程，`network.py` 配置网桥、TAP、dnsmasq 和 HTTP 服务，`qemu.py` 为计划与启动生成相同的虚拟机参数。LAB-05 的 HTTP 扩展在同一端口提供静态下载和内存注册，只接受来自服务自身地址的改派请求。

## 扩展规则

- 增加已有类型的资源时，修改对应实验的声明和输入即可。
- 增加一种结构时，先在 `declarations.py` 声明字段，再加入对应联合类型。各分支通过必填和可选字段区分，只有一个分支匹配时才会接受输入。
- 把资源间的约束与派生值放在 `resolve.py`。例如 `asset()` 根据显式配方确定处理方式，`check_target()` 统一校验启动目标。具体命令放在对应的构建模块，并核对 `toolchain.lock`。
- 给新行为增加正反两类测试。例如临时切换首选启动项可以改变顺序，但必须保留原有 Boot 编号。

## 验证

在 Ubuntu 22.04 的 `labs/infra` 目录中运行。第一条只读取实验声明，无需固件、构建产物或 root。

```bash
PYTHONPATH=src python3 -B -m unittest discover -s test/unit -v
```

按仓库说明准备好固定版本的固件和二进制后，可以查看完整计划。

```bash
(cd ../LAB-05 && bash lab.sh plan --commands)
```

构建清单递归包含 `labs/infra/src/` 下的所有 Python 文件。修改源码后需重新构建要运行的实验。单独修改 `test/` 不影响构建清单。以下命令会替换各实验的 `build/`，需要保留旧产物时请在独立副本中执行。

```bash
set -e
for lab in ../LAB-*/; do
    (cd "$lab" && bash lab.sh build && bash lab.sh check)
done
python3 -B test/integration/test_infra.py
```

服务端转发正在增长的日志时，WSL 的 Windows 挂载目录偶尔会返回 `ENODATA`（Errno 61）。此时会提示并短暂重试；持续失败或其他读取错误仍会报错并停止服务，不影响保存在会话目录中的原始日志。

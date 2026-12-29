# infra 技术债务清单

基线为 `b8d12c7`。适用范围为 [labs/infra](../../../labs/infra)、六个实验的声明及其测试。当前可用的配置见[基础设施说明](README.md)。各项以勾选状态为准，未完成的模型和示例为拟议方案。

**治理目标**　消除公共基础设施中未经论证的假设与限制。每项限制应能说明由哪个消费者要求、去掉会破坏什么、用什么方式验证。样例命名和实验策略不能成为公共规则。当新实验只组合已有的固件、网络、发布、存储和服务能力时，维护者能够只改实验目录及相应测试。只有引入新后端能力或修复通用行为时，才需要修改公共实现。

## 1. 本轮决策表

P1 表示本轮直接消除实验耦合或重复解析的工作，P2 表示后续按触发条件处理。优先级描述收益，实施顺序另看依赖。风险指变更可能影响现有实验的范围。

| 编号 | 优先级 | 交付结果 | 人日 | 风险 | 前置条件 |
|---|---|---|---:|---|---|
| [R01](#r01) | P1 | 发布配方显式化，改名不改变处理方式 | 1.5–2.5 | 中 | 记录现有 17 个发布资源的处理结果 |
| [R02](#r02) | P1 | 安装字段和标记语义归 LAB-04、04B | 2–3 | 高 | 取得现有镜像的分区和文件内容基线 |
| [R03](#r03) | P1 | HTTP 扩展与脚本渲染独立选择 | 0.75–1.5 | 中 | R01 明确脚本配方 |
| [R04](#r04) | P1 | 固件变量模型统一，IPv4 编解码独立 | 1.5–3 | 高 | 存储实现的取舍依赖真实 VARS 往返验证 |
| [R05](#r05) | P1 | 统一有效配置与启动入口，集中约束检查 | 1–2 | 中 | 先定接口，随 R01、R02、R04 分步接入 |
| [R06](#r06) | P1 | 生产路径仅消费解析结果，清理旧接口 | 0.5–1 | 中 | R05 稳定并完成调用者盘点 |
| **合计** | | **R01–R06 已完成本轮验收，环境差异见下文** | **7.25–13** | | |

按一名熟悉仓库的开发者、每天 8 小时估算。包括各项的声明迁移、相关测试和文档。R04 包含 0.5–1 人日的工具验证。环境恢复、上游工具缺陷修复、完整虚拟机实验重跑和第 4、5 节的独立工作另计。

### 集中实施建议

| 批次 | 范围 | 预算 | 独立验收点 |
|---|---|---:|---|
| A　发布与扩展 | R01 → R03 | 2.25–4 人日 | LAB-04 配置与 LAB-05 脚本发布不变，新增纯 HTTP 服务无需实现 iPXE 渲染 |
| B　样本盘 | R02 | 2–3 人日 | 变更环境字段或 ESP 标记只改实验目录，GRUB 对现有样本的判断不变 |
| C　固件与解析 | R04 → R05 收尾 → R06 | 3–6 人日 | 15 组变量等价，计划与执行对同一机器选择相同入口，旧调用者已迁移 |

A 已完成真实发布文件对照，B 已完成样本盘及 GRUB 决策对照，C 已完成固件往返、C3 抓包、启动选择统一与调用者迁移。上表为原始预算，后续按第 5 节触发条件安排。

### 已完成的边界

- **虚拟机**　保留公共默认值和逐机覆盖。固件、ROM、virtio 接口、启动设备、菜单、串口等已有声明。计划和客户端共用 [qemu.command](../../../labs/infra/src/providers/qemu.py)。
- **网络**　匹配、标签和启动文件已移到 [defaults.yaml](../../../labs/defaults.yaml) 与各实验。保留按请求能力及按机器两种分派，不将 LAB-05 退回按 MAC 分流。
- **注册**　产品、角色、身份校验、内存注册和维护命令已在 [LAB-05 服务](../../../labs/LAB-05/services/registry.py)。R03 只处理公共层剩余的隐式调用。
- **公共后端**　QEMU 参数、UEFI 编码、dnsmasq 语法、工具调用、资源摘要、快照保护、命名空间、降权和目录锁继续留在 infra。当前无须为每项常量增加 YAML 开关。

### 全量构建和回归记录

使用 Ubuntu 24.04 的独立临时副本构建基线和本轮代码。OVMF、SeaBIOS、网卡 ROM 和 `snponly.efi` 均通过仓库摘要检查。使用锁定的 python3-virt-firmware 和 Ubuntu 22.04 的 SeaBIOS、iPXE 资源。编译器、GRUB 等工具临时解包，通过独立的 dpkg 状态目录记录所用版本。Python 3.12、GCC 13、GRUB 2.12 和 QEMU 8.2 等与 Ubuntu 22.04 基线有差异。没有修改仓库的版本锁或摘要。

- 六个实验均通过 `build` 和 `check`。47 项[单元测试](../../../labs/infra/test/unit)和 7 项[集成测试](../../../labs/infra/test/integration/test_infra.py)均通过，包括磁盘读回、真实 HTTP 注册与维护改派。
- 相同工具环境下，17 个发布文件与 `b8d12c7` 逐字节一致。7 份文本一致，10 个 EFI 均为 x86-64 EFI 应用，入口位于有效节内且与基线一致。预编译的 `snponly.efi` 也通过摘要检查。
- 未在完整锁定环境重跑全部虚拟机。实际启动证据见 R02、R04 和下方独立实验。

## 2. 六项重构工作单

<a id="r01"></a>
### R01　显式声明发布资源的处理方式

**迁移前证据**　[resolve.asset / check_policy / boot_entries](../../../labs/infra/src/config/resolve.py) 根据 `optional/`、目标名和后缀决定处理方式。[publish.py](../../../labs/infra/src/providers/publish.py) 据此选择复制、渲染或编译。[model.binary_inputs](../../../labs/infra/src/config/model.py) 用分类决定摘要范围。

已在内存复现两个差异。保持 `config/entry.ipxe` 不变，只将目标名从 `entry.ipxe` 改成 `entry`，分类器会要求 GRUB 配置。LAB-05 的 `snponly.efi` 可以通过能力分派的 PXE 校验，改作 C1 固定 URI 目标却被拒绝。后者只证明校验规则有差异，不能据此认定该文件适用于所有启动方式。

| 当前配方 | 行为 | 现有数量 |
|---|---|---:|
| `efi` | 编译 C 源，生成 EFI | 6 |
| `grub` | 校验配置，构建独立 GRUB EFI | 3 |
| `grubConfig` | 渲染并校验 GRUB 配置，发布文本 | 2 |
| `ipxe` | 检查脚本头、替换公共变量，按需扩展渲染 | 5 |
| `prebuiltEfi` | 校验二进制摘要，原样发布 EFI | 1 |
| `file` | 普通文件复制，不隐式获得启动能力 | 0 |

- [x] 在 [declarations.py](../../../labs/infra/src/config/declarations.py) 定义互斥配方。分类只看配方，检查源目录归属，不根据文件扩展名推断内容。
- [x] 统一资源可用性检查。URI、按 MAC 和按能力分派复用相同判断，明确哪些入口允许哪类产物。移除能力分支对 `.efi` 文件名的特许。
- [x] 迁移 [LAB-04](../../../labs/LAB-04/lab.yaml) 两项和 [LAB-05](../../../labs/LAB-05/lab.yaml) 六项 `file`。同步更新摘要收集、工具链选择、发布、计划和服务校验。旧脚本声明不可静默退化成未渲染的普通复制。
- [x] 验收：同源同配方更改目标名只改变发布路径及显式引用。错误配方、脚本头缺失、二进制摘要不符均失败。核对六个实验的 17 个目标，文本比对渲染内容，预编译文件比对摘要，构建产物检查格式和入口。

<a id="r02"></a>
### R02　把安装状态与恢复标记交还实验

**迁移前证据**　[InstalledDisk、CloneDisk、Esp、SystemPartition](../../../labs/infra/src/config/declarations.py) 固定了业务字段、标记后缀、卷标和状态路径。[storage.disks](../../../labs/infra/src/providers/storage.py) 写死三个 GRUB 键，[plan.py](../../../labs/infra/src/orchestration/plan.py) 再次读取角色、版本和状态。实际决策由 [LAB-04 grub.cfg](../../../labs/LAB-04/config/grub.cfg)、[04B gamma.cfg](../../../labs/LAB-04B/config/gamma.cfg) 和 [delta.cfg](../../../labs/LAB-04B/config/delta.cfg) 完成。

实验直接声明键值和 ESP 文本。以下为独立示例。

```yaml
disks:
  current:
    grubEnv:
      device_role: gamma
      installed_version: "2.0.0"
      install_status: complete
  maintenance:
    copyOf: current
    espFiles:
      recovery.flag: "recovery.flag\n"
```

- [x] 改造前读取当前分区边界、文件系统、卷标、EFI 路径、环境块和标记内容。记录每个克隆的实际父盘。示例不得改变现有 `recovery`、`factory-reset` 从 `outdated` 克隆的关系。
- [x] 用受限键值映射写入 GRUB 环境块。由实验选择键、值、状态路径和卷标。保留键名、字符串、镜像内路径、分区范围与父盘引用校验。
- [x] 将“克隆并写一个 .flag”收敛为克隆后写入声明的 ESP 文件。保留先建父盘再复制的顺序、普通文件操作和快照保护。拒绝越界路径及未支持的依赖关系。
- [x] 调整解析与展示。计划显示父盘、文件位置及通用内容摘要，不解析版本、角色与安装成败。迁移两份实验声明及读盘测试。
- [x] 验收：空盘仍全零，逐盘读回环境块，核对现有安装、过期、未完成样本。克隆不改变父盘，两个维护标记的路径和内容保持不变。用新字段和非 `.flag` 文件做独立用例，无需改公共 Python。
- [x] 在具备启动条件时复核原有 GRUB 分支，特别是 LAB-04B 两个入口对同一磁盘的不同决策。分开记录镜像内容检查与真实启动结果。

本项不扩展任意分区图、多磁盘或任意构建脚本。若实测 FAT 类型与声明不符，单列修复以避免把格式变化混入字段迁移。

**B 批验证记录**　Ubuntu 24.04、GRUB 2.12、mtools 4.0.43、parted 3.6、MinGW GCC 13。35 项单测通过。临时目录内用同一套工具分别构建迁移前后各 10 张盘。逐盘核对容量、全零空盘、GPT 边界、FAT16/ext4、卷标、EFI 和环境块 SHA-256、标记内容，10 对一致。另建三张自定义盘，验证新键、自选卷标及路径、多文件和纯克隆，纯克隆与父盘逐字节一致。

| 策略 | 样本 | 迁移前后相同的 GRUB 决策 |
|---|---|---|
| LAB-04 | empty / current / outdated / broken | UNKNOWN / LOCAL / UPDATE / STOP |
| LAB-04B Gamma | recovery | UPDATE |
| LAB-04B Delta | outdated / recovery / factory-reset | LOCAL / RECOVERY / FACTORY_RESET |

8 个场景各运行两次，分别挂载新旧盘。验证使用临时 QEMU TCG、OVMF PXE、用户网络、网卡和磁盘启动顺序 1、2，GRUB EFI 经 TFTP 下载。LAB-04 通过 HTTP 获取配置，LAB-04B 直接运行各自的内嵌策略。范围限于样本盘和真实 GRUB 决策，未复现标准实验的固件 HTTP 首跳、KVM 和隔离网桥。

<a id="r03"></a>
### R03　解开 HTTP 扩展与模板处理的隐式依赖

**迁移前证据**　[model.resolve_config](../../../labs/infra/src/config/model.py) 对有服务的实验调用 `validate`。[publish.render_ipxe](../../../labs/infra/src/providers/publish.py) 将全部 iPXE 脚本转交同一提供者。[service.hook](../../../labs/infra/src/providers/service.py) 要求对应方法存在。一个只想扩展 HTTP 路由的实验因此还要理解模板接口。

- [x] 规定 HTTP 提供者的必需入口 `configure_http`。声明校验、脚本渲染、维护命令分别定义触发条件和缺失时的错误，保留 LAB-05 必需的身份与策略校验。
- [x] 由 R01 的脚本配方显式选择扩展渲染。公共 `@SERVER@` 替换在前，仅指定脚本调用扩展。显式请求但没有实现时提前失败，不允许发布带残留占位符的模板。
- [x] 保持服务文件限于本实验、计入构建清单且只以普通用户加载。不得把产品、角色、注册路由或维护规则移回公共层。
- [x] 验收：无扩展、仅 HTTP 加普通 iPXE、指定渲染、指定但缺少实现四种组合均有测试。LAB-05 的初始脚本、注册、重复查询、身份冲突、维护改派和会话重置行为保持一致。

<a id="r04"></a>
### R04　统一固件变量模型，隔离 IPv4 编解码

**已验收**　[firmware.py](../../../labs/infra/src/providers/firmware.py) 负责组合启动项、Setup 和检查命令。[ip4config.py](../../../labs/infra/src/providers/ip4config.py) 处理网卡二进制格式。[varstore.py](../../../labs/infra/src/providers/varstore.py) 负责原始 OVMF VARS 的存取。适用范围为本仓库的正常模板和已停止虚拟机的完整镜像，不处理断电恢复。

- [x] 使用锁定的 `python3-virt-firmware 24.1.1-2~ubuntu22.04.1` 与摘要匹配的 OVMF CODE/VARS。C3 首次启动后，同名 `525400420003` 下有 IPv4 和 IPv6 两个 GUID，属性均为 3。`virt-fw-vars --output-json` 仅导出 IPv4。旧 Setup 经 `--set-json` 写入无关启动项后，镜像中也仅剩 IPv4。
- [x] 避开仅按名称索引的 `get_varlist()`。复用工具库定位变量区并编码新记录，按名称和 GUID 合并，原样保留未修改的活动记录。对同一份启动后镜像写 Setup，原有 31 个变量的名称、GUID、属性和数据均保留，只增加 `Boot0200` 和 `BootNext`。
- [x] 统一为 `Variable`，属性独立检查。Boot 变量属性为 7，网卡 IPv4 为 3。IPv4 编解码共享布局、策略和校验，解码返回结构化数据，保留[手册检查命令](../../lab-01/manual.html)。
- [x] 六份声明共 15 组真实 VARS 与旧实现逐字节一致。37 项单测通过，含[固件回归测试](../../../labs/infra/test/unit/test_firmware.py)，覆盖首选项切换、DHCP、同名不同 GUID、已删除记录、越界、校验和与错误属性。
- [x] 单独检查 C3 的启动前后变量与报文。新镜像首次启动和沿用启动后 VARS 再启动，均观察到 DHCP 交换，随后以 **192.0.2.101** 发出 `HEAD /one.efi` 和 `GET /one.efi`。IPv4 变量从 56 字节变为 72 字节，仍显示静态策略、192.0.2.13/24 和网关 192.0.2.1。第二次启动后 IPv4、IPv6 记录均在。

本次在 Ubuntu 24.04、QEMU 8.2.2 TCG、OVMF 2024.02-2ubuntu0.10 下使用用户网络和临时 HTTP 端口 18081。HEAD 返回 200，GET 故意返回 404，仅验证请求来源。未验证 EFI 执行、KVM 网桥或关闭 DHCP 时的行为。静态变量写入成功不能证明固件用该地址发起 HTTP。

<a id="r05"></a>
### R05　统一有效配置、约束与启动选择

**已完成**　[resolve.py](../../../labs/infra/src/config/resolve.py) 中的 `check_machine`、`static_address`、`check_interfaces` 分别检查单机兼容性、静态地址和跨机器冲突。`ResolvedLab.selection()` 统一提供有效平台、启动顺序、磁盘与 OVMF 模板相对路径。`NetworkPlan` 保存解析后的地址池及 dnsmasq 启用条件。

数据流为 `defaults.yaml + lab.yaml → expand → bind → resolve → ResolvedLab`。文件校验和实验扩展仍在外层，纯解析阶段不加载实验代码。对照本批前后的 32 组机器、首选项与磁盘组合，展开 YAML、DHCP、固件记录、顺序和 QEMU 参数一致。[计划回归测试](../../../labs/infra/test/unit/test_plan.py) 在创建子进程前拦截客户端命令，覆盖首选项、磁盘覆盖与 SeaBIOS。

- [x] 将单机固件和平台兼容性、静态地址合法性与跨机器唯一性分开检查。复用解析后的地址池与子网，错误定位到机器及字段。保留现有 YAML，静态仅支持 OVMF 固定 URI 是本项目当前能力限制。
- [x] 统一有效平台、发布能力、磁盘引用和启动入口的取值位置。避免为展示再实现一遍规则。只在产生独立职责时拆文件。
- [x] 分开显示机器启动项、网络提供的分派规则和运行观测。存在全局 iPXE 规则不能证明某个 PXE 加载器一定进入 iPXE。`--no-dhcp` 下明确同一 dnsmasq 进程的 TFTP 也未启动。
- [x] 验收：服务器地址、池内地址、重复静态地址、网关或掩码错误均被拒绝。选择相同机器、首选项和磁盘时，计划和启动得到一致的顺序、模板和 QEMU 参数。普通 PXE 文件与全局 iPXE 规则共存时不推断第二跳。

<a id="r06"></a>
### R06　迁移旧字典接口，消除重复查询路径

**已完成**　旧 `target` 对仅声明 URI 的 LAB-05 C1 和不存在的 C999 都会返回全局脚本地址。现已删除该回退。仓库内的旧调用主要在[集成测试](../../../labs/infra/test/integration/test_infra.py)，已迁移并保留原断言。未发现文档或脚本将这些 Python 包装作为外部入口。仓库外调用者可按下表迁移，`lab.sh` 参数不变。

| 原接口 | 当前入口 |
|---|---|
| `model.load / load_lab` | `data, lab = model.declaration()`，按需调用 `model.verify_sources(lab)` |
| `model.resolved`、隐式字典转换 | 修改声明后使用 `model.resolve_config(data)`，含本地文件检查时用 `model.validate(data)` |
| `model.target / endpoint` | `lab.entries[name][mode].url`、`lab.network.endpoint`，全局脚本查 `lab.network.ipxe_url` |
| `model.dhcp_config` | `network.dhcp_config(lab)`，独立渲染用 `network.render_dhcp(plan, machines)` |
| `lab.qemu`、旧版 `qemu.command` | `qemu.command(lab.spec, lab.selection(name, first, disk), var)` |
| `firmware.boot_order`、字典版固件和构建调用 | `lab.selection(name, first).order`，固件接收 `Machine`，构建与检查接收 `ResolvedLab` |

- [x] 盘点脚本、测试、文档和对外用法，列出旧接口到新入口的对应关系。保留确有用途的原始声明加载、修改后重新校验、`plan --resolved` 输出。
- [x] 机器目标只查 `entries[name][mode]`，网络级查询使用 `network.ipxe_url`。按能力分派仍可独立生成网络配置，按 MAC 分派缺机器时明确失败。
- [x] 先迁移调用者，再删除无调用的兼容包装。构建、检查、计划、运行消费同一解析结果或其类型明确的子对象。不得为消除旧 API 而删掉测试断言。
- [x] 验收：C1 与 C999 查询 iPXE 均拒绝，C2 可查，C3 仅声明 PXE。集成测试继续覆盖按网络独立渲染、修改原声明后重新校验及真实命令生成。

## 3. 回归与完成条件

| 实验 | 机器数 | 变量组合 | 必须保持的行为 |
|---|---:|---:|---|
| [LAB-01](../../../labs/LAB-01/lab.yaml) | 3 | 3 | DHCP 与静态配置分离，固定 URI 和检查命令可用 |
| [LAB-02](../../../labs/LAB-02/lab.yaml) | 2 | 6 | 切换首选模式时保留其余顺序及 Boot 编号 |
| [LAB-03](../../../labs/LAB-03/lab.yaml) | 1 | 1 | 固件入口、网卡与 QEMU 参数保持等价 |
| [LAB-04](../../../labs/LAB-04/lab.yaml) | 1 | 1 | GRUB 配置与各安装状态样本可读 |
| [LAB-04B](../../../labs/LAB-04B/lab.yaml) | 2 | 2 | 两个固定 URL、同一磁盘与两套本地判断 |
| [LAB-05](../../../labs/LAB-05/lab.yaml) | 3 | 2 | C1 固定 URI、C2 SeaBIOS ROM、C3 PXE，按请求能力分派 |
| **合计** | **12** | **15** | **11 台 OVMF、1 台 SeaBIOS，按机器和首选项统计组合** |

**基线证据**　`b8d12c7` 在 Ubuntu 24.04 下通过 28/28 项单测，并完成六份声明、DHCP 文本、QEMU 参数和固件变量记录的内存生成。本轮实测见第 1 节。后续可沿用以下回归步骤。

1. **单项提交**　在仓库根目录执行 `(cd labs/infra && PYTHONPATH=src python3 -B -m unittest discover -s test/unit -v)`。每项至少加一个不依赖实验产品名的独立用例和一个对应实验的回归用例。
2. **整批合并前**　在具备资源和工具链的独立工作副本中执行下列命令。`build` 会替换该副本的构建目录。保留原始实验资源及证据，不提交生成物。

```bash
set -e
for lab in labs/LAB-*/; do
    (cd "$lab" && bash lab.sh build && bash lab.sh check)
done
python3 -B labs/infra/test/integration/test_infra.py
```

3. **对比输出**　在各实验目录比较 `bash lab.sh plan --commands`、DHCP 规则、发布内容与固件记录。只规范化工作目录、会话路径等环境差异。记录预期变化及原因，不以整体磁盘哈希代替分区和文件内容验证。
4. **关闭条目**　勾选已完成步骤，补充提交号、测试环境、结果和未验证项。涉及真实启动判断的条目需附对应证据。保留可复用的既有实验记录，仅补跑受影响路径。

## 4. 公共层约束复查

下表沿用复查时的估算，按人日计，未并入第 1 节。相关实现见[资源声明](../../../labs/infra/src/config/declarations.py)、[资源测试](../../../labs/infra/test/unit/test_resources.py)和[就绪测试](../../../labs/infra/test/unit/test_runtime.py)。

| 编号 | 优先级 | 原估算 | 处理结果和保留依据 |
|---|---|---:|---|
| H01、H02 | P1 | 0.5–0.75 | 已移除机器编号和磁盘小写限制。机器与磁盘共用资源名规则，避免路径越界、命令行选项和 QEMU 子参数歧义。|
| H03 | P1 | 0.5–1 | 已分离动作和资源名。`run --machine build` 启动名为 build 的机器，`build` 仍执行构建。|
| H04 | P1 | 0.25–0.5 | 默认 DHCP 标签从 MAC 派生，不再冒用机器名。保留显式映射，并检查标签冲突。LAB-02、03、04 的默认标签文本会改变，外部脚本若依赖旧标签可声明 `macTags`。|
| H05 | P1 | 1–2 | 已解除 SeaBIOS 与 iPXE 脚本的绑定。网卡 ROM 可取 BIOS PXE 加载器。禁止 EFI 和 BIOS 启动文件混用。一个 ROM 入口不能表达 OVMF 多项 BootOrder。|
| H06 | P1 | 0.5–1 | GRUB 预加载模块归实验配方。LAB-04 与 04B 明确声明原列表，04B 两个目标共用 YAML 锚点。省略时不传 `--modules`。|
| H07 | P1 | 0.5–1 | ESP 路径决定目录和冲突检查。写入任意合法路径不代表固件会自动找到该文件。|
| H08 | P1 | 0.5–1 | 声明模型不再执行提供者。CLI 单独调用扩展校验，包含 `plan --resolved`。Python 调用方若要同时检查扩展，须调用 `service.validate(lab, data, root)`。|
| H09 | P1 | 1–2 | 已替换固定一秒等待。按进程存活、独立命名空间的 UDP 端口、HTTP 初始化消息及 pcap 文件头判断。10 秒是启动等待上限，不能替代端到端请求验证。|
| H10 | P2 | 1–3 | 保留现有磁盘后端范围。分区器、mtools、ext4 构建与快照命令须配套，当前未实现其他后端。FAT 位宽问题见 P2-02。|
| H11 | P2 | 1–2 | 静态配置仅对当前 OVMF 固定 URI 组合开放。其余入口依赖 DHCP 分派，SeaBIOS 没有 OVMF 变量区。固定 URI 也不保证 HTTP 流量使用静态地址，见 R04。|
| H12 | P2 | 0.5–1 | 已移除源文件后缀要求，C 编译显式指定语言。保留源目录边界以跟踪构建输入，x86-64 EFI 的入口和链接参数仍由现有编译后端负责。|

**独立验证**　在仓库外组合机器 `build`、`edge-node` 和磁盘 `DataDisk.V2`，使用无后缀源文件、自定义 GRUB 模块、`/Vendor/Tools/Start.EFI` 和 BIOS `undionly.kpxe`。临时实验通过构建和检查，读回 ESP 自定义路径。使用 QEMU TCG、TAP、隔离网桥和真实 dnsmasq。关闭 DHCP 时仅 HTTP 监听。启用时两台机器通过 `run --machine` 启动，OVMF 经 HTTP 取得 `start.efi` 并打印 `CUSTOM_GRUB_READY`，SeaBIOS 经 TFTP 收到 91649 字节 PXE-NBP。后者仅验证网络加载器交付，未验证后续 OS 安装。

**额外观察**　临时实验中的 GRUB 2.12 在 HTTP 启动后向站点请求 `//grub.cfg`，仅内嵌配置时返回 404。显式发布 `grub.cfg` 后观察到串口标记。没有向 infra 添加自动发布规则。未据此推断其他 GRUB 版本或现有实验的 HTTP 首跳表现。

## 5. 后续债务与触发条件

以下工作不计入本轮预算。小缺陷可随相关改动处理，独立变更单独记录。

| 编号 | 现状与触发条件 | 处理及验收 | 人日 | 风险 |
|---|---|---|---:|---|
| P2-01 | [schema.Loader](../../../labs/infra/src/config/schema.py) 在展开后检查长度，实测无冲突的 YAML 合并键可通过 | 下次调整绑定器时在展开前识别合并标签，覆盖重复键、合并和普通字符串键 | 0.25–0.5 | 低 |
| P2-02 | [storage.disks](../../../labs/infra/src/providers/storage.py) 仅空盘也准备基盘，`mformat` 未显式指定位宽 | R02 已核验当前样本的 FAT 类型。出现纯空盘需求时按需省略基盘及工具依赖 | 1–2 | 中高 |
| P2-04 | [build.inputs](../../../labs/infra/src/orchestration/build.py) 跟踪全部公共 Python 和 src/config 文件 | 无关变更频繁触发重建时区分构建依赖与运行版本。先证明共享依赖和服务文件不会漏检 | 1–2 | 高 |
| P2-05 | [publish.py](../../../labs/infra/src/providers/publish.py) 固定 GCC 选项，GRUB 模块已移至声明 | 第二种真实编译需求出现时增加命名配方，保留当前默认输出 | 0.5–1 | 低 |
| P2-06 | `ipv4` 与 `staticIpv4` 双字段，当前绑定器不直接支持字符串和对象混合联合类型 | 下次声明升级时一起评估继承、切回 DHCP、旧格式迁移及错误定位 | 1–2 | 中 |

历史审计保留在 Git 中，可用 `git show b8d12c7:docs/reference/infra/AUDIT.md` 查看迁移前的逐文件记录。

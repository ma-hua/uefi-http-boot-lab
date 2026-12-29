# UEFI HTTP Boot Lab：Python 硬编码与实验耦合审计

> 这是机器参数声明化和注册策略隔离**之前**的审计快照，行号和复现结果针对迁移前代码。当前声明和验证方法见 [基础设施说明](README.md)。本轮处理机器配置和注册映射，不包含 DHCP 匹配、磁盘模型或编译配方的全面重构。

范围：审计时全部 16 个 Python 文件（14 个实现、2 个测试），对照 LAB-01、02、03、04、04B、05 六份声明、相关 GRUB/iPXE 脚本与工具链清单。下文文件名默认相对 `labs/infra/`。LAB-05 使用工作树中的 `display: gtk`。

**结论：YAML 决定了部分参数，但不是完整的实验定义。** 公共层还在决定虚拟硬件、固件行为、网络匹配及实验业务。没有发现生产代码按 `LAB-05`、`C2` 名称判断机器；发现了按字段存在性启用整套实验假设的分支。最明显的直接业务耦合是产品、角色和脚本名。

分级：**A** 实验专属数据或可改变实验结果的隐藏策略；**B** 后端支持范围、默认行为、宿主与工程约定；**C** 协议编码、安全边界或通用实现。A 优先下放实验；B 应明确声明支持范围或提供可见默认值；C 通常保留在适配器。以下按行为归组，不把错误文案、循环下标、每个命令行分隔符都当成独立配置项。

## 一、LAB-05 的实际差异

| 项目 | C1 | C2 | C3 | 依据 |
|---|---|---|---|---|
| 声明 | `[uri]`，固定 URL | `[ipxe]`，`bios.image`、`bios.rom` | `[pxe]` | `labs/LAB-05/lab.yaml:38,45,53` |
| 固件启动项 | OVMF `Boot0100` 含 URI | SeaBIOS `-boot order=n`，无 VARS | OVMF `Boot0100` 不含 URI | `qemu.py:28`、`firmware.py:25,46`、`build.py:48` |
| 网卡 ROM | 显式 `romfile=` 空值 | 指定 ROM，并强制 `disable-legacy=on` | 显式 `romfile=` 空值 | `qemu.py:27,32,38` |
| 串口 | `-serial mon:stdio` | 同左，另注入 SeaBIOS `etc/sercon-port=0x3F8` | 同 C1 | `qemu.py:24,30`、`build.py:65` |
| 交互 | 可走 OVMF setup/resume | 运行时拒绝两种操作 | 同 C1 | `runtime.py:108` |
| 网络第一阶段 | OVMF HTTP | 网卡 ROM 内的 iPXE，HTTP 脚本 | OVMF PXE，TFTP 下载 EFI，随后 iPXE 获取 HTTP 脚本 | `network.py:19`、`resolve.py:170` |

`bootOrder` 不是完全无效：解析器强制 BIOS 只能写 `[ipxe]`，生成器却只查 `m.bios`，不读取该列表来决定 `order=n`。这两份知识要同步修改。`n` 是网络设备，不是 iPXE 协议选择开关。`disable-legacy=on` 是 virtio 设备接口选项，不代表关闭传统 BIOS。普通启动没有显式指定菜单开关、等待毫秒数或 UEFI Timeout；不能据此得出某台机器实际等待了几秒，也不能把 Esc 现象单独归因于 `order=n`。

## 二、逐文件清单

### 1. qemu.py — A：机器参数隐式捆绑

- 14–20：全局固定 `qemu-system-x86_64`、`-nodefaults`、`-no-reboot`，名称为实验名加机器名。机器类型、加速器、CPU、视频、显示、串口来自全局平台，不能按机器覆盖；`--headless` 强制 `none`。内存、vCPU 确实读自机器声明。
- 21–26：`paused-monitor` 改用 `-monitor stdio -S`，不走普通串口；`paused-serial` 保留串口并加 `-S`。这些是 setup 模式的映射，不是正常启动的延时。
- 27–38：有 `bios` 就同时选择 BIOS、网络优先、SeaBIOS 串口、指定网卡 ROM、现代 virtio。ROM 文件来自 YAML，但现代接口由该 ROM 的兼容需求决定且被套给所有 BIOS。无 `bios` 就禁用网卡默认 ROM、使用双 raw pflash，单元 0 只读代码、1 可写变量。无法独立表达 UEFI 带 ROM、BIOS 无 ROM、其他启动设备或串口开关。
- 36–44：单 TAP、固定 `id=lab`、禁用上下线脚本、网卡 PCI 槽来自声明；SMBIOS 固定 type 1；最多一块磁盘，路径按 `build/disks/<名>.img` 推导。快照有 on/off 分支，但声明只接受 true。

### 2. declarations.py — A/B：看起来可填，实际上只能确认一个值

- 5–19、180–189：机器名必须为 C 加正整数；路径、磁盘名、宿主用户名、标识字符及正整数范围固定。启动模式只接受 uri/http/pxe/ipxe；setup 只接受三种；平台固件必填；注册仅支持 `memory` 或省略。
- 23–30、65–70、85–99：`machine=q35`、`accelerator=kvm`、`video=VGA`、`serial=mon:stdio`、`nic.model=virtio-net-pci`、`nic.ipv4=dhcp` 都是单值 Literal。显示可选 none/gtk/sdl，CPU 是可变 token。单网卡，PCI 槽 1–30；BIOS 只有 image 和 rom，二者都必填。没有单机菜单、串口、ROM 接口、重启策略等字段。
- 34–61：单网桥、单地址、单 HTTP 端口；DHCP 租期格式受限。二选一：按能力必须同时有 ipxe 和 uefiX64Pxe，按机器只允许 http/pxe。不能声明任意匹配条件。
- 103–138：发布仅 efi/grub/file；磁盘仅空白、具有 role/version/status 的安装盘、带一个 `.flag` 的克隆盘。`blank: true` 是类型标识，不是普通开关。
- 153–176：固定 raw、virtio、snapshot=true、GPT、ESP FAT16/LABESP、系统 ext4/LABSYS、`/EFI/BOOT/BOOTX64.EFI`、`/etc/boot-lab/installation.env`。容量、边界、源文件、样本值确实可改。快照是保护措施，不建议为了灵活性直接放开写入。

### 3. resolve.py — A：公共解析器负责决定实验允许怎么做

- 15–53：按源目录和发布名猜类型。`optional/` 优先当普通二进制；否则目标名以 `.ipxe` 结尾则按 iPXE，其他 `file` 一律按 GRUB 配置。C 源必须在 src，GRUB/iPXE 必须在 config，后缀受限。普通预编译 `file` 不算通用可启动资源，能力模式的 EFI 又特许为 `file`。移动或重命名可能改变处理方式。
- 63–78：固定 ESP 在系统分区前，克隆只能直接复制安装盘，不能复制空盘或再克隆。空间与引用检查合理，布局和样本类型是现有实验模型。
- 81–88、163–167：Boot 编号从 `0x100` 开始按声明顺序分配，覆盖首选项只重排；`--disk` 可选全实验任一已声明磁盘，不受机器清单限制，未指定就回退，无法显式清空已有磁盘。
- 92–130：仅 IPv4；PXE 固定 TFTP，其他固定 HTTP，复用同一服务器，80 省略端口。能力模式一律需要 TFTP 且声明中 DHCP 必须开启；按机器则由 PXE 规则决定。地址池必须两端、同网段且排除服务地址等属于通用校验。
- 132–145：按机器策略提前返回；能力策略要求 `.efi` 的普通文件。开启注册后额外硬性要求 `default.ipxe`、`gamma.ipxe`、`delta.ipxe`、`maintenance.ipxe`。注册开关与按机器 DHCP 组合反而绕开这组检查。
- 170–205：BIOS 当且仅当 `[ipxe]`，UEFI 禁止声明直接 `ipxe`。能力策略只接受单项 `[uri]`、`[ipxe]`、`[pxe]`，不接受 HTTP 或混合顺序；启用注册后非 URI 机器须有特定格式的 SMBIOS 产品/序列号，但没有核对服务端产品白名单。按机器策略要求 HTTP/PXE 集合与 DHCP 文件精确一致。固定 URL 必须指向本实验 HTTP 服务和已发布的可启动资源。C3 的第二阶段不作为独立机器启动项。
- 209–229：统一要求非 root 宿主、不同 OVMF 代码/模板、非空发布和机器、唯一 TAP/MAC、保留 lo、合法 UUID。大多是安全与一致性检查；强制 OVMF 和发布则排除了更简单的纯 BIOS 或本地启动模型。

### 4. registry.py — A：LAB-05 的业务直接存在于公共目录

> **后续修复**：注册平台、策略类型、身份校验、模板展开和维护命令已移至 [LAB-05 服务](../../../labs/LAB-05/services/registry.py)，由 [实验声明](../../../labs/LAB-05/lab.yaml) 的 `services.http` 选择。下列记录及第 2、3、8、11、12 项中的注册耦合描述均为迁移前状态。

- 16–41：仅接受 `Gamma`、`Delta`，角色必须等于产品小写；序列号字符集固定。小写 MAC 作键，首次查询返回 `default`，注册后绑定产品与序列号，冲突拒绝，维护改派为 `maintenance`。仅进程内保存。与 `labs/LAB-05/config/default.ipxe:3` 重复定义产品映射。
- 44–82：固定 `/lookup`、`/register`、`/maintenance` 路径、参数个数与顺序；响应固定 `#!ipxe` 和 `chain http://<host>/<角色>.ipxe`。脚本名来自字符串拼接，不读取 `publish` 映射。与 `entry.ipxe:4`、`default.ipxe:12` 约定相同。只允许来自服务自身地址的维护请求是保护措施，不能当成普通开关移除。
- 85–116：固定静态根、线程服务、内存注册表、端口 80 的格式化规则、维护客户端 POST 与 3 秒超时。降权和 HTTP 状态码处理是实现约束。

### 5. network.py — A/B：配置声明了文件，不等于声明了匹配规则

> **后续修复（DHCP 分派）**：下列前两项中的匹配、标签、选项与启动文件策略已迁至 [公共默认值](../../../labs/defaults.yaml) 和各实验声明。见 [LAB-05](../../../labs/LAB-05/lab.yaml) 的 `matches`、`bootTags`、`bootRules` 及 [配置说明](README.md#dhcp-分派)。TFTP 仅在声明 PXE 文件时启用。dnsmasq 后端、禁用 DNS、接口隔离及静态站点实现未变。

- 12–26：固定 dnsmasq，禁用 DNS 服务、抑制默认网关/DNS 选项、绑定接口、记录 DHCP。能力分派固定开启 TFTP，匹配 user class `iPXE`、vendor class `PXEClient`、架构码仅 7；排除已进入 iPXE 的请求后才下发 EFI。7 而非 9 是当前实现和测试选择，不是所有固件的通用要求。
- 27–41：按 MAC 策略固定 `HTTPClient`、强制 option 60、`dhcp-no-override`、PXEClient 及标签组合。协议标识与编号可保留在后端，启用哪些规则、优先级、服务和目标应可见。LAB-05 的能力分派没有按 C2/C3 的 MAC 写死分流。
- 44–80：单 Linux bridge、每机一个 TAP、同一宿主用户和网络；静态站点固定 `build/www`，Python 线程 HTTP 服务，绑定后降权。

### 6. firmware.py — A/B/C：机器拓扑假设和协议编码混合

- 25–37：固定 PCI 根、根 UID 0、PCI function 0、以太网、IPv4 DHCP；设备路径使用声明的槽位、MAC，但不根据 `nic.ipv4` 动态生成其他模式。uri 写固定 URL，http 写空 URI，pxe 不写 URI。标签固定为实验名加大写模式。
- 46–53、76–81：生成 Boot#### 与 BootOrder；UiApp 使用固定固件卷和应用 GUID、`Boot0200`、一次性 BootNext。前者是 OVMF 特定实现，编号是本项目选择；没有设置菜单 Timeout。
- 13–22、55–73：UEFI GUID、节点类型、结构宽度、字节序、结束节点、变量属性 7、virt-fw-vars JSON 版本及读回校验属于协议/工具适配，不应逐个塞进实验配置。

### 7. storage.py — A：LAB-04/04B 的安装状态模型

- 28–47：固定 GPT 建盘流程、ESP 为第 1 分区、系统为第 2 分区，固定创建 `EFI/BOOT` 目录，把 C 源编译为加载器。即使只有空白样本也先准备基础盘。`mformat` 没有显式选择 FAT 位宽，不能仅凭声明确认实际 FAT16；本审计未读镜像确认。
- 48–61：空盘为全零文件；安装盘用 GRUB 环境块写死字段 `device_role`、`installed_version`、`install_status`，格式和字段名与 `labs/LAB-04/config/grub.cfg:39`、`labs/LAB-04B/config/gamma.cfg:40` 绑定。
- 63–71：克隆盘复制整盘，仅向 ESP 根目录写一个标记，内容为标记名加换行。标记名本身来自 YAML；哪个标记触发恢复由 `labs/LAB-04B/config/delta.cfg:10` 决定，不在 Python 中。

### 8. publish.py — B：固定构建配方

- 13–18：固定 x86_64 MinGW GCC、C11、优化、无标准库、`-Isrc`、EFI 子系统 10、镜像基址 `0x400000`、入口 `entry` 等编译链接参数。不是每个参数都应开放；可以作为明确命名的配方。
- 21–44：iPXE/GRUB 只替换 `@SERVER@`，GRUB 固定脚本检查、x86_64-efi、内嵌位置、禁用语言/字体/主题及整套模块清单。新脚本需要额外模块时只改 YAML 不够。

### 9. build.py — A/B：构建也参与机器配置

- 21–45：固定输入目录、清单和工具链分组。所有实验都跟踪公共顶层 `*.py`，改 LAB-05 注册代码也会让其他实验构建检查失效。`toolchain.lock` 按 base/grub/storage 选择，版本不一致只提示。
- 48–72：跳过 BIOS 的变量生成，UEFI 按每个首选模式各生成一份；任一 BIOS 出现即写共享 `sercon-port.bin`，值 `0x3F8`，两字节小端。启用行为与端口分散在这里和 `qemu.py:30`，不支持逐机区分。
- 72–100：固定生成、检查 dnsmasq 配置和 build 清单、替换产物、可选读回。目录和摘要属于工程约定；与实验决策分开处理。

### 10. model.py — B，另有旧查询接口不一致

- 13–51：固定当前目录的 `lab.yaml`、firmware/src 等目录，OVMF 两个文件无条件列入必需摘要，即使只剩 BIOS；另收 BIOS/ROM 和普通文件。iPXE 脚本要求 `#!ipxe` 后立即换行。路径约束、二进制摘要精确覆盖应保留。
- 54–90：新入口校验资源，旧 `resolved` 只做结构和解析。旧 `target` 遇到能力策略的 ipxe 直接返回全局地址，不先查该机器有无此启动项；实测 C1 仅声明 uri 也能查出 iPXE 地址。不是 C1 的真实启动命令。旧 DHCP 接口允许只传网络声明。

### 11. runtime.py — A/B：运行环境与服务策略

- 19–70：固定 evidence 会话结构、dnsmasq、HTTP、tcpdump 全桥抓包、日志和进程管理；HTTP/TFTP 共用站点。`registration` 真值直接切换整个 HTTP 服务实现。`--no-dhcp` 关闭 dnsmasq 时同进程的 TFTP 也不启动。启动后固定等 1 秒检查进程存活，约 0.35 秒轮询日志；与客户机 Esc 等待无关。
- 73–96：固定最新会话、网络命名空间、清单匹配、维护子命令；服务自身地址/端口和宿主用户名来自声明。
- 97–127：每次普通启动复制变量，手动设置按机器和首选模式复用会话变量；所有 BIOS 禁止 setup/resume。固定 `nsenter`、`runuser -G kvm`、`GDK_BACKEND=x11`、`DISPLAY` 缺失回退 `:0`、`tee`。`display: gtk` 不代表显示后端全部由 YAML 决定。

### 12. lab.py — B：公共 CLI 认识专属操作

- 25–57、71–79：内置 `maintenance --mac`、setup/resume、boot/disk、no-dhcp、headless 及互斥规则，`maintenance` 通过 runtime 绑定当前实验注册服务。`C1` 只在帮助示例里，真正的机器列表读自配置。
- 55–87：固定 Linux root 检查、WSL 文案、unshare 网络隔离、Python 解释器、目录锁、构建前置检查。权限和隔离不是应该交给 YAML 关闭的实验参数。

### 13. plan.py — B：展示层也在推断实验

- 11–39：固定 S、全局 OVMF 标题，即使仅筛选 BIOS 也展示 OVMF；用编号是否为空识别 SeaBIOS，非 URI 一律标为 DHCP。未单列 BIOS 的实际启动顺序、串口地址和网卡接口开关。
- 40–59：当 PXE 与全局 iPXE URL 同时存在时推断第二阶段；不验证 EFI 的实际功能。默认写“独立快照”、ESP 根标记、固定 VARS 路径。`--commands` 复用真正的命令生成器，但使用会话占位符，不是已运行实例的记录。

### 14. schema.py — C：未发现实验业务

- 10–72：固定 YAML 安全加载、禁止重复/合并键、精确类型、枚举、范围、联合类型按字段匹配、未知字段拒绝、可省略字段不允许显式 null 等。`lab.yaml` 是默认诊断路径。限制具体值的是 declarations，不是该通用绑定器。

### 15. tests/test_declarations.py — 测试约束，不参与运行

- 16–83：依赖真实 LAB-02/04/04B 的机器、样本、版本、标记名、发布文件、启动编号与顺序。
- 84–127：绑定 LAB-05 的 IP/URL、C1/C2/C3、注册必需脚本、BIOS 不接受 PXE、BIOS 必须有 sercon、UEFI 没有该 fw_cfg 和 DHCP 策略互斥。当前把部分实验期望作为通用规则测试。

### 16. labs/test_infra.py — 集成测试把现有选择固化

- 33–81：固定实验目录模式、快照开启、Boot 编号字节串、特定 EFI/序列号；明确断言架构 7 且不含 9、具体 URL、BIOS `order=n` 和 `disable-legacy=on`、UEFI 空 ROM、仅两份 VARS。
- 82–147：写明 Gamma/Delta 身份、MAC、角色、注册路由、维护状态、LAB-04B 路径及预期结果。
- 148–209：以固定实验为反例输入，验证具体磁盘布局、标记、GRUB 字段。保留这些实验回归测试有价值；另加与实验名无关的参数化测试，避免把所有测试常量误认为生产硬编码。

## 三、验证证据与边界

WSL Ubuntu 22.04，Python `-B`。在 `labs/infra` 运行 `python3 -B -m unittest discover -s tests -v`，13/13 通过。在 LAB-05 运行 `bash lab.sh plan --commands`，确认上表。按实验目录生成 6 组、11 台机器的命令：10 台 UEFI 均为空 ROM 且没有显式 `-boot`；仅 LAB-05 C2 使用 BIOS 分支。没有启动 VM、服务器、重新构建或执行依赖构建的整套集成测试。

| 内存副本中的单项或组合变更 | 结果 |
|---|---|
| LAB-05 改名 Other，C2 改名 C9 | 仍生成 `order=n`、sercon、`disable-legacy=on` |
| 给 `C2.bios` 加 `menu: true` | 绑定拒绝未知字段 |
| C2 改 `[pxe]`；能力模式 C1 改 `[uri,pxe]` | 分别被固件约束、能力策略拒绝 |
| 加速器改 tcg；网卡改 static；LAB-04 ESP 改其他卷标 | 分别被单值 Literal 拒绝 |
| C2 产品改 Omega | 声明绑定和解析成功；直接调用注册分派时报 `unknown product` |
| 将 `gamma.ipxe` 改发布名 | 即使源文件不变，也报缺少原脚本名 |
| LAB-05 只保留 C2 | 仍要求 TFTP；删除平台 OVMF 固件段会被拒绝 |
| LAB-01 增加 `registration: memory` | 按机器策略下解析通过，未检查注册脚本；不代表注册可用 |
| 改 LAB-05 C2 的 MAC 和产品名 | 生成的 DHCP 内容不变，确认能力分派没有隐式 MAC 绑定 |
| LAB-05 查询旧接口 C1 的 ipxe 目标 | 返回全局入口，实际 C1 启动项仍仅为 uri |

## 四、建议的配置边界

1. **先让机器声明能解释实际命令。** 平台提供显式共享默认值，机器可覆盖；分开声明固件类型、启动设备/顺序、ROM 来源或禁用、virtio 接口方式、串口及端口、菜单策略、重启行为。允许明确选择沿用固件默认，不虚构等待时间。只在一个地方解析为有效参数，计划与执行使用同一结果。
2. **把实验政策放回实验。** LAB-05 的产品→角色→脚本、首次和维护脚本由实验提供单一映射，区别于机器清单，不把 DHCP 改成按 MAC 指派。校验器、服务端和客户端脚本共享或核对同一份规则。架构匹配与 TFTP 需求显式声明。
3. **把 LAB-04/04B 的磁盘布局和状态约定移到实验配方。** 卷标、路径、环境字段、标记和 GRUB 读取端一起处理。发布资源显式指定类型，避免靠目录或后缀猜测。
4. **保留后端职责。** QEMU 开关拼法、UEFI 二进制格式、工具调用、摘要验证、权限隔离留在公共层。单值字段要么真正支持变化，要么标清为后端约束；不要仅解除校验而继续按旧值生成。用当前 11 台机器的输出作为迁移基线，再测试只改一个配置时只有相应行为改变。

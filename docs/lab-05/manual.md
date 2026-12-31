# LAB-05 · 同一台客户机，为什么会收到两个不同的启动文件？

先验证 DHCP 如何识别当前启动环境，再保持 DHCP 运行，在线切换下一次启动的角色。

[实验首页](../../README.md) · [资源声明](../../labs/LAB-05/lab.yaml) · [启动入口](#architecture) · [流程](#flow) · [启动](#start) · [在线切换](#switch) · [结果判读](#check)

## 01　先画出数据路径

本实验对照三种网络启动入口：DHCP 根据**当前请求的能力**决定启动文件，而不是根据客户机 MAC 决定角色。C2、C3 进入 iPXE 后，才通过 HTTP 查询注册表，首次登记或取得已有角色；在线改派改变的是后续查询结果，不改变 DHCP 规则。

<a id="architecture"></a>
### 启动入口对照

URI-based boot 从固件启动项取得 URI；HTTP(S) boot 则通过 DHCP 获取启动 URI。本实验的 C1 使用前者，文件通过 HTTP 传输。

三台虚拟机都通过 DHCP 获取地址；MAC 前缀为 52:54:00:42:00。

| 客户机 | 谁决定第一个文件？ | 预期执行标记 |
|---|---|---|
| C1 · :01 | URI-based boot → HTTP: one.efi；不注册 | CLIENT ONE / EFI RUNNING |
| C2 · :02 | iPXE boot（SeaBIOS 网卡 ROM）→ DHCP → HTTP: entry.ipxe | LAB-05 GAMMA OK |
| C3 · :03 | PXE boot → DHCP → TFTP: snponly.efi → iPXE DHCP → HTTP: entry.ipxe | LAB-05 DELTA OK |

按当前声明重新 build 后检查 build/dhcp.conf，确认没有按 MAC 分派的规则；旧构建或历史会话可能保留旧规则。Option 77 为 iPXE 时下发 entry.ipxe。其余请求仅在 Option 60 包含 PXEClient 且 Option 93 为 7（UEFI x64）时下发 snponly.efi，否则只分配网络参数。重点对照 C3 两阶段的 Option 77，第二阶段仍带有 PXEClient，规则中的 !ipxe 可防止重复加载。

> C3 只配置 PXE 入口，模拟没有 HTTP Boot 的 UEFI 机器，并非从 OVMF 中移除了 HTTP 模块。C3 后续的 HTTP 由 iPXE 发起。这里的最终镜像是标记脚本，不安装系统。

<a id="flow"></a>
### 启动与注册流程

**图 1　从启动入口到首个文件：哪些客户机会查询注册表？**

对照：HTTP(S) boot 从 DHCP 获取启动 URI，本实验未使用该入口。

![三种启动入口与注册表查询](../assets/diagrams/lab-05-boot-paths.png)

**图 2　查询、首次注册与在线改派**

![查询、首次注册与在线改派](../assets/diagrams/lab-05-registry-flow.png)

实线表示启动流程，虚线表示写入或更新注册表。在线改派不是启动步骤，不会改变正在运行的客户机。

查询和注册返回包含 `chain` 的 iPXE 脚本，不是 HTTP 重定向；角色脚本由随后单独的 HTTP 请求获取。服务端校验身份与产品、角色的一致性，但 MAC 和 SMBIOS 并非身份认证。

### 用一张表理解实验

一个 Python HTTP 进程既提供静态文件，也处理以下三个请求。各请求线程共享一个字典，用同一把锁保护查询、判断和修改。C1 只下载 one.efi，不写入字典。

```text
GET  /lookup/MAC/产品/序列号         查表，未登记时返回指向 default.ipxe 的脚本
GET  /register/MAC/产品/序列号/角色  首次写入；重复登记不覆盖已改派的角色
POST /maintenance/MAC               仅本机改派已登记设备，成功返回 HTTP 204
```

以 C2 为例，预测每一步之后再启动它会取得哪个脚本：

```text
首次查询    无记录                              → default.ipxe
首次注册    52:54:00:42:00:02 → Gamma, GAMMA-002, gamma.ipxe
在线改派    52:54:00:42:00:02 → Gamma, GAMMA-002, maintenance.ipxe
重启服务    无记录                              → default.ipxe
```

实验要验证的是：保持 DHCP 规则、启动入口和设备身份不变，只改表中一个脚本，C2 下次启动的结果就会变化，C3 不受影响。

产品、角色和脚本路径由 [lab.yaml](../../labs/LAB-05/lab.yaml) 的 `services.http.config` 声明。实验的 HTTP 扩展用同一份映射展开[注册模板](../../labs/LAB-05/config/default.ipxe)并检查注册。可查看[构建后的脚本](../../labs/LAB-05/build/www/default.ipxe)。

## 02　准备资源

从仓库根目录操作。按 [Quick Start](../quickstart/QuickStart.md) 准备 Ubuntu 22.04 x86-64、KVM、TUN/TAP、kvm 组、WSLg 或图形桌面，导入指定版本 OVMF。在[公共配置](../../labs/defaults.yaml)设置本机普通用户名，或在[实验声明](../../labs/LAB-05/lab.yaml)中覆盖 `hostUser`。

先停止仍在运行的客户端和服务，再依次执行：

```sh
sudo apt install seabios ipxe-qemu ipxe qemu-system-gui
bash labs/LAB-05/prepare.sh
bash labs/LAB-05/lab.sh plan --commands
bash labs/LAB-05/lab.sh build
bash labs/LAB-05/lab.sh check
```

`apt install` 安装额外组件；`prepare.sh` 导入 SeaBIOS 和 iPXE 启动文件。

`plan` 预览启动计划和配置；`build` 生成实验文件；`check` 验证产物与配置是否一致。

实验验证时使用 SeaBIOS 1.15.0-1、Ubuntu iPXE / ipxe-qemu 1.21.1+git-20220113.fbbdc3926-0ubuntu1。[导入脚本](../../labs/LAB-05/prepare.sh)不覆盖已有副本，也可传入从 ipxe 软件包解出的 snponly.efi 路径。检查 plan：只有 C1、C3 有 pflash；只有 C2 有网卡 ROM。

C2 的 `firmware.bootDevices: [network]` 生成 `-boot order=n`。`menu: firmware-default` 不设置菜单开关或等待时间。`serialPort: 0x3F8` 选择 COM1。网卡 ROM 和 `disableLegacy` 单独在 `nic` 中声明。C1、C3 使用 OVMF 变量而非 SeaBIOS 设备顺序。

<a id="start"></a>
## 03　四个终端，首次启动

**S · 单独保留这个窗口，等 READY 后记下会话路径**

```sh
sudo bash labs/LAB-05/lab.sh server
```

**C1 · 固件控制组**

```sh
sudo bash labs/LAB-05/lab.sh C1
```

**C2 · BIOS 自带 iPXE**

```sh
sudo bash labs/LAB-05/lab.sh C2
```

**C3 · 原生 UEFI PXE**

```sh
sudo bash labs/LAB-05/lab.sh C3
```

首次建议逐台观察。C2 的 SeaBIOS 控制台重定向到串口，iPXE 输出显示在启动 C2 的终端并写入 console.log；C3 的 iPXE 不一定写串口，必要时看 QEMU 图形窗口。退出单台客户机：在对应终端按 Ctrl+A，松开后按 x。不要同时重复启动同一客户端。先保留 S。

### 预期时序 · 先观察，再展开

```text
C2/C3  → GET /entry.ipxe
       → GET /lookup/MAC/产品/序列号 → default.ipxe
       → GET /default.ipxe → 读取 SMBIOS 产品名并选择角色
       → GET /register/MAC/产品/序列号/角色
       → GET /gamma.ipxe 或 /delta.ipxe → 屏幕显示 OK
```

示例：C2 的产品是 Gamma，序列号 GAMMA-002；C3 是 Delta、DELTA-003。注册后立即执行，无须重启。注册服务不读取虚拟机清单。首次有效注册在内存中绑定 MAC、产品和序列号，后续同一 MAC 必须匹配。未知产品、身份冲突或角色冲突不得进入角色脚本。HTTP 403 或 STOP 是拒绝标记。MAC 和 SMBIOS 不是身份认证，只用于隔离实验。

<a id="switch"></a>
## 04　重新启动、在线改派、清空会话

1. 退出 C2、C3，保持 S 运行，用上面的命令重新启动两台。仍应执行各自角色，但这一次 lookup 后不再请求 default.ipxe 或 register。C3 每次仍需 TFTP 加载 iPXE。
2. 退出两台，保持 S 运行。在空闲终端执行下列命令。`maintenance` 只是 HTTP 客户端：它进入 S 的隔离网络，向同一个服务发送一次 POST 后退出。无需再启动管理服务。记录切换前后的 dhcpPid 和 session，确认进程仍在。

```sh
cat labs/LAB-05/evidence/latest.json
sudo bash labs/LAB-05/lab.sh maintenance --mac 52:54:00:42:00:02
cat labs/LAB-05/evidence/latest.json
ps -p "$(python3 -c 'import json; print(json.load(open("labs/LAB-05/evidence/latest.json"))["dhcpPid"])')" -o pid,etime,comm
```

在 S 的 http.log 中确认 `POST /maintenance/52:54:00:42:00:02` 返回 204。服务只接受来源为自身地址的改派请求，其他来源返回 403；MAC 格式错误返回 400，尚未登记返回 404。来源地址检查仅用于本隔离实验，不是生产环境的管理员认证。

再次启动 C2、C3。要求同一个 dnsmasq 仍有新的 DHCPACK；C2 显示 LAB-05 MAINTENANCE OK，C3 仍显示 DELTA OK。无需重建、重启服务或改变已运行客户机。这验证分派变化不需重启 DHCP，不验证双机容灾或每个请求都无丢包。

退出所有客户机，再在 S 按 Ctrl+C。重新启动 S，确认会话路径改变。先重试 maintenance 命令，应报告 MAC 尚未注册。再开 C2、C3，应分别重新注册为 Gamma、Delta，不应继续维护模式。结束时同样先关闭客户机再停止 S。

| 轮次 | C2 预期 | C3 预期 | 注册请求 |
|---|---|---|---|
| 首次启动 | GAMMA OK | DELTA OK | 两台均注册 |
| 重复启动 | GAMMA OK | DELTA OK | 无 |
| 改派后启动 | MAINTENANCE OK | DELTA OK | 无 |
| 重启服务后 | GAMMA OK | DELTA OK | 重新注册 |

<a id="check"></a>
## 05　结果判读

用 MAC 和租约 IP 串联请求。HTTP 200 只能证明下载，不能代替屏幕标记。

### 排错与反例

- C3 重复下载 snponly.efi：检查 DHCP option 77 是否为 iPXE，原生 PXE 规则必须排除 iPXE。C2 不应有该下载。
- HTTP 403：检查产品是否受支持、角色是否匹配，以及身份是否与本次首次登记一致。在 lab.yaml 中声明未知产品会在配置检查阶段被拒绝。
- C2 串口无输出：确认已停止旧客户机和服务并重新 build，再检查 launch.yaml 包含 `etc/sercon-port`。C3 无串口输出或 GTK 报错：检查图形窗口、WSLg、DISPLAY 和图形包；不要把无串口输出当成没有启动。

## 06　材料与源码

[入口](../../labs/LAB-05/lab.sh) · [控制组 EFI](../../labs/LAB-05/src/one.c) · [查询](../../labs/LAB-05/config/entry.ipxe) · [注册](../../labs/LAB-05/config/default.ipxe) · [Gamma](../../labs/LAB-05/config/gamma.ipxe) · [Delta](../../labs/LAB-05/config/delta.ipxe) · [维护](../../labs/LAB-05/config/maintenance.ipxe)

[DHCP 规则](../../infra/src/providers/network.py) · [注册表](../../labs/LAB-05/services/registry.py) · [运行器](../../infra/src/lab.py) · [生成配置](../../labs/LAB-05/build/dhcp.conf) · [构建清单](../../labs/LAB-05/build/manifest.yaml)

# 实验观察记录

## LAB-06 · 声明式部署管理探索

**Manifest-driven、Boot-time Deployment Decision** · C1 从固定 URI、C2 经 PXE 和 iPXE 获取同一份 `preboot.efi`。服务端按[部署清单](../../labs/LAB-06/deployment-manifest.yaml)中的序列号分配产品角色。两台机器各自执行产品探测脚本，向部署控制器上报观测状态。

### 双机实测 · C2 对照与 C1 三次启动

WSL2、QEMU/KVM，同一服务会话。先启动 C2，确认 Delta 读取 `release` 后返回 LOCAL。再按[实验手册](../lab-06/manual.html#gamma)启动 C1 三次：从默认未安装盘开始，第二次仅切换到 `gamma-v1`，第三次仅将 `desiredVersions.gamma` 改为 `2.0.0`。以下为 HTTP 日志摘录：

```text
[PRODUCT_DISCOVERY] device=DELTA-002 product=delta
[DEPLOYMENT_DECISION] device=DELTA-002 product=delta observed=3.0.0 desired=3.0.0 action=LOCAL reason=VERSION_CURRENT
[PRODUCT_DISCOVERY] device=GAMMA-001 product=gamma
[DEPLOYMENT_DECISION] device=GAMMA-001 product=gamma observed=none desired=1.0.0 action=INSTALL reason=NOT_INSTALLED
[DEPLOYMENT_DECISION] device=GAMMA-001 product=gamma observed=1.0.0 desired=1.0.0 action=LOCAL reason=VERSION_CURRENT
[DEPLOYMENT_DECISION] device=GAMMA-001 product=gamma observed=1.0.0 desired=2.0.0 action=UPDATE reason=VERSION_OUTDATED
```

C1 对决策路径先发 HEAD 再发 GET，每次启动只记录一条决策。串口显示 INSTALL 和 UPDATE 分别返回 `/images/gamma-1.0.0.img`、`/images/gamma-2.0.0.img`，LOCAL 不返回镜像路径。全程未重建 EFI、重启服务或执行实际部署。

## LAB 05 · 按 DHCP 请求能力分派

在 WSL2 Ubuntu 22.04 的临时副本中使用本机普通账户、QEMU/KVM 和固定摘要的固件。三台客户机同时启动，使用无窗口模式和 QEMU 屏幕抓图核对结果。六组实验构建成功，全部七项基础设施测试通过。本轮开机仅验证 LAB 05。

| 请求阶段 | Option 93 | iPXE User Class | 实际结果 |
|---|---:|---|---|
| C1 固件 | 16 | 无 | DHCP 只分配网络参数，固定 URL 加载 one.efi，显示 CLIENT ONE / EFI RUNNING |
| C2 网卡 ROM | 0 | 有 | 直接取得 entry.ipxe，显示 GAMMA OK |
| C3 固件 | 7 | 无 | TFTP 加载 snponly.efi |
| C3 加载后 | 7 | 有 | 取得 entry.ipxe，显示 DELTA OK |

C3 两个阶段的 MAC 均为 52:54:00:42:00:03，租约均为 192.0.2.118。生成的配置没有设备映射。首次启动时 C3 屏幕有一条 Network unreachable 发送计数，随后 IPv4 DHCP、脚本加载及注册均成功。该计数原因未确定。

将 C2 改派至维护模式后，C2 和 C3 再次启动分别获取 maintenance.ipxe 和 delta.ipxe，均跳过首次注册。改派前后 dnsmasq PID 均为 2095，持续观察到新的 DHCPACK。停止并重启 S 后，改派命令报告 MAC 尚未注册。C2 再次请求 default.ipxe 并注册为 Gamma。验证仅覆盖这三台虚拟机及标记脚本。MAC 与 SMBIOS 由客户机报告，不能用于可信身份认证。

## IaC 分支 · 以往验证

五组实验均完成 plan、build 和 check。五项自动测试通过，覆盖输入和产物、启动项、静态 URL、配置错误和磁盘内容。LAB 01–04 的历史启动记录保留在下方，本轮没有重跑这四组完整开机流程。

### LAB 04B · 同一块样本盘，两种判断

在临时副本中设置本机普通账户，使用 Ubuntu 22.04、KVM 和 OVMF 2024.02，同时启动两台虚拟机。两台各自挂载 recovery 盘的独立快照，DHCP 配置没有指定启动文件。两份 GRUB 程序分别从固件 URI 下载。

| 虚拟机 | HTTP 请求 | 串口输出 | 判断依据 |
|---|---|---|---|
| C1 | GET /gamma/boot.efi 200 | UPDATE | 本地版本 1.0.0 与目标 2.0.0 不同 |
| C2 | GET /delta/boot.efi 200 | RECOVERY | ESP 存在 recovery.flag |

这次只验证默认双机组合。两个结果都只显示在串口，没有执行更新或恢复。

## 历史实验

LAB 01–03 为 2026 年 12 月 19–20 日的历史实验摘要，时间取自实验机。前两组使用 QEMU 8.2.2、Ubuntu OVMF 2024.02-2ubuntu0.10。第三组使用 QEMU 和 OVMF。公开版整理了路径和启动脚本，以下数据来自原实验。原始抓包、截图和日志未随仓库发布。

<a id="lab00"></a>

## 00 · 没有硬盘，UEFI 还能记住什么？

[环境准备](../quickstart/QuickStart.md) · 历史实验在 WSL2 的 Ubuntu 24.04 上使用 QEMU 8.2.2、TCG 和 OVMF 2024.02-2ubuntu0.10。三轮分别启动新的 QEMU 进程，使用同一份只读固件，不挂载虚拟硬盘和网卡。

| 轮次 | 变量文件 | UEFI Shell 操作 | 串口实测 |
|---|---|---|---|
| 1 | a.fd，新副本 | `set Lab00 hello` | 返回 Shell 提示符 |
| 2 | a.fd，沿用 | `set Lab00` | `Lab00 = hello` |
| 3 | b.fd，新副本 | `set Lab00` | `Environment Variable 'Lab00' not defined` |

这次对照验证了该固件下 Shell 变量的持久化。另用管理员权限在临时网络命名空间中检查了 KVM 和单个 TAP 接口。QEMU Monitor 显示 `kvm support: enabled`，虚拟网卡连接 tap1，tap1 接入 br0。此检查未运行客户机网络启动。全新 WSL 安装和可选 GTK 菜单操作未在本轮重做。

## 01 · 指定 URI 后还需要 DHCP 吗？

| 条件 | 当时记录 | 判断 |
|---|---|---|
| DHCP 仅配地址，C1 | 21:26:20，192.0.2.116 GET /one.efi 200，屏幕 CLIENT ONE / EFI RUNNING | 已执行 |
| DHCP 仅配地址，C2 | 21:52:17，192.0.2.117 GET /two.efi 200 | 仅确认请求和响应，缺独立抓包与执行画面 |
| 静态 IPv4，C1 | 已保存 192.0.2.11，HTTP 在监听，未见 UDP 67。排除误入 PXE 的流量后，22:17:17–22:17:44 有四次 HTTPClient Discover，无应答，无 HTTP 请求 | 本轮未启动成功 |
| 静态 IPv4，C2 | 未执行 | 无结论 |

固定 URI 可以与 DHCP 地址分配并用。静态设置保存后，启动路径是否实际使用该设置仍待定位。本轮不足以判定其他固件或物理机的行为。

## 02 · 同一块网卡，三个入口

C1 的 MAC 为 52:54:00:42:00:01，三轮地址均为 192.0.2.116。服务器均指定 two.efi。按实际时间排列如下。

| 时间 | 固件入口 | 传输 | 屏幕 |
|---|---|---|---|
| 00:01:51 | LAB-ONE | GET /one.efi 200 | CLIENT ONE |
| 00:10:52 | UEFI PXEv4 | TFTP two.efi | CLIENT TWO |
| 00:14:51 | UEFI HTTPv4 | GET /two.efi 200 | CLIENT TWO |

原始记录中默认 HTTP 与 PXE 两份抓包的文件名互换，按报文归类。固定 URI 抓包另含 00:06 的 PXE 流量，未纳入第一轮。结果说明手动选择的入口影响文件来源，未测试自动 BootOrder 的回退顺序。

## 03 · 匹配网卡，错配序列号

17:12:02，C1 获得 192.0.2.116。DHCP 指定 gamma.efi，HEAD 与 GET 均返回 200。原实验记录显示响应体 4096 字节与归档程序一致。

```text
Authorized serial : GAMMA-001
Detected serial   : DELTA-001
DENY - SERIAL MISMATCH
Stopped before next stage.
```

这一轮读到了有效的模拟序列号，触发的是不匹配分支。未验证匹配或读取失败分支。序列号可由虚拟机配置修改，这个示例只演示字符串比较，不提供可信身份认证，也没有执行安装。

<a id="lab04"></a>

## 04 · GRUB 在加载内核前能读到什么？

[现版手册](../lab-04/manual.html) · 下表来自早期独立脚本的复测。使用 Ubuntu 22.04、QEMU 6.2、KVM、GRUB 2.06、virt-fw-vars 24.1.1 和 Ubuntu 24.04 提供的 OVMF 2024.02-2ubuntu0.10。固定远端目标为 2.0.0，每轮替换一块模拟盘。

| 磁盘 | 本地版本 | 本地状态 | 串口实测 | 原因 |
|---|---|---|---|---|
| current | 2.0.0 | complete | LOCAL | 版本相同 |
| outdated | 1.0.0 | complete | UPDATE | 版本不同 |
| broken | 2.0.0 | installing | STOP | 完成状态检查先于版本比较 |
| empty | 无 | 无分区 | UNKNOWN | 找不到 LABSYS |

四轮均取得三个 HTTP 文件，串口各输出一次判断。broken 和 current 的版本相同，结果不同，说明只看版本会漏掉未完成状态。卷标错误也可能导致 UNKNOWN，不能凭它断定盘上没有数据。

另一次使用 OVMF 2022.02-3ubuntu0.22.04.7 的 current 测试中，服务器记录了 HEAD 200，固件随后显示 Unexpected network error，未进入 GRUB。具体原因尚未定位。

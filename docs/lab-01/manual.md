# LAB-01 · URI-based boot 与 DHCP 分工

一台支持 UEFI HTTP Boot 的机器已经知道启动 URL。关闭网卡的 DHCP、手动填写 IPv4 地址后，它能否在没有 DHCP 服务器的情况下启动？如果仍然失败，启动项本身还有什么可以尝试？

[实验室](../../README.md) · [快速开始](../quickstart/QuickStart.md) · [实验声明](../../labs/LAB-01/lab.yaml)

<a id="paths"></a>
## 01　三台客户机的 URI-based boot

三台机器使用同一版 OVMF、同款网卡和原生 HTTP Boot。每台的 `Boot0100` 都写入指向 `192.0.2.1` 的完整 URI，不需要 DNS。DHCP 服务器开启时只分配地址，不提供启动文件。

| 尝试顺序 | 网卡 Enable DHCP | 网卡静态地址 | 启动项 IPv4 设备路径 | 固定 URI 的目标 |
|---|---|---|---|---|
| C1 · 默认配置 | 勾选 | — | DHCP | [one.efi](../../labs/LAB-01/src/one.c) |
| C2 · 关闭网卡 DHCP | 取消勾选 | `192.0.2.12/24` | DHCP | [two.efi](../../labs/LAB-01/src/two.c) |
| C3 · 启动项也改为静态 | 取消勾选 | `192.0.2.13/24` | Static，使用同一组地址参数 | [three.efi](../../labs/LAB-01/config/three.cfg) |

先用 C1 确认固定 URI 能否选中启动文件。C2 模拟在 **Device Manager → Network Device List → IPv4 Network Configuration** 中取消 `Enable DHCP` 并手填地址。此时网卡已设为静态，但启动项仍标记为 DHCP。

C3 再试一步：在[实验声明](../../labs/LAB-01/lab.yaml)中保留 `nic.ipv4: static`，另设 `httpBootIpv4: static`。[生成脚本](../../infra/src/providers/firmware.py)把启动项 IPv4 节点的 `StaticIpAddress` 置为 1，填入本机地址、掩码 `255.255.255.0` 和网关 `192.0.2.1`。这一步直接写入启动项，不要求固件菜单提供对应开关。**写入配置和固件实际采用配置，是两件需要分别核对的事。**

<a id="compare"></a>
## 02　开关 DHCP

在 Ubuntu 仓库根目录运行。第一轮开启 DHCP，先用 `plan` 核对两层配置：

```sh
bash labs/LAB-01/lab.sh plan
bash labs/LAB-01/lab.sh build
bash labs/LAB-01/lab.sh check
sudo bash labs/LAB-01/lab.sh server
```

服务显示 `READY` 后记下会话目录，在另一终端逐台启动。看到 EFI 或 GRUB 运行标记，或 `Boot0100` 明确报错后，按 Ctrl+A 再按 X 退出，再启动下一台。

```sh
sudo bash labs/LAB-01/lab.sh C1
sudo bash labs/LAB-01/lab.sh C2
sudo bash labs/LAB-01/lab.sh C3
```

在服务端按 Ctrl+C，关闭 DHCP 后重开服务，保留 HTTP 和抓包。

```sh
sudo bash labs/LAB-01/lab.sh server --no-dhcp
```

第二轮只关闭服务器端的 DHCP，不改客户机配置。记下新的会话目录，按相同顺序再启动三台。即使 C1 超时，也继续完成 C2、C3。

```sh
sudo bash labs/LAB-01/lab.sh C1
sudo bash labs/LAB-01/lab.sh C2
sudo bash labs/LAB-01/lab.sh C3
```

<a id="address"></a>
## 03　核对地址来源和失败位置

停止服务后，分别将 `SESSION` 设为两轮会话目录。按 MAC 末尾的 `01`、`02`、`03` 识别客户机；广播应答要核对 DHCP 报文中的客户机地址和事务 ID。

```sh
SESSION='labs/LAB-01/evidence/会话目录'
grep -EH 'Boot0100|Station IP|timeout|RUNNING|efinet0' "$SESSION"/C[123]-*/console.log
sudo tcpdump -nn -e -vv -r "$SESSION/boot.pcap" 'udp port 67 or udp port 68'
sudo tcpdump -nn -e -r "$SESSION/boot.pcap" 'tcp dst port 80'
grep -E '(one|two|three)\.efi' "$SESSION/http.log"
```

1. **配置是否写入？** 看串口 `Boot0100` 的 IPv4 节点。C3 应出现 `IPv4(0.0.0.0,0x0,Static,192.0.2.13,192.0.2.1,255.255.255.0)`，其中 `Static` 后才是本机地址。网卡复选框可另用 `C2 --setup` 或 `C3 --setup` 进入上面的菜单核对。
2. **实际用了哪个地址？** 比较 DHCP ACK、串口 `Station IP` 和 HTTP 请求源地址。C3 的 `net_ls_addr` 显示 GRUB 接管后的状态，不能替代下载时的抓包。
3. **在哪一步停止？** 区分没有收到 DHCP 应答、未发出 HTTP 请求、下载失败和 EFI 未执行。只统计本次 HTTP Boot 的 `HTTPClient`，不要把失败后回退到 PXE 的 `PXEClient` 算进去。

### 本次实测

以下为 QEMU/KVM、OVMF `2024.02-2ubuntu0.10` 的六次隔离启动记录。表中地址是 HTTP 请求的源地址，复现时租约可能不同。

| 客户机 | DHCP 服务器开启 | DHCP 服务器关闭 |
|---|---|---|
| C1 | `192.0.2.116` 请求 `/one.efi`，EFI 运行 | Discover 无应答，超时，无 HTTP 请求 |
| C2 | `192.0.2.117` 请求 `/two.efi`，EFI 运行 | Discover 无应答，超时，无 HTTP 请求 |
| C3 | `192.0.2.118` 请求 `/three.efi`，GRUB 运行 | Discover 无应答，超时，无 HTTP 请求 |

C3 的启动项明确显示 `Static`，但开启 DHCP 时用的是租约 `.118`，不是配置的 `.13`。关闭 DHCP 后，C3 发出 4 次 `HTTPClient` Discover，随后 `Boot0100` 超时。此时 HTTP 服务仍在监听，客户机尚未向它发起连接。**在这台机器上，固定 URI 决定了下载哪个文件，两处静态配置却都没能让 HTTP Boot 跳过 DHCP。**

## 04　从现象回到实现

UEFI 的 [IPv4 Device Path](https://uefi.org/specs/UEFI/2.10/10_Protocols_Device_Path_Protocol.html) 能表达静态地址。要解释为何这次仍然请求 DHCP，需要看这台机器使用的驱动。

在 EDK II 2024.02 中，[HttpBootDiscoverBootInfo](https://github.com/tianocore/edk2/blob/edk2-stable202402/NetworkPkg/HttpBootDxe/HttpBootClient.c#L539) 发起 DHCP，[StationIp](https://github.com/tianocore/edk2/blob/edk2-stable202402/NetworkPkg/HttpBootDxe/HttpBootDhcp4.c#L859) 取自租约，下载地址沿用[固件 URI](https://github.com/tianocore/edk2/blob/edk2-stable202402/NetworkPkg/HttpBootDxe/HttpBootClient.c#L214)。

社区的[静态 HTTP Boot 补丁和测试用例](https://github.com/tianocore/edk2/issues/9965)尝试从启动项设备路径读取静态 IPv4 地址并跳过 DHCP，这正是 C3 想验证的行为。本实验未给固件打补丁。

换到实体服务器时，可以对照具体型号的固件手册。例如查看 Dell PowerEdge 的 **HTTP Device Settings** 是否能为 HTTP 启动设备单独关闭 DHCP、填写静态地址和 URI。能填写 URL 只说明启动文件可预设；能否离开 DHCP 启动，还要核对该机的报文和执行结果。不能把本次 OVMF 的超时推广到所有 UEFI 机器。

### 扩展 · 手动配置 C1 静态 IPv4

重开无 DHCP 会话，进入固件设置。

```sh
sudo bash labs/LAB-01/lab.sh C1 --setup
```

Device Manager → Network Device List → MAC 末尾 01 → IPv4 Network Configuration。勾选 Configured，关闭 Enable DHCP，填写 192.0.2.11、255.255.255.0、网关 192.0.2.1，DNS 留空。

保存后退出客户机，在同一服务会话复用变量副本，检查 DHCP 请求与 /one.efi 下载。

```sh
sudo bash labs/LAB-01/lab.sh C1 --resume
```

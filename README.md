# UEFI HTTP Boot Lab

这是我的 UEFI 网络启动自学笔记。起点是一个很简单的问题：一台没有硬盘的电脑，开机后能做什么？我用 QEMU 模拟硬件，用 OVMF 运行 UEFI 固件，再从串口、网络报文和屏幕输出追踪启动过程。

**第一次来，建议从 [LAB 00 · 搭建 QEMU 和 OVMF](LAB-00.md) 开始。** 先启动一台没有硬盘和网卡的虚拟机，试试关机后它还能记住什么。熟悉虚拟机的读者可以直接从 [LAB 01 的环境准备](#搭建环境) 开始。

## 自学路线

接入网络后，接着观察四个问题。谁提供 IP 地址？固件选择哪个启动文件？下载到的程序能否识别设备信息不匹配？GRUB 能在引导前读取哪些磁盘信息？

LAB 01–03 只运行小型 x86-64 EFI 程序，无需系统镜像或虚拟硬盘。屏幕上的 ONE 和 TWO 标识程序，C1 和 C2 标识虚拟机。C1 显示 TWO 正是第二组实验的一个预期现象。

| 实验 | 改变的条件 | 观察结果 |
|---|---|---|
| [00](LAB-00.md) | 固件保持不变，只替换变量文件 | 同一份变量文件可跨进程保留 Shell 变量 |
| 01 | 保留固件 URI，切换 DHCP 与静态 IPv4 | C1 使用 DHCP 成功。关闭 DHCP 后仍发送 Discover，未发出 HTTP 请求 |
| 02 | 让 DHCP 与固件指定不同文件，只改变启动入口 | 固定 URI 取 one.efi，默认 HTTP 与 PXE 均取 two.efi |
| 03 | 网卡匹配，模拟序列号不匹配 | gamma.efi 读取 DELTA-001，显示拒绝 |
| [04](LAB-04.md) | 固定远端目标版本，替换四种模拟磁盘 | GRUB 分别显示 LOCAL、UPDATE、STOP、UNKNOWN |

LAB 04 有独立的[构建与运行步骤](LAB-04.md)。下方环境和操作适用于 LAB 01–03。

[逐轮结果与证据边界](RESULTS.md) · [MIT 许可证](LICENSE)

## 搭建环境

在带图形桌面或 WSLg 的 Ubuntu x86-64 上操作。需要 sudo、可用的 TAP 设备、DISPLAY 和 XDG_RUNTIME_DIR。使用 TCG 软件模拟。固件需支持 HTTP Boot，使用无 Secure Boot 的普通 4M 版本。

```bash
sudo apt update
sudo apt install qemu-system-x86 qemu-system-gui ovmf dnsmasq-base iproute2 python3 gcc-mingw-w64-x86-64-posix tcpdump
bash scripts/build-efi.sh
bash scripts/setup.sh
sudo ip -n hboot -br addr
```

在仓库根目录运行。setup 创建独立网络命名空间 hboot，若同名空间已存在会停止。br0 应显示 192.0.2.1/24，连接 tap1 和 tap2，无物理上联。不要将实验 DHCP 接到实际局域网。两个客户端分别使用 c1.fd、c2.fd 保存固件设置，第三组另用独立变量文件。

## 启动和记录

每条命令各占一个终端。HTTP 服务保持运行，切换实验时先用 Ctrl+C 停掉旧 DHCP 服务。抓包可选，每轮换一个文件名。

```bash
bash scripts/http.sh
bash scripts/dhcp.sh 1
sudo ip netns exec hboot tcpdump -ni br0 -s0 -w evidence/run01.pcap
bash scripts/vm.sh 1
```

虚拟机以暂停状态启动。在 QEMU 控制台输入 `cont`，随即在图形窗口连按 Esc。用 Boot Manager 手动选择入口。每轮拍下屏幕标识，在控制台输入 `quit` 退出，再启动下一轮。日志在 evidence/ 下。对照时间、MAC、DHCP 返回的文件、HTTP GET 或 TFTP RRQ 与最终屏幕，避免把下载成功当成程序已执行。

### 01 · 固件 URI 与地址分配

1. 在 Device Manager → Network Device List 选择尾号 01 的网卡。在 IPv4 Network Configuration 勾选 Configured 和 Enable DHCP，保存退出。
2. 同一网卡进入 HTTP Boot Configuration，描述填 LAB-ONE，选择 IP4，URI 填 `http://192.0.2.1/one.efi`，保存。重启后选 LAB-ONE。检查 DHCP 仅分配地址，随后是否出现 GET 和 CLIENT ONE。
3. 用 `bash scripts/vm.sh 2` 重复操作，网卡尾号 02，描述 LAB-TWO，路径改为 /two.efi。
4. 停掉 DHCP，保留 HTTP。C1 保留 LAB-ONE，取消 Enable DHCP，设 192.0.2.11、掩码 255.255.255.0，保存并重启。复查设置后选 LAB-ONE，观察 Discover 和 GET。完成后恢复 C1 的 DHCP 设置。

### 02 · 启动入口与文件选择

运行 `bash scripts/dhcp.sh 2`。保持 C1 的 LAB-ONE 不变，服务器向 C1 指定 two.efi。用 `bash scripts/vm.sh 1` 分三轮分别选 LAB-ONE、UEFI HTTPv4、UEFI PXEv4。比较 HTTP 路径和 TFTP 文件名。不要用抓包文件名推断协议。

### 03 · SMBIOS 序列号

运行 `bash scripts/dhcp.sh 3` 和 `bash scripts/vm-lab03.sh`，选择默认 UEFI HTTPv4。核对服务器按尾号 01 下发 gamma.efi，再比较屏幕上的 Authorized serial 和 Detected serial。程序入口在 [gamma.c](src/LAB-03/gamma.c)。

可选对照组可将 config/LAB-03/device.txt 的 serial 改为 GAMMA-001，再启动一次，预期显示 ALLOW。此对照未计入实测结果。两条分支都会停留在屏幕上。

## 结束实验

退出所有虚拟机，停止服务和抓包。仅对本次创建的网络执行 `sudo ip netns del hboot`。固件设置与记录保留在本地。下次运行 setup 会保留已有变量文件。

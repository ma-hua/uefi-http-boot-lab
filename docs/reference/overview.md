# UEFI HTTP Boot Lab · Infrastructure as Code

这是我的网络启动自学项目。我想弄清楚，从按下电源到执行第一段 EFI 程序，固件、DHCP 和 HTTP 服务各自决定了什么。

[公共默认配置](../../labs/defaults.yaml) 定义平台、网络和机器的基础参数，各实验的 `lab.yaml` 只写差异、机器身份和实验资源。用同一套工具预览、构建和检查环境，再从串口和网络请求验证自己的猜想。比如在 LAB 04B 中，两台机器看到相同的磁盘内容，却给出不同的判断。

[快速开始](../quickstart/QuickStart.md) · [MIT](../../LICENSE)

克隆后用浏览器打开 [实验总览](../index.html)，可以浏览图解、操作手册和源码。GitHub 文件页显示 HTML 源码。生成文件和运行记录的链接在本地完成对应步骤后才可用。

| 实验声明 | 要验证的问题 | 操作手册 |
|---|---|---|
| [01](../../labs/LAB-01/lab.yaml) | 写入固件 URI 后，还需要 DHCP 吗？ | [地址与启动文件](../lab-01/manual.html) |
| [02](../../labs/LAB-02/lab.yaml) | 固件 URI、HTTP 和 PXE 分别选哪个文件？ | [启动顺序](../lab-02/manual.html) |
| [03](../../labs/LAB-03/lab.yaml) | EFI 能读到模拟的 SMBIOS 序列号吗？ | [序列号比对](../lab-03/manual.html) |
| [04](../../labs/LAB-04/lab.yaml) | GRUB 能在启动内核前检查磁盘状态吗？ | [网络时序与磁盘判断](../lab-04/manual.html) |
| [04B](../../labs/LAB-04B/lab.yaml) | 两个固定 URI 能否在同一网络独立启动？ | [双机对照](../lab-04b/manual.html) |
| [05](../../labs/LAB-05/lab.yaml) | 固件 URL、BIOS iPXE 和 UEFI PXE 如何共存？ | [按 SMBIOS 注册与在线切换脚本](../lab-05/manual.html) |
| [06](../../labs/LAB-06/lab.yaml) | 如何按产品归属和目标版本生成部署决策？ | [声明式部署管理](../lab-06/manual.html) |

## 1. 准备环境

以下命令在 Ubuntu x86-64 中执行。验证环境使用 WSL2、Ubuntu 22.04、QEMU 6.2 和来自 Ubuntu 24.04 的 OVMF 2024.02。运行虚拟机需要 KVM、TUN/TAP、kvm 组和 sudo 权限。Windows/WSL2 的本地开发环境步骤见[快速开始](../quickstart/QuickStart.md)。

```bash
git clone --branch refactor/iac-2-draft https://github.com/ma-hua/uefi-http-boot-lab.git
cd uefi-http-boot-lab
sudo apt update
sudo apt install python3 python3-yaml python3-virt-firmware qemu-system-x86 dnsmasq-base iproute2 tcpdump util-linux gcc-mingw-w64-x86-64-posix binutils-mingw-w64-x86-64 grub-common grub-efi-amd64-bin e2fsprogs mtools parted
ls -l /dev/kvm /dev/net/tun
getent group kvm
```

用普通用户运行构建。把 [defaults.yaml](../../labs/defaults.yaml) 中的 `hostUser` 从 `mahua` 改成 `id -un` 显示的本地普通用户名，或仅在目标实验的 `lab.yaml` 顶层添加 `hostUser` 覆盖。仅在本地修改，提交前恢复占位值。不要使用 root 作为 hostUser。

无需导入固件即可查看合并后的完整声明：

```bash
bash labs/LAB-03/lab.sh plan --resolved
```

### 导入固件

固件不随仓库分发。请从可信来源准备配套的 OVMF_CODE_4M.fd 和 OVMF_VARS_4M.fd。若两者已在 `/usr/share/OVMF/`，直接执行 `bash labs/import-firmware.sh`。也可以单独解包 .deb，不必替换系统固件。实验验证时使用的是 Ubuntu 24.04 的 ovmf `2024.02-2ubuntu0.10`。

```bash
dpkg-deb -x /path/to/ovmf.deb /tmp/uefi-lab-ovmf
bash labs/import-firmware.sh /tmp/uefi-lab-ovmf/usr/share/OVMF
```

导入脚本不覆盖已有文件。更换固件时，先移走实验中的旧副本，再导入并重新构建。

## 2. 先读计划，再构建

**LAB 05 或全量构建**还需要 Ubuntu 22.04 的 SeaBIOS、iPXE ROM 和 snponly.efi。完成上方 OVMF 导入后执行：

```bash
sudo apt install seabios ipxe-qemu ipxe qemu-system-gui
bash labs/LAB-05/prepare.sh
```

[LAB-05](../lab-05/manual.html) 和 [LAB-06](../lab-06/manual.html#prepare) 各自导入启动资源。全量构建前，按 LAB-06 手册另行复制 `snponly.efi`。

在仓库根目录运行。以 LAB 04B 为例，`machineDefaults` 指定两台机器共用的内存、固件交互方式和磁盘；每台机器单独指定启动 URL。可在 `machines.C2` 下添加 `memoryMiB: 2048` 只改变 C2。

```bash
bash labs/LAB-04B/lab.sh plan --commands
bash labs/LAB-04B/lab.sh build
bash labs/LAB-04B/lab.sh check
```

plan 只预览；build 保存合并后的 `build/resolved.yaml` 并生成 DHCP 配置、EFI、固件变量和所需的模拟盘；check 检查清单和启动变量。查看本地 build/manifest.yaml 了解输入和输出摘要。修改公共默认配置后，需重新构建要运行的实验。磁盘 UUID 等可能变化。

## 3. 在三个终端运行双机实验

每个终端都从仓库根目录开始。先在 S 启动隔离网络，看到 READY 后保留窗口。

```bash
sudo bash labs/LAB-04B/lab.sh server
```

在另外两个终端分别运行一条命令。

```bash
sudo bash labs/LAB-04B/lab.sh C1
sudo bash labs/LAB-04B/lab.sh C2
```

对照串口的 DECISION 与 Reason。查看 labs/LAB-04B/evidence/ 下同一会话的 http.log、dhcp.log、boot.pcap 和各客户端的 launch.yaml、console.log。每台客户端按 Ctrl+A，松开后按 x 退出，最后在 S 按 Ctrl+C。每次启动使用独立磁盘快照，GRUB 仅打印判断。

## 4. 检查全部实验

```bash
set -e
for lab in labs/LAB-*/lab.sh; do
  bash "$lab" plan
  bash "$lab" build
  bash "$lab" check
done
python3 -B labs/infra/tests/integration/test_infra.py
```

测试会读取构建产物，不启动客户机。运行记录、抓包、固件、可选安装介质和磁盘均留在本地。LAB 04 只保留 GRUB 判断实验，未打包安装器。

## 5. 读源码

对照 [LAB-05](../lab-05/manual.html) 与 [LAB-06](../lab-06/manual.html)。前者用 iPXE 脚本查询和注册设备，后者由 DHCP 直接下发通用 EFI 的 URL。分派条件写在各实验的 `lab.yaml` 中。[声明解析](../../labs/infra/src/config/resolve.py) 检查资源类型和已知的固件冲突，例如 SeaBIOS 的 iPXE 入口直接指向 EFI。实际镜像能否执行由客户端启动验证。

先看[机器声明与注册策略](infra/README.md)和[技术债务清单](infra/AUDIT.md)。每台机器声明固件、网卡 ROM 和启动顺序，可覆盖共享平台参数。LAB-05 的产品、角色和脚本映射来自实验声明。

从 [model.py](../../labs/infra/src/config/model.py) 看声明校验，[network.py](../../labs/infra/src/providers/network.py) 看 DHCP 生成，接着读 [firmware.py](../../labs/infra/src/providers/firmware.py) 中的启动项编码、[build.py](../../labs/infra/src/orchestration/build.py) 中的镜像制作，最后到 [qemu.py](../../labs/infra/src/providers/qemu.py) 和 [runtime.py](../../labs/infra/src/orchestration/runtime.py) 看机器参数和会话记录。

# LAB 00 · 在没有硬盘的虚拟机里启动 UEFI

关掉一台没有硬盘的虚拟机，再开机，它还能记住上次写入的值吗？

这节课用同一份固件启动三次，只换一个文件来找答案。第一轮不用安装客户机系统，不开 DHCP，也不需要 KVM。完成后，再把虚拟网卡接入下一节的实验网络。

[返回首页](README.md) · [查看实测记录](RESULTS.md#lab00)

## 1. 先分清谁在运行什么

| 组件 | 在本实验中做什么 |
|---|---|
| Ubuntu | 运行 QEMU 的宿主环境，可以直接安装在电脑上，也可以运行在 WSL2 中 |
| QEMU | 模拟一台有 Q35 主板、CPU、内存、串口和显卡的电脑 |
| TCG / KVM | 前者用软件模拟 CPU，后者借助 Linux 的硬件虚拟化接口加速 |
| OVMF | 虚拟机开机时运行的 UEFI 固件，负责发现设备、选择并加载启动程序 |
| UEFI Shell | 本次固件自带的命令行，稍后会在这里读写变量 |

下文按窗口标明命令。看到 `Shell>` 时，键盘输入交给了虚拟机里的 UEFI Shell。退出 QEMU 后，才回到 Ubuntu。

## 2. 准备 Ubuntu x86-64

已有 Ubuntu 的读者直接跳到第 3 节。Windows 用户可以按微软的 [WSL 安装指南](https://learn.microsoft.com/zh-cn/windows/wsl/install) 操作。在管理员 PowerShell 中先检查已有发行版。

```powershell
wsl -l -v
wsl --list --online
```

如果尚未安装 Ubuntu 24.04，且在线列表中有该名称，执行以下命令。按提示重启并创建 Linux 用户。

```powershell
wsl --install -d Ubuntu-24.04
```

再次执行 `wsl -l -v`，确认 Ubuntu 对应的 VERSION 为 2。然后进入该发行版。

```powershell
wsl -d Ubuntu-24.04
```

## 3. 安装工具并检查固件

以下命令在 Ubuntu 中执行。先用 `uname -m` 确认输出为 `x86_64`。

```bash
sudo apt update
sudo apt install git qemu-system-x86 qemu-system-gui ovmf iproute2
qemu-system-x86_64 --version
dpkg-query -W ovmf
ls -lh /usr/share/OVMF/OVMF_{CODE,VARS}_4M.fd
```

尚未下载仓库时，在 Ubuntu 的家目录执行一次。已有仓库则直接进入仓库根目录。

```bash
cd ~
git clone https://github.com/ma-hua/uefi-http-boot-lab.git
cd uefi-http-boot-lab
```

## 4. 把固件程序和设置分开

`OVMF_CODE_4M.fd` 是固件程序，作为只读闪存接入。与它配套的 `OVMF_VARS_4M.fd` 是变量存储模板。给两台虚拟机各复制一份，避免共享可写状态。使用同一软件包的普通 4M 文件。

```bash
lab=$(mktemp -d)
echo "$lab"
cp /usr/share/OVMF/OVMF_VARS_4M.fd "$lab/a.fd"
cp /usr/share/OVMF/OVMF_VARS_4M.fd "$lab/b.fd"
```

保留这个终端。再次执行本节会创建新目录，之前的文件继续保留。这里的 a、b 只用于本节，不修改后续实验的 C1 和 C2。

## 5. 启动第一台虚拟机

把整个函数粘贴到同一个 Bash 终端，再运行最后一行。

```bash
boot_lab_vm() {
  qemu-system-x86_64 \
    -nodefaults -machine q35,accel=tcg -m 512M \
    -device VGA -display none -serial mon:stdio \
    -drive if=pflash,format=raw,unit=0,readonly=on,file=/usr/share/OVMF/OVMF_CODE_4M.fd \
    -drive if=pflash,format=raw,unit=1,file="$lab/$1.fd"
}
boot_lab_vm a
```

- `-nodefaults` 关闭默认设备。这里没有接入硬盘和网卡。
- `-display none` 不打开图形窗口，`-serial mon:stdio` 把串口和 QEMU 控制台接到终端。
- 两个 `pflash` 分别接入只读固件和可写变量。函数参数 a 选择 a.fd。

等启动倒计时结束，出现 `Shell>` 就说明 UEFI 已经在运行。若要看图形菜单，可以在退出后把函数里的 `-display none` 改为 `-display gtk`，重新定义函数并启动，在窗口里连按 Esc。图形模式需要桌面或 [WSLg](https://learn.microsoft.com/zh-cn/windows/wsl/tutorials/gui-apps)。

## 6. 做三次启动对照

每一轮结束时，按 **Ctrl+A**，松开后按 **x**，退出整个 QEMU 进程。只输入 `exit` 会离开 Shell 回到固件菜单。

| 轮次 | 在 Ubuntu 执行 | 看到 Shell> 后输入 | 应观察到 |
|---|---|---|---|
| 1 | 已运行的 `boot_lab_vm a` | `set Lab00 hello` | 返回提示符，随后退出 QEMU |
| 2 | `boot_lab_vm a` | `set Lab00` | 显示 `Lab00 = hello` |
| 3 | `boot_lab_vm b` | `set Lab00` | 提示变量未定义 |

三次都没有硬盘，进程和内存也都重新创建。第二轮还能读到值，第三轮只换变量文件就读不到了。这解释了为什么 [setup.sh](scripts/setup.sh) 为不同虚拟机分别保留变量文件，以及为什么重启后固件中的启动项还能存在。

## 7. 比较 TCG 与 KVM

```bash
ls -l /dev/kvm
id
```

设备存在且当前用户有读写权限时，可以在 Ubuntu 运行以下独立检查。这里用 `-S` 暂停 CPU，只验证加速器能否初始化。

```bash
printf 'info kvm\nquit\n' | qemu-system-x86_64 \
  -machine q35,accel=kvm -cpu host -nodefaults -display none -S -monitor stdio
```

看到 `kvm support: enabled` 后，可以把第 5 节的 `-machine q35,accel=tcg` 换成 `-machine q35,accel=kvm -cpu host` 再试。比较时保持同一份变量文件。若设备缺失或权限不足，LAB 00–03 可继续使用 TCG。LAB 04 的现有启动脚本需要 KVM。

## 8. 为下一节接入网络

下面是 LAB 01–03 的接线图。服务和虚拟机都运行在独立的 Linux 网络命名空间 hboot 中。

```text
       dnsmasq (DHCP)     Python (HTTP)
                   \       /
               br0  192.0.2.1/24
                /           \
              tap1          tap2
               |              |
           C1 虚拟网卡     C2 虚拟网卡
```

br0 像一台虚拟交换机。TAP 是 Linux 侧的接口，QEMU 把虚拟机网卡收发的以太网帧交给它。固件能看到虚拟网卡，Ubuntu 能看到 TAP。这里没有物理上联。

准备继续实验时，在仓库根目录按[首页的搭建步骤](README.md#搭建环境)安装依赖、构建 EFI 并运行一次 setup.sh。然后在 Ubuntu 检查接线。

```bash
ls -l /dev/net/tun
sudo ip -n hboot -br addr
sudo ip netns exec hboot bridge link
```

应看到 br0 使用 192.0.2.1/24，tap1 和 tap2 均显示 `master br0`。虚拟机未启动时，TAP 可能显示 NO-CARRIER。此时先确认桥接关系，启动客户端后再看链路。继续[启动和记录](README.md#启动和记录)，无需重复创建网络。

## 9. 遇到问题时从哪一层查起

| 现象 | 首先检查 |
|---|---|
| 找不到固件或闪存大小不符 | 核对两个文件的实际路径、4M 后缀和来源版本 |
| 没有弹出窗口 | 第 5 节默认只使用串口，先看当前终端。图形模式检查 DISPLAY 和 WSLg |
| 第二轮变量消失 | 检查是否重新执行了 mktemp，或重新复制了模板 |
| KVM 初始化失败 | 核对设备权限和宿主机虚拟化支持，先用 TCG 验证固件 |
| hboot 已存在 | 用 `sudo ip netns pids hboot` 检查占用，确认归属后按首页步骤收尾 |
| HTTP 启动只看到 HEAD 请求 | 先核对固件版本和 HTTP 日志，参考 [LAB 04 复测](RESULTS.md#lab04) |

结束本节时退出 QEMU 即可。若已搭建后续网络，按[首页清理步骤](README.md#结束实验)处理。临时目录中的两个变量文件可以保留，供下次对照使用。

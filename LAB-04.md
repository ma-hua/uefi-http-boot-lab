# LAB 04 · 用 GRUB 读取网络配置和模拟磁盘

我想弄清楚，GRUB 在加载内核之前能读到哪些信息？这次让它从 HTTP 取一个目标版本，再从虚拟磁盘读取状态。先猜一猜，如果版本相同，但上次安装没有完成，会走哪个分支？

## 准备

本节可以独立运行，不需要先运行 setup.sh 或启动前三节的服务。使用 x86-64 Linux、KVM、TAP 和独立网络命名空间。需要可用的 /dev/kvm 和支持 HTTP Boot 的非安全启动版 OVMF。建议在普通用户可读的目录中操作。

在仓库根目录执行以下命令。

```bash
sudo apt update
sudo apt install qemu-system-x86 ovmf python3-virt-firmware dnsmasq-base iproute2 python3 gcc-mingw-w64-x86-64-posix grub-common grub2-common grub-efi-amd64-bin parted mtools e2fsprogs
virt-fw-vars --help | grep set-boot-uri
bash scripts/build-lab04.sh
sudo bash scripts/vm-lab04.sh current
```

若系统固件较旧，可以将新版的 OVMF_CODE_4M.fd 和同版 OVMF_VARS_4M.fd 放入 firmware/，将最后一条改为 `sudo env LAB_OVMF="$PWD/firmware" bash scripts/vm-lab04.sh current`。实测版本见[结果表](RESULTS.md#lab04)。

## 跟踪一次启动

1. [构建脚本](scripts/build-lab04.sh)把 [embedded.cfg](config/LAB-04/embedded.cfg) 打包进 grubx64.efi，并生成四个 96 MiB 的磁盘文件。重新构建会覆盖这四个测试文件。
2. [启动脚本](scripts/vm-lab04.sh)为本轮创建隔离网络，启动 DHCP 和 HTTP。每次用干净的固件变量模板，借助 BootNext 指定一次性的 HTTP URI。虚拟机以快照模式接入一块测试盘。
3. 看到 GRUB READY 后，查看启动时打印的日志目录。http.log 应依次出现 grubx64.efi、[grub.cfg](www/LAB-04/grub.cfg) 和 [desired.cfg](www/LAB-04/desired.cfg) 的 GET 200。后两项是 GRUB 执行的脚本，只在隔离实验网使用。
4. GRUB 按卷标找到 LABSYS，用 load_env 读取 /etc/boot-lab/installation.env。它依次检查角色、完成状态、版本字段和 LABESP 上的 /EFI/BOOT/BOOTX64.EFI，最后比较两个版本字符串。
5. 在串口观察 DECISION 和 Reason，按 Ctrl+A，松开后按 x 退出。把 current 换成 outdated、broken 或 empty 再试。每次只改变挂载的磁盘。

## 自测

使用默认目标 2.0.0 运行[四组检查](scripts/verify-lab04.py)。脚本检查三个 HTTP 响应、串口目标版本和唯一的判断结果。自选固件时同样在 sudo 后加上 `env LAB_OVMF="$PWD/firmware"`。

```bash
sudo python3 scripts/verify-lab04.py
```

再做一个单变量练习。保持 current 不动，只把 desired.cfg 的目标改成 3.0.0，重新启动该场景。预期结果从 LOCAL 变为 UPDATE，无需重新打包 EFI。练习后改回 2.0.0。

## 怎么解释结果

版本比较采用字符串相等判断，本地版本更高也会显示 UPDATE。检查 EFI 文件只确认它存在。两个卷标分别搜索，本实验只挂一块盘。所有结果都停在串口显示阶段，不执行安装、更新或本地引导。

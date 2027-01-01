# LAB-03 · EFI 检查设备身份

在 Ubuntu 的仓库根目录运行命令。先按[快速开始](../quickstart/QuickStart.md)准备固件并设置 hostUser。构建后才能打开生成文件。需要排查启动问题时，可[查看 evidence](../common/evidence.md)。

当服务器给 Delta 下发 Gamma 的 EFI 程序，程序能否识别错配并停止？

## 01　启动路径与程序位置

**图 1　C1 网络启动与 SMBIOS 序列号判断**

![C1 网络启动与 SMBIOS 序列号判断](../assets/diagrams/lab-03-serial-check.png)

[C1 配置](../../labs/LAB-03/lab.yaml)

源码：[src/gamma.c](../../labs/LAB-03/src/gamma.c) · [src/uefi.h](../../labs/LAB-03/src/uefi.h)

## 实验前准备

```sh
bash labs/LAB-03/lab.sh plan --commands  # 预览启动配置和命令
bash labs/LAB-03/lab.sh build            # 构建 gamma.efi，生成 DHCP 配置
bash labs/LAB-03/lab.sh check            # 核对构建产物与实验声明
```

### 为什么保留 C 实现？

GRUB 脚本也能用 [`smbios`](../../labs/LAB-06/config/preboot.cfg) 命令读取序列号，完成本实验的全部校验。

保留 [C 实现](../../labs/LAB-03/src/gamma.c)是为了展示 EFI 程序如何直接调用 `EFI_SMBIOS_PROTOCOL`，解析 SMBIOS Type 1 记录。

C 版依赖固件提供该协议，GRUB 依赖可读的 SMBIOS 表，直接用 C 实现并无天然的兼容性优势。

## 02　启动实验

启动服务。

```sh
sudo bash labs/LAB-03/lab.sh server
```

服务显示 `READY` 后，在另一终端启动 C1。

```sh
sudo bash labs/LAB-03/lab.sh C1
```

预期读到的序列号 `DELTA-001` 与授权序列号 `GAMMA-001` 不符，输出 `DENY - SERIAL MISMATCH`。

在客户端终端按 Ctrl+A，松开后按 x 退出。在运行服务的终端按 Ctrl+C 停止服务。

> 如需正向对照，只改 lab.yaml 的 machines.C1.smbios.serial 为 GAMMA-001，重新构建后启动。预期显示 ALLOW · SERIAL MATCH。结束后还原序列号并重建。模拟序列号可修改，不能单独用于身份认证。

# LAB-02 · UEFI BootOrder：首选项与失败回退

本实验在 lab.yaml 中为 C1、C2 配置相同的启动顺序。

**`BootOrder` 决定先试哪个入口，固件配置或 DHCP 决定加载哪个文件。**

[实验首页](../../README.md) · [实验架构](#architecture) · [准备](#start) · [C1：改变首选项](#results) · [C2：验证回退](#fallback) · [查看 evidence](../common/evidence.md)

<a id="architecture"></a>
## 01　实验架构

![不同启动顺序与失败回退](../assets/diagrams/lab-02-boot-order.png)

<a id="start"></a>
## 02　准备实验

按[快速开始](../quickstart/QuickStart.md)准备固件和 `hostUser`。先停止仍在运行的客户端和服务，再在 Ubuntu 的仓库根目录依次执行：

```sh
bash labs/LAB-02/lab.sh plan --commands
bash labs/LAB-02/lab.sh build
bash labs/LAB-02/lab.sh check
```

`plan` 预览启动计划和配置；`build` 生成实验文件；`check` 验证产物与配置是否一致。

```sh
sudo bash labs/LAB-02/lab.sh server
```

看到 `READY` 后保留服务窗口，在另一个终端启动客户端。每次观察完，按 Ctrl+A，松开后按 x 退出该客户端，再进行下一次启动。

<a id="results"></a>
## 03　C1：改顺序，看固件先试哪一项

[lab.yaml](../../labs/LAB-02/lab.yaml) 中，`bootOrder` 设置 C1 的启动顺序，`httpBoot.url` 指定固件 URI，`bootFiles` 指定 DHCP 为 HTTP 和 PXE 返回的文件。

```yaml
network:
  dhcp:
    bootFiles:
      C1: {http: two.efi, pxe: two.efi}

machines:
  C1:
    bootOrder: [uri, http, pxe]
    httpBoot:
      url: http://192.0.2.1/one.efi
      ipv4:
        mode: dhcp
```

逐次启动 C1。`--boot` 仅将指定项移到本次启动的首位，其余项保持相对顺序，DHCP 配置不变。

```sh
sudo bash labs/LAB-02/lab.sh C1 --boot uri
sudo bash labs/LAB-02/lab.sh C1 --boot http
sudo bash labs/LAB-02/lab.sh C1 --boot pxe
```

| 指定首选项 | 第一个启动项 | 加载文件 | 预期串口标记 |
|---|---|---|---|
| `--boot uri` | `Boot0100` · 固件 URI | [one.efi](../../labs/LAB-02/src/one.c) | CLIENT ONE / EFI RUNNING |
| `--boot http` | `Boot0101` · DHCP HTTP | [two.efi](../../labs/LAB-02/src/two.c) | CLIENT TWO / EFI RUNNING |
| `--boot pxe` | `Boot0102` · PXE | [two.efi](../../labs/LAB-02/src/two.c) | CLIENT TWO / EFI RUNNING |

<a id="fallback"></a>
## 04　C2：不改顺序，让第一项失败

```sh
sudo bash labs/LAB-02/lab.sh C2
```

`fail.efi` 返回 `EFI_UNSUPPORTED` 后，固件应自动回退到下一启动项，运行 `two.efi`。

# LAB-01 · URI-based boot 与 DHCP 分工

在固件启动项中指定 URI 并预设静态 IPv4 地址后，OVMF 能否在没有 DHCP 服务的情况下完成启动？

[实验室](../../README.md) · [快速开始](../quickstart/QuickStart.md) · [实验声明](../../labs/LAB-01/lab.yaml)

<a id="paths"></a>
## 01　三台客户机的 URI-based boot

![三台客户机的 URI-based boot 与 DHCP 分工](../assets/diagrams/lab-01-architecture.png)

[one.efi 源码](../../labs/LAB-01/src/one.c) · [two.efi 源码](../../labs/LAB-01/src/two.c) · [three.efi 配置](../../labs/LAB-01/config/three.cfg)

三台机器的 [httpBootUrl](../../labs/LAB-01/lab.yaml) 均指向 192.0.2.1。C3 的网卡变量预设 192.0.2.13/24，网关为 192.0.2.1。启动项中的 IPv4 设备路径仍选择 DHCP。

<a id="compare"></a>
## 02　开关 DHCP

在 Ubuntu 仓库根目录运行。服务显示 READY 后，在另一终端逐台启动，按 Ctrl+A 再按 X 退出客户端。

```sh
bash labs/LAB-01/lab.sh build
bash labs/LAB-01/lab.sh check
sudo bash labs/LAB-01/lab.sh server
```

```sh
sudo bash labs/LAB-01/lab.sh C1
sudo bash labs/LAB-01/lab.sh C2
sudo bash labs/LAB-01/lab.sh C3
```

在服务端按 Ctrl+C，关闭 DHCP 后重开服务，保留 HTTP 和抓包。

```sh
sudo bash labs/LAB-01/lab.sh server --no-dhcp
```

在客户端终端重复启动 C3。

```sh
sudo bash labs/LAB-01/lab.sh C3
```

| C3 对照 | DHCP 预期 | HTTP 预期 |
|---|---|---|
| 开启 DHCP | 获得租约 | 从租约地址请求 /three.efi |
| 关闭 DHCP | Discover 无应答 | 无 /three.efi 请求 |

<a id="address"></a>
## 03　核对地址来源

以 C3 的 MAC `52:54:00:42:00:03` 匹配 DHCP 报文，再与 HTTP 请求源地址对照。GRUB 的 `net_ls_addr` 显示接管后的接口状态。

停止服务后，将 SESSION 设为对应会话目录。

```sh
SESSION='labs/LAB-01/evidence/会话目录'
sudo tcpdump -nn -e -vv -r "$SESSION/boot.pcap" '(udp port 67 or udp port 68) or (ether host 52:54:00:42:00:03 and tcp port 80)'
grep 'three.efi' "$SESSION/http.log"
```

在 EDK II 2024.02 中，[HttpBootDiscoverBootInfo](https://github.com/tianocore/edk2/blob/edk2-stable202402/NetworkPkg/HttpBootDxe/HttpBootClient.c#L539) 发起 DHCP，[StationIp](https://github.com/tianocore/edk2/blob/edk2-stable202402/NetworkPkg/HttpBootDxe/HttpBootDhcp4.c#L859) 取自租约，下载地址沿用[固件 URI](https://github.com/tianocore/edk2/blob/edk2-stable202402/NetworkPkg/HttpBootDxe/HttpBootClient.c#L214)。

2020 年，社区提交了[静态 HTTP Boot 补丁和测试用例](https://github.com/tianocore/edk2/issues/9965)，尝试从启动项的设备路径读取静态 IPv4 地址，跳过 DHCP。该议题仍开放，未见合入记录。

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

# LAB-03 · EFI 检查设备身份

服务器错误地将为 Gamma 设备准备的 gamma.efi 下发给了 Delta 设备。

## 01　如何制造并识别错配

### 服务器如何选中 gamma.efi

[lab.yaml](../../labs/LAB-03/lab.yaml) 中，dnsmasq 给 Vendor Class 包含 `HTTPClient` 的请求打上 `web` 标签，并返回 `gamma.efi` 的下载地址。Delta 设备也会收到这个地址。

```yaml
network:
  dhcp:
    noOverride: true
    matches:
      web: {vendorClass: HTTPClient, forceOptions: {60: HTTPClient}}
    bootRules:
      - {tags: [web], file: http://192.0.2.1/gamma.efi}

publish:
  gamma.efi: {efi: src/gamma.c}
```

`publish` 指定从 `src/gamma.c` 构建 `gamma.efi`。错配来自 `bootRules` 中的文件选择。构建后，可在 `labs/LAB-03/build/dhcp.conf` 中看到对应的 dnsmasq 配置（节选）。

```ini
dhcp-vendorclass=set:web,HTTPClient
dhcp-option-force=tag:web,60,HTTPClient
dhcp-boot=tag:web,http://192.0.2.1/gamma.efi
```

### 客户端如何声明自己的身份

`C1` 是实验中的虚拟机名称。QEMU 根据 `smbios` 设置设备信息。启动后，`gamma.efi` 从本机读取序列号。

```yaml
machines:
  C1:
    bootOrder: [http]
    smbios:
      manufacturer: Lab
      product: Delta
      serial: DELTA-001
      uuid: 51230000-1234-4123-8123-000000000001
```

### 引导程序如何判断

[src/gamma.c](../../labs/LAB-03/src/gamma.c) 将授权序列号写在程序里。`entry()` 调用 `read_serial()`，通过 `EFI_SMBIOS_PROTOCOL` 读取本机 SMBIOS Type 1 记录中的序列号。程序只比较序列号，`product` 不参与判断。

```c
static const wchar_t expected[] = L"GAMMA-001";

// 以下节选自 entry()
if (!read_serial(system->BootServices, serial)) {
    out->OutputString(out, L"<unavailable or invalid>\r\nDENY - SERIAL UNAVAILABLE\r\n");
    hold();
}

out->OutputString(out, serial);

unsigned i = 0;
while (expected[i] && expected[i] == serial[i]) ++i;

if (expected[i] == serial[i])
    out->OutputString(out, L"\r\nALLOW - SERIAL MATCH\r\nNext stage: test marker only.\r\n");
else
    out->OutputString(out, L"\r\nDENY - SERIAL MISMATCH\r\nStopped before next stage.\r\n");

hold();
```

如果序列号无法读取或无效，程序直接拒绝。读取成功后，程序逐字符比较，只有内容和长度完全一致才允许通过。

本实验中，`DELTA-001` 和 `GAMMA-001` 的第一个字符就不同，因此程序输出 `DENY - SERIAL MISMATCH`。所有分支最终都会调用 [`hold()`](../../labs/LAB-03/src/uefi.h) 保留结果，即使匹配成功也只显示测试标记。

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

### 对照实验：只改 SMBIOS 序列号

将 `machines.C1.smbios.serial` 从 `DELTA-001` 改为 `GAMMA-001`，保持产品名、DHCP 规则和 EFI 源码不变。重新构建并启动服务和 C1，对照[两次会话的日志](../common/evidence.md)。

两次的 `http.log` 中都应出现 `GET /gamma.efi`。第一次串口输出 `DENY - SERIAL MISMATCH`，第二次应显示 `ALLOW - SERIAL MATCH`。此时产品名仍为 `Delta`，可见程序只检查序列号。模拟序列号可以修改，不能单独用于身份认证。

结束后还原序列号并重建。

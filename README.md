# UEFI HTTP Boot Lab

网络启动自学项目：通过可复现的实验，观察固件、DHCP 和 HTTP 在启动 EFI 程序时各自的作用。

## 开始使用

- [快速开始](docs/quickstart/QuickStart.md)：在 Windows/WSL2 或 Ubuntu 中准备环境并运行 LAB-04B。
- [项目与运行说明](docs/reference/overview.md)：环境要求、固件导入、构建、运行和源码入口。
- [网页实验总览](docs/index.html)：克隆仓库后在浏览器中打开；GitHub 文件页面显示 HTML 源码。

**结束实验**　先在各客户端终端按 `Ctrl+A`，松开后按 `x` 退出虚拟机，再在服务端终端按 `Ctrl+C` 停止服务。

## 实验手册

| 实验 | 要验证的问题 |
|---|---|
| [LAB-01](docs/lab-01/manual.html) | 写入固件 URI 后，还需要 DHCP 吗？ |
| [LAB-02](docs/lab-02/manual.html) | UEFI 如何按 BootOrder 选择首选项，失败后如何回退？ |
| [LAB-03](docs/lab-03/manual.html) | EFI 能读到模拟的 SMBIOS 序列号吗？ |
| [LAB-04](docs/lab-04/manual.html) | GRUB 能在启动内核前检查磁盘状态吗？ |
| [LAB-04B](docs/lab-04b/manual.html) | 两个固定 URI 能否在同一网络独立启动？ |
| [LAB-05](docs/lab-05/manual.html) | 固件 URL、BIOS iPXE 和 UEFI PXE 如何共存？ |
| [LAB-06 · 声明式部署管理探索](docs/lab-06/manual.html) | 不同启动路径如何共用一个 EFI，由服务端按清单分配产品，并根据探测结果和目标版本做出启动时决策？ |

[labs](labs/) 包含实验声明和源码。各手册列出预期行为，运行记录保存在本地。

## 参考资料

[基础设施说明](docs/reference/infra/README.md) · [技术债务清单](docs/reference/infra/AUDIT.md) · [MIT 许可](LICENSE)

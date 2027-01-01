# LAB-04B · DHCP 不指定镜像，两台机器能否独立启动？

让两台客户机从各自的固定 URI 启动，比较两套 GRUB 策略对同一份磁盘状态的判断。

[LAB-04](../lab-04/manual.md) 由 DHCP 指定启动 URL，GRUB 通过 HTTP 加载策略和目标版本。LAB-04B 将 URI 写入各自的固件启动项，把策略打包进对应的 EFI 镜像。

## 实验架构

![同一磁盘的快照上独立执行 Gamma 和 Delta 策略](../assets/diagrams/lab-04b-architecture.png)

[启动与磁盘配置](../../labs/LAB-04B/lab.yaml) · [gamma.cfg](../../labs/LAB-04B/config/gamma.cfg) · [delta.cfg](../../labs/LAB-04B/config/delta.cfg)

固件启动 URI [machines.*.httpBoot.url](../../labs/LAB-04B/lab.yaml) · 镜像与内嵌策略 [publish](../../labs/LAB-04B/lab.yaml) · 样本盘与维护标记 [storage.disks](../../labs/LAB-04B/lab.yaml)

## 实验前准备

```sh
bash labs/LAB-04B/lab.sh plan --commands  # 预览双机配置和启动命令
bash labs/LAB-04B/lab.sh build            # 构建两份 GRUB 镜像和样本盘
bash labs/LAB-04B/lab.sh check            # 核对构建产物与实验声明
```

<a id="start"></a>
## 运行本实验

需要排查启动问题时，可[查看 evidence](../common/evidence.md)。

```sh
# 启动一次，六轮共用同一服务
sudo bash labs/LAB-04B/lab.sh server
```

<a id="check"></a>
## 对照实验与预期决策

每轮两台客户机挂载同一份样本盘的独立快照。C1 始终执行 Gamma 策略，C2 始终执行 Delta 策略，轮次间只换盘。

| 样本盘 | 对照盘 | 磁盘变化 | C1 · Gamma | C2 · Delta |
|---|---|---|---|---|
| recovery（默认） | outdated | 1.0.0，增加 recovery.flag | UPDATE | RECOVERY |
| outdated | — | 基准盘 · 1.0.0，安装完成，无标记 | UPDATE | LOCAL |
| factory-reset | outdated | 1.0.0，增加 factory-reset.flag | UPDATE | FACTORY_RESET |
| current | outdated | 仅版本从 1.0.0 升至 2.0.0 | LOCAL | LOCAL |
| broken | current | 2.0.0，安装未完成，EFI 仍在 | STOP | LOCAL |
| empty | — | 空盘，无分区 | UNKNOWN | STOP |

服务显示 `READY` 后，在两个终端各执行一条。以下为默认样本盘；选择其他样本盘时，将两条命令中的 `recovery` 替换为相同的盘名。

```sh
sudo bash labs/LAB-04B/lab.sh C1 --disk recovery
```

```sh
sudo bash labs/LAB-04B/lab.sh C2 --disk recovery
```

核对串口的 `DECISION` 和 `Reason`。退出两台客户机后，选择下一张盘并重新执行两条命令。

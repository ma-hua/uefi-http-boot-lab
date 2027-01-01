# LAB-04 · GRUB 如何根据本地安装状态决定启动路径？

在 Ubuntu 的仓库根目录运行命令。先按[快速开始](../quickstart/QuickStart.md)准备固件并设置 hostUser。构建后才能打开生成文件。需要排查启动问题时，可[查看 evidence](../common/evidence.md)。

同一台 C1、同一份 GRUB，只改变磁盘或服务器目标版本，观察判断结果。

LAB-04 由客户端 GRUB 读取服务器上的目标版本，检查本地安装状态并作出决策。[LAB-06](../lab-06/manual.md) 将决策移到服务端。客户端按产品加载探测脚本并上报状态，Deployment Controller 依据 Deployment Manifest 中的产品归属和目标版本生成部署决策。

## 实验架构

![远程 GRUB 配置与本地磁盘检查](../assets/diagrams/lab-04-architecture.png)

[启动与磁盘配置](../../labs/LAB-04/lab.yaml) · [embedded.cfg](../../labs/LAB-04/config/embedded.cfg) · [grub.cfg](../../labs/LAB-04/config/grub.cfg) · [desired.cfg](../../labs/LAB-04/config/desired.cfg)

样本盘选择 [machines.C1.disk](../../labs/LAB-04/lab.yaml) · GRUB 镜像与配置文件 [publish](../../labs/LAB-04/lab.yaml) · 样本盘与安装状态 [storage.disks](../../labs/LAB-04/lab.yaml)

## 实验前准备

```sh
bash labs/LAB-04/lab.sh plan --commands  # 预览启动配置和命令
bash labs/LAB-04/lab.sh build            # 构建 GRUB 镜像和样本盘
bash labs/LAB-04/lab.sh check            # 核对构建产物与实验声明
```

<a id="network"></a>
## 网络请求时序 · 从固件到 GRUB

![UEFI 和 GRUB 网络请求时序](../assets/diagrams/lab-04-network-sequence.png)

固件获取 EFI 后，GRUB 从内嵌入口加载判断脚本。脚本再读取目标版本。三次 HEAD 只查询文件信息，三次 GET 才传输内容。

<a id="decision"></a>
## 本地决策 · 在哪一步得出结果？

沿图中的路径向下读。若某项不满足，向右得到结果，后续检查跳过。图中高亮默认样本 `current`，判断根据 [grub.cfg](../../labs/LAB-04/config/grub.cfg) 还原，不会启动虚拟机。

![GRUB 本地决策树，选中 current 样本盘](../assets/diagrams/lab-04-local-decision.png)

| 检查 | 不满足时 |
|---|---|
| 1　成功执行 grub.cfg？（embedded.cfg 设置默认结果 STOP） | STOP · 未能加载决策脚本 |
| 2　目标版本非空？（desired.cfg → desired_version） | STOP · 缺少目标版本 |
| 3　找到 LABSYS 分区？（search → (hd0,gpt2)） | UNKNOWN · 无法确认是空盘还是分区异常 |
| 4　能读出安装记录？（load_env · /etc/boot-lab/installation.env） | STOP · 无法读取环境块 |
| 5　角色为 gamma？（device_role） | STOP · 角色缺失或不匹配 |
| 6　安装已完成？（install_status = complete） | STOP · 安装未完成 |
| 7　本地版本非空？（installed_version） | STOP · 缺少版本 |
| 8　找到 LABESP 分区？（search → (hd0,gpt1)） | STOP · 缺少启动分区 |
| 9　本地 EFI 文件存在？（/EFI/BOOT/BOOTX64.EFI） | STOP · 缺少启动文件 |
| 10　本地版本等于目标版本？（字符串精确比较） | UPDATE · 版本不一致 |

十项均满足：**LOCAL** · 版本相同，建议从本地启动。

| 样本盘 | 目标版本 | 本地状态 | 结果 |
|---|---|---|---|
| current | 2.0.0 | 2.0.0 · complete | LOCAL · 版本匹配，启动文件存在 |
| outdated | 2.0.0 | 1.0.0 · complete | UPDATE · 与目标版本不同 |
| broken | 2.0.0 | 2.0.0 · installing | STOP · 安装未完成，未比较版本 |
| empty | 2.0.0 | 未找到 LABSYS | UNKNOWN · 没有读取安装记录，不能判定允许安装 |

此处只验证文件存在，未执行本地 EFI。安装记录在磁盘上读取，服务器日志里不会出现对 installation.env 的请求。

<a id="run"></a>
## 运行本实验

```sh
# 启动 DHCP 和 HTTP 服务
sudo bash labs/LAB-04/lab.sh server
```

```sh
# 挂载 current 样本盘并启动 C1
sudo bash labs/LAB-04/lab.sh C1 --disk current
```

## 对照实验与预期决策

| 磁盘名 | 本地状态 | 目标版本 | 决定 |
|---|---|---|---|
| current | 2.0.0 · 完成 | 2.0.0 | LOCAL · 本地启动 |
| current | 2.0.0 · 完成 | 3.0.0 | UPDATE · 建议更新 |
| outdated | 1.0.0 · 完成 | 2.0.0 | UPDATE · 建议更新 |
| broken | 2.0.0 · 安装中断 | 2.0.0 | STOP · 停止 |
| empty | 空白盘 | 2.0.0 | UNKNOWN · 无法确认 |

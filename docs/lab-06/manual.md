# LAB-06 · 声明式部署管理探索

探索如何通过 Deployment Manifest 集中管理产品归属和目标版本，并在设备启动时生成部署决策。

[实验室](../../README.md) · [实验架构](#demo) · [清单与磁盘](#resources) · [准备](#prepare) · [启动对照](#gamma) · [扩展实验](#extra) · [查看 evidence](../common/evidence.md)

<a id="demo"></a>
## 01　实验架构

![产品发现、磁盘探测与部署决策](../assets/diagrams/lab-06-architecture.png)

[Pre-boot Agent](../../labs/LAB-06/config/preboot.cfg) · [Gamma 探测](../../labs/LAB-06/config/gamma/inspect-state.cfg) · [Delta 探测](../../labs/LAB-06/config/delta/inspect-state.cfg) · [状态上报](../../labs/LAB-06/config/report-state.cfg) · [Deployment Controller](../../labs/LAB-06/services/deployment_controller.py)

<a id="resources"></a>
## 02　部署清单与样本磁盘

<a id="manifest"></a>
### 期望状态

控制器每次请求都读取 [deployment-manifest.yaml](../../labs/LAB-06/deployment-manifest.yaml)。`desiredVersions` 指定目标版本，`releases` 提供 INSTALL 和 UPDATE 的镜像路径。

```yaml
productAssignments:
  gamma: [GAMMA-001]
  delta: [DELTA-002]

desiredVersions:
  gamma: "1.0.0"
  delta: "3.0.0"

releases:
  gamma:
    "1.0.0": /images/gamma-1.0.0.img
    "2.0.0": /images/gamma-2.0.0.img
  delta:
    "3.0.0": /images/delta-3.0.0.img
    "3.1.0": /images/delta-3.1.0.img
```

### 观测状态

[lab.yaml · storage.disks](../../labs/LAB-06/lab.yaml) 定义各盘的 `/etc/boot-lab/installation.env`。两种探测脚本均检查 ESP 中的 EFI 文件。

| 磁盘 | 安装状态 | 版本 | 默认设备 |
|---|---|---|---|
| gamma-uninstalled | uninstalled | none | C1 |
| gamma-v1 | complete | 1.0.0 | — |
| delta-v3 | complete | 3.0.0 | C2 |

<a id="prepare"></a>
## 03　实验执行

按[快速开始](../quickstart/QuickStart.md)导入 OVMF。在可信隔离网络中，从仓库根目录执行。

```sh
sudo apt install ipxe
mkdir -p labs/LAB-06/optional
cp /usr/lib/ipxe/snponly.efi labs/LAB-06/optional/
bash labs/LAB-06/lab.sh build
bash labs/LAB-06/lab.sh check
sudo bash labs/LAB-06/lab.sh server
```

<a id="gamma"></a>
### 双机对照与 Gamma 三次启动

保持同一服务会话、设备序列号和启动入口。实验止于部署决策，切换样本盘模拟安装完成。

| 设备 | 本轮变化 | 观测版本 | 目标版本 | 预期决策 |
|---|---|---|---|---|
| C2 | Delta 对照 | 3.0.0 | 3.0.0 | LOCAL |
| C1 ① | 初始配置 | 未安装 | 1.0.0 | INSTALL |
| C1 ② | 换盘 | **1.0.0** | 1.0.0 | LOCAL |
| C1 ③ | 调整目标 | 1.0.0 | **2.0.0** | UPDATE |

服务显示 `READY` 后，在另一终端逐行执行。每次核对串口的 `Deployment Decision`，按 Ctrl+A 再按 X 退出。

```sh
sudo bash labs/LAB-06/lab.sh C2
sudo bash labs/LAB-06/lab.sh C1
sudo bash labs/LAB-06/lab.sh C1 --disk gamma-v1
```

③ 仅将[清单](../../labs/LAB-06/deployment-manifest.yaml)中的 `desiredVersions.gamma` 改为 `"2.0.0"`，再次启动。

```sh
sudo bash labs/LAB-06/lab.sh C1 --disk gamma-v1
```

<a id="extra"></a>
## 04　扩展实验

### 调整 Delta 目标版本

将 `desiredVersions.delta` 改为 `"3.1.0"`，预期决策为 **UPDATE**。

```sh
sudo bash labs/LAB-06/lab.sh C2
```

### 将 C1 改派给 Delta

保持 C1 的固定 URI，修改产品归属并挂载 Delta 样本盘。

```yaml
productAssignments:
  gamma: []
  delta: [DELTA-002, GAMMA-001]
```

```sh
sudo bash labs/LAB-06/lab.sh C1 --disk delta-v3
```

预期串口显示 `Assigned Product: delta`，服务端收到 `/delta/inspect-state.cfg` 请求。

### 恢复配置

按 Ctrl+C 停止服务，将 `productAssignments` 和 `desiredVersions` 恢复为[初始配置](#manifest)。

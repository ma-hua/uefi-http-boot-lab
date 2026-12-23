# 实验基础设施

每个实验的 `lab.sh` 先切换到自己的目录，再调用 `../infra/lab.py`。声明和资源随实验保存，Python 在内存中建立执行计划。构建输出放在 `build/`，运行记录放在 `evidence/`。

## 从 YAML 追踪一次启动

以 LAB-05 的 C3 为例，先读 `../LAB-05/lab.yaml` 中的 `machines.C3`、`network.dhcp.bootRules` 和 `publish`。

1. `declarations.py` 定义了 `Lab`、`Machine` 和两种 DHCP 策略。字段名保留 YAML 的拼写。`schema.py` 将 YAML 绑定到 dataclass，检查重复键、字段集合、标量类型、范围和枚举。C3 的 `disk: null` 表示明确选择无盘，缺少该字段会报错。
2. `resolve.py` 的 `resolve()` 检查跨资源引用。`bootRules` 选择按请求能力分派的策略，C3 先通过 TFTP 获取 `snponly.efi`，进入 iPXE 后再通过 HTTP 获取 `entry.ipxe`。这一步不访问磁盘或启动进程。
3. `model.py` 的 `load_lab()` 串起读取、绑定、解析和文件摘要检查。新代码使用它返回的 `ResolvedLab`。旧的 `load()` 仍返回可修改的字典，供现有调用者使用。
4. `plan.py` 展示计划，`build.py` 编排构建。`publish.py` 复制加载器并渲染脚本，`firmware.py` 写入并读回 C3 的 OVMF 变量。C2 通过 SeaBIOS 加载网卡 ROM，不生成 OVMF 变量。需要磁盘的实验由 `storage.py` 制作样本。
5. `lab.py` 处理命令行、权限和锁。`runtime.py` 管理会话与进程，`network.py` 配置网桥、TAP、dnsmasq 和静态 HTTP 服务，`qemu.py` 为计划与启动生成相同的虚拟机参数。LAB-05 的 `registry.py` 在同一 HTTP 服务中提供静态下载和内存注册。`maintenance --mac` 进入会话网络命名空间，向同一地址和端口发送 `POST /maintenance/MAC`。只接受来自服务自身地址的改派请求，改派只影响当前会话中的已登记设备。

## 扩展规则

- 增加已有类型的资源时，修改对应实验的声明和输入即可。
- 增加一种结构时，先在 `declarations.py` 声明字段，再加入对应联合类型。各分支通过必填和可选字段区分，只有一个分支匹配时才会接受输入。
- 把资源间的约束与派生值放在 `resolve.py`。例如 `asset()` 统一解释旧格式的 `file`，将其区分为原样复制的二进制、GRUB 配置和 iPXE 脚本。具体命令放在对应的构建模块，并核对 `toolchain.lock`。
- 给新行为增加正反两类测试。例如临时切换首选启动项可以改变顺序，但必须保留原有 Boot 编号。

## 验证

在 Ubuntu 22.04 的 `labs/infra` 目录中运行。第一条只读取实验声明，无需固件、构建产物或 root。

```bash
python3 -B -m unittest discover -s tests -v
```

按仓库说明准备好固定版本的固件和二进制后，可以查看完整计划。

```bash
(cd ../LAB-05 && bash lab.sh plan --commands)
```

构建清单包含本目录顶层的 Python 文件。修改后需重新构建要运行的实验。以下命令会替换各实验的 `build/`，需要保留旧产物时请在独立副本中执行。

```bash
set -e
for lab in ../LAB-*/; do
    (cd "$lab" && bash lab.sh build && bash lab.sh check)
done
python3 -B ../test_infra.py
```

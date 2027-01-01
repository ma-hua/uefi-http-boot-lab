# evidence 目录

每个实验单独保存运行记录。每次启动 `server` 新建一个会话目录，同一会话内的客户机共用服务日志和抓包。每启动一次客户机，就在该会话下新建一个子目录。

```text
labs/<实验名>/evidence/
├── latest.json
└── <年月日>-<时分秒>-<服务进程号>/
    ├── defaults.yaml、lab.yaml、resolved.yaml、manifest.yaml
    ├── dhcp.conf、dhcp.log、leases
    ├── http.log、capture.log、boot.pcap
    ├── *-manual.fd
    └── <客户机名>-<纳秒时间戳>/
        ├── launch.yaml
        ├── console.log
        └── vars.fd
```

按目录名排序时，会话按启动时间排列（精确到秒），客户机记录先按名称分组，再按启动时间排列。`latest.json` 指向最近一次显示 `READY` 的会话，停服后仍保留。

## 文件索引

| 位置 | 文件 | 记录内容 |
|---|---|---|
| evidence 根目录 | `latest.json` | 会话路径、服务进程号、网络命名空间、DHCP 开关和 `dhcpPid` |
| 会话 | `defaults.yaml`、`lab.yaml` | 启动服务时保存的公共默认配置和实验声明 |
| 会话 | `resolved.yaml` | 构建时解析出的完整配置 |
| 会话 | `manifest.yaml` | 构建输入和产物的文件路径与校验值 |
| 会话 | `dhcp.conf` | 生成的 dnsmasq 配置，关闭 DHCP 时也会保存 |
| 会话 | `dhcp.log`、`leases` | 启用 dnsmasq 时的服务日志和租约，可查 MAC 与 IP 的对应关系 |
| 会话 | `http.log` | HTTP 客户端地址、请求方法、路径和响应状态码 |
| 会话 | `boot.pcap` | 实验网桥上的网络报文，包含各客户机的通信时序 |
| 会话 | `capture.log` | tcpdump 监听接口、错误和停服时的抓包与丢包统计 |
| 客户机 | `launch.yaml` | 本次启动顺序、磁盘选择、启动选项和 QEMU 命令行 |
| 客户机 | `console.log` | 串口输出和 QEMU 诊断信息，仅在图形窗口显示的内容不会写入 |
| 客户机或会话 | `vars.fd`、`*-manual.fd` | OVMF 变量文件。普通启动各用一份，`--setup` 和 `--resume` 共用会话中的手动配置副本 |

## 常用命令

在 Ubuntu 仓库根目录执行。将示例中的 `LAB-01` 换成实验目录名，自动选取最新会话。重启服务后重新执行这一条。

```sh
SESSION=$(python3 docs/common/session.py LAB-01)
```

在实验名后加 `--previous` 可选取上一轮有客户机记录的会话。以下命令按需选用。

**查看最新会话的路径和进程号**

```sh
cat labs/LAB-01/evidence/latest.json
```

**列出会话文件和客户机目录**

```sh
ls -1 "$SESSION"
```

**查看各次启动的参数**

```sh
cat "$SESSION"/*/launch.yaml
```

**在各次串口记录中搜索关键词**，可替换引号内的内容。

```sh
grep -aHinE 'error|failed|timeout' "$SESSION"/*/console.log
```

**查看 HTTP 日志末尾 20 行**

```sh
tail -n 20 "$SESSION/http.log"
```

**读取前 20 个网络报文**，加上过滤条件可缩小范围，例如在末尾追加 `'udp port 67 or udp port 68'`。

```sh
sudo tcpdump -nn -e -c 20 -r "$SESSION/boot.pcap"
```

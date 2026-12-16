# Kossi 采集 DLL 迁移 RK3588 · 成果报告

> 日期：2026-12-16 ｜ 执行：MiMo Desktop 会话 ｜ 目标机：触想 CX3588（RK3588，Ubuntu 20.04.6，厂商内核 5.10.209）
> 关联文档：本目录 `README.md`（原部署及验收方案）、`D:\mydata\ai-workplace\mimo\HANDOVER.md`（板级交接）

## 1. 结论

原 Windows 工控机上的 **KossiDataCollection.dll（混淆保护的 .NET Framework 4.6.2 程序集）**，
已在 RK3588 真机上通过 **Docker + Box64 + Wine + Windows .NET 10** 完成兼容性验证，
四项测试全部通过（含最关键的静态初始化阶段）；配套的 **纯 ARM64 OPC UA 采集镜像（reader/demo）**
也在真机通过验收。迁移的两条技术路径均已打通：

| 服务 | 用途 | 板端结果 |
|---|---|---|
| `rk-kossi-reader:1`（demo 阶段） | Python asyncua 本地回环，验证采集镜像 | **PASS demo**（6 Good + 1 预期坏节点，exit 0） |
| `rk-kossi-probe:1`（probe 阶段） | Box64+Wine+.NET10 加载原版 DLL 四阶段测试 | **PASS JSON/LOAD/DATA/CLIENT，exit 0** |

这补上了原 README §5 声明缺失的两项：**多架构构建的板端替代方案** 与 **板端验收**。

## 2. 路线决策（三选一）

| 路线 | 验证状态 | 结论 |
|---|---|---|
| Docker + Mono | 板端实测 INIT ❌：混淆模块初始化 IL 被 Mono JIT 拒绝（`InvalidProgramException IL_00df pop`，伴随 `Unknown heap type: #GUlD/#Blop` 混淆元数据告警） | **出局**——Mono 无法执行该 DLL 的运行时初始化 |
| Hangover（ARM64 Wine）+ .NET Framework 4.8 桌面 CLR | 无实证；293MB GitHub 下载过慢且构建被中止 | **弃用**（桌面 CLR 虽是 net462 原生运行时，但主线已获实证，不再投入） |
| **Box64 + Wine + Windows .NET 10（原方案）** | 原仿真（x86 主机）四阶段全过；本次板端复验四阶段全过 | **采用**——唯一有 CLIENT（混淆静态初始化）通过证据的路线，且 reader/demo 是真正要落地的采集服务 |

关键判断依据：Mono 失败点正是原 DLL 混淆器生成的模块初始化代码，而微软 CoreCLR JIT 可以执行它——
说明"能否在非 Windows 跑通"取决于 **JIT 实现** 而非 API 兼容层。

## 3. 板端验收记录

### 3.1 reader/demo（纯 ARM64，无转译）

```bash
cd /home/linaro/kossi-deploy/RK3588
sudo sh check.sh
# ...
# PASS demo: 6 valid reads and 1 expected bad node
# EXIT=0
```

输出要点：`DemoForce`/`ServerTime` 两节点三轮共 6 条 `status=Good`；
预设反例节点返回 `BadNodeIdUnknown`（0x80340000）符合预期。

### 3.2 probe（Box64 转译 + Windows .NET 10 + 原版 DLL）

```bash
cd /home/linaro/kossi-deploy/RK3588
sudo docker compose --profile legacy run --rm -T probe
```

实机输出（摘要）：

```
aarch64
[BOX64] Box64 with Dynarec v0.3.4 ... Running on Cortex-A55 with 8 cores
.NET 10.0.16 win-x64
BEGIN JSON   → PASS JSON     (Newtonsoft.Json 13.0.0.0 序列化)
BEGIN LOAD   → PASS LOAD     (KossiDataCollection 1.0.0.6 + Opc.Ua.Core/Client 1.4.365.0 引用全部解析)
BEGIN DATA   → PASS DATA     (SubNodeId 对象构造与属性)
BEGIN CLIENT → PASS CLIENT   (KOpcUaClient 静态初始化 = 混淆运行时初始化，Mono 在此失败)
PROBE_EXIT=0
```

`PASS CLIENT` 是本次迁移的核心证据：原 DLL 的混淆保护初始化在真机微软 CLR 上执行成功。

## 4. 板端构建适配（与原方案的差异）

原 README 的 probe 构建要求 amd64+arm64 双平台 BuildKit。目标板**厂商内核未编入 binfmt_misc**
（`modprobe binfmt_misc` 报 Module not found），无法注册 qemu/binfmt，amd64 阶段不可执行。
因此改用**单架构构建**，产物为板上 `RK3588/wine/Dockerfile.board`（原版 `Dockerfile` 保留未动）。

调试过程中定位并修复三个问题：

| # | 现象 | 根因 | 修复 |
|---|---|---|---|
| 1 | `wine: could not load kernel32.dll, status c0000135` | qemu-user 不伪造 `/proc/self/exe`（返回 qemu 自身路径），wine 推不出内置 DLL 目录，`x86_64-windows` 一次都未被探测 | 构建期 wineboot 改用 **box64**（伪造 self-exe，本就是为跑 wine 设计） |
| 2 | wine.inf 安装阶段 rundll32 空指针崩溃后烧 CPU 死循环（`c0000005 ip=nil`，wineboot boot event 超时） | box64 **dynarec** 与 wine10 `InstallHinfSection` 路径不兼容 | wineboot 调用加 **`BOX64_DYNAREC=0`**（仅构建期；运行期默认 dynarec，实测 CoreCLR 正常） |
| 3 | `wineserver: exec: wineserver64: Exec format error` | `wineserver` 是 shell 脚本，原生 sh `exec` x86_64 ELF 在纯 ARM64 上 ENOEXEC（原仿真在 x86 宿主可原生执行，故未暴露——即 README 所述"纯 ARM64 子进程未验证"） | 脚本改写为 **`exec box64 /usr/lib/wine/wineserver64 "$@"`** 包装 |

`Dockerfile.board` 全文：

```dockerfile
# 单架构(arm64)适配版：内核无 binfmt_misc，无法跑原版的 amd64 prep 阶段。
# 修正：qemu-user 不伪造 /proc/self/exe 导致 wine 找不到内置 DLL 目录(kernel32 c0000135)，
# 且 wineserver 脚本原生 exec x86_64 ELF 会 ENOEXEC —— 构建阶段改用 box64
# （与运行时 run.sh 同机制），并把 wineserver 包装为 box64 调用。
FROM debian:trixie-slim
RUN dpkg --add-architecture amd64 && apt-get update && \
    apt-get install -y --no-install-recommends \
        box64 wine64:amd64 \
        libx11-6 liblzma5 libbsd0 libfontconfig1 libfreetype6 libunwind8 libexpat1 libstdc++6 && \
    rm -rf /var/lib/apt/lists/*
ENV HOME=/tmp WINEPREFIX=/tmp/p WINEDEBUG=-all \
    WINELOADERNOEXEC=1 WINEPRELOADRESERVE=0-0 WINELOADER=/usr/lib/wine/wine64 \
    BOX64_LD_LIBRARY_PATH=/usr/lib/x86_64-linux-gnu:/usr/lib/wine
RUN printf '#!/bin/sh\nexec box64 /usr/lib/wine/wineserver64 "$@"\n' > /usr/lib/wine/wineserver && \
    chmod +x /usr/lib/wine/wineserver && \
    BOX64_DYNAREC=0 WINEDEBUG=+timestamp,+tid,+seh box64 /usr/lib/wine/wine64 wineboot -i && \
    /usr/lib/wine/wineserver -w && \
    test -f /tmp/p/drive_c/windows/system32/kernel32.dll && \
    tar -C /tmp -cf /prefix.tar p && rm -rf /tmp/p
COPY runtime/ /runtime/
COPY app/ /app/
COPY run.sh /run.sh
WORKDIR /app
USER 10001:10001
ENTRYPOINT ["/bin/sh","/run.sh"]
```

构建命令（板上）：

```bash
cd /home/linaro/kossi-deploy/RK3588/wine
sudo docker build -f Dockerfile.board -t rk-kossi-probe:1 .
```

## 5. 产物清单

板上（`172.20.5.46`，用户 linaro）：

| 路径 | 内容 |
|---|---|
| `/home/linaro/kossi-deploy/SHA256SUMS` | 交付物校验（已验证通过） |
| `/home/linaro/kossi-deploy/RK3588.zip` | 原工程压缩包（已解压到同名目录） |
| `/home/linaro/kossi-deploy/rk-reader-arm64.tar.gz` | 预构建 ARM64 采集镜像（已 load） |
| `/home/linaro/kossi-deploy/RK3588/` | 解压后的工程（check.sh / compose.yaml / ua/ / wine/） |
| `/home/linaro/kossi-deploy/RK3588/wine/Dockerfile.board` | 本次单架构适配 Dockerfile |
| Docker 镜像 `rk-kossi-reader:1` | demo/reader 采集镜像（linux/arm64） |
| Docker 镜像 `rk-kossi-probe:1` | probe 兼容性测试镜像（本次构建） |

本机（`D:\mydata\ai-workplace\mimo\`）：

| 路径 | 内容 |
|---|---|
| `Dockerfile.board`、`diag_wine.sh` | 适配 Dockerfile 与 wine 路径诊断脚本副本 |
| `KossiMonoTest/` | Mono 三阶段测试工程（结论：INIT ❌，留档） |
| `kossi-deploy/` | 上传板上前的交付物暂存 |

镜像重建依赖：基础镜像 `debian:trixie-slim` 需经国内镜像拉取
（`docker.m.daocloud.io/debian:trixie-slim` 打标签），Docker Hub 直连在该网络环境不可用。

## 6. 复现步骤（新板部署）

```bash
# 1. 交付物就位后校验并加载
cd ~/kossi-deploy && sha256sum -c SHA256SUMS
sudo docker load -i rk-reader-arm64.tar.gz
unzip -q -o RK3588.zip && cd RK3588

# 2. 依赖（focal 源自带 compose v2）
sudo apt-get install -y docker-compose-v2

# 3. 验收 demo（无需 PLC）
sudo sh check.sh                    # 预期 PASS demo, exit 0

# 4. 构建并运行 probe（无需 PLC、无需网络）
cd wine && sudo docker build -f Dockerfile.board -t rk-kossi-probe:1 . && cd ..
sudo docker compose --profile legacy run --rm -T probe   # 预期四阶段 PASS, exit 0
```

## 7. 后续待办

1. **现场只读采集**（`field.sh`）：需 PLC 管理员提供 Endpoint URL、安全策略、服务器证书及 NodeId 表；
   首轮 10 次 × 1000ms 采 ServerTime，再加 1～3 个测量节点与原上位机对照 10 分钟。
2. probe 四阶段通过 = 原 DLL **可加载可初始化**；实际 KDC/OPC UA 读写仍需在有 PLC 的环境
   验证（原分析指出部分 Read/Write 在静态 IL 中为占位，真实逻辑由初始化解密注入——CLIENT 通过意味着该注入已发生，
   但业务通道未测）。
3. `rk-kossi-probe:1` 与 `rk-kossi-reader:1` 建议按原 README §2 离线归档（tar + SHA256），
   与本报告一并交付。
4. 本报告与原 README 的关系：README 描述方案与现场流程，本报告记录**路线决策、板端适配与验收证据**；
   原 README §5 中"未完成板端验收"的表述可依据本报告更新。

## 8. 环境与已知问题存档

- 目标板内核 5.10.209 **无 binfmt_misc**（模块缺失）——一切依赖 binfmt 的方案在该板不可行。
- 板端 Docker Hub / GitHub 直连超时：基础镜像走 `docker.m.daocloud.io`；大型 GitHub Release 下载极慢（实测 <500KB/s）。
- `docker` 命令需 `sudo`（linaro 不在 docker 组）；板上 SSH 助手 `D:\mydata\ai-workplace\mimo\ssh_run.py`（第二参数可传超时秒数）。
- Hangover 对照组（.NET Framework 4.8 桌面 CLR 路线）构建中止于 GitHub 下载，如需桌面 CLR 对照可重新发起，
  需先解决板端 GitHub 下载速度（镜像加速或本机下载后 SFTP 传入）。

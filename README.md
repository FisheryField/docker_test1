# RK3588 工业数据采集 · 部署及验收方案

## 1. 边界与交付

目标为 64 位 Linux RK3588 主机。建议 4 GB 以上内存，预留 8 GB 磁盘，Docker Engine、Compose v2、时间同步和受控的 PLC 网段路由。先以测试机实施。全程保留原上位机，不改变 PLC 程序或设备联锁。

|服务|工作方式|网络|验收范围|
|---|---|---|---|
|demo|ARM64 Python 3.12 + asyncua 1.1.8，在同一容器内建立 OPC UA TCP 服务和客户端|仅回环|本地有效值与错误节点|
|reader|同一镜像，按配置批量 Read Value|默认桥接，出站连接指定端点|真实服务器只读采集|
|probe|Box64 + Wine + Windows .NET 10.0.16 + 原始 DLL|禁网|JSON、依赖、本地对象和静态初始化|

三者独立。reader 不调用 Kossi，不继承其地址表、缩放、单位、协议封装或业务算法。采集代码见 ua/reader.py，未实现写入、方法调用和控制接口。服务端仍应限制账号权限。没有开放入站端口。运行结束即退出，不自动重启。

## 2. 分发与离线部署

将工程压缩包及 rk-reader-arm64.tar.gz、SHA256SUMS 放到同一目录。在有 Docker 权限的终端运行。工程含专有 DLL 和 Windows 运行时，仅供获授权的内部设备使用，不推送公共仓库。现场证书和账号不随包分发。

```bash
sha256sum -c SHA256SUMS
unzip RK3588.zip
docker load -i rk-reader-arm64.tar.gz
cd RK3588
uname -m
docker info --format '{{.Architecture}}'
docker compose version
sh check.sh
```

应看到 aarch64、linux/arm64，以及 PASS demo。测试值 DemoForce=12.5 为合成值，无工程单位。两节点三轮共六条 Good。最后一条 BadNodeIdUnknown 是预设反例，应返回 null。真实采集不能接受这个错误。demo 不需要 PLC。镜像已内置依赖，Dockerfile 重建还需 python:3.12-slim-bookworm 基础镜像。若需重建，在 ARM64 设备执行 docker compose build demo，再执行 sh check.sh。ua/wheels 仅供 Linux ARM64 CPython 3.12 使用。

## 3. 现场信息与证书

由 PLC 管理员提供完整 Endpoint URL（含端口与路径）、安全模式和策略、服务器证书与独立核对的 SHA256 指纹、授权的只读身份，以及每个变量的 NodeId、命名空间 URI、数据类型、工程单位、倍率和更新时间。不要把显示名、地址偏移或其他机器的 ns 序号照搬过来。检查主机时间、证书有效期、服务器可用会话数，现场网络仅放行批准的目标与端口。

```bash
cp config/plc.example.json config/plc.json
# 将管理员签发的证书放到 certs 后核对
openssl x509 -inform DER -in certs/server.der -noout -fingerprint -sha256 -dates
openssl x509 -inform DER -in certs/client.der -noout -ext subjectAltName
```

默认 Basic256Sha256 + SignAndEncrypt。certs/client.der 为客户端 DER 证书，certs/client.pem 为配对的无口令 PEM 私钥，certs/server.der 为已核实的服务器证书。application_uri 必须匹配客户端证书 URI SAN，在服务端信任客户端证书。脚本指定服务器证书，现场仍需管理信任链、有效期与吊销状态。user 留空使用匿名身份，若需用户名，将 user 设为只读账号，密码单独保存到 certs/password，不加引号。容器 UID/GID 为 10001，按最小权限授予目录遍历及文件读取权限，私钥和密码禁止其他用户读取。配置与证书以只读方式挂载，不在镜像里。

只支持上述加密模式或匿名 None。若隔离试验台明确只支持无加密，把 security 改为 None、user 留空，并显式添加 "allow_plaintext": true。不要用此项解决生产证书错误。其他策略、用户证书身份、带口令私钥需另做适配。

## 4. 现场首轮及数据验收

先仅替换配置中的占位地址 plc.invalid 和身份参数，保留标准 ServerTime 节点 i=2258。若服务端未开放此节点，请管理员指定可读诊断节点。先核对配置，确认目标为批准的服务器后再运行。

```bash
sh field.sh
echo $?
```

每次采集结果位于 results/，按 UTC 时间与进程号命名，每行一个 JSON 对象。退出码 0 表示计划完成且所有返回值均为 Good 且非空，2 表示存在坏质量或空值，1 表示配置、连接或读取异常。Docker 自身错误可能有其他退出码。需同时核对最后一行 total、failed，连接中断的部分记录不可当成完整批次。

第二轮用现场确认的 NodeId 替换 nodes，例如以下仅展示格式，不能直接投产。

```json
{"ServerTime":"i=2258","Force01":"ns=2;s=EXAMPLE_ONLY","Position01":"ns=3;i=12345"}
```

建议首轮 10 次，间隔 1000 ms。随后先加 1～3 个测量节点，与原上位机同时对照 10 分钟，再考虑扩展。每轮一批，1～64 个节点，samples 为 1～3600，interval_ms 为 500～60000，读完后等待该间隔，非严格实时周期。单次读外层超时 12 秒。发生连接异常停止，排查后重新发起，不自动重连。

验收时核对 tag、node、value、status、code、source、server、received。时间字段缺失应记录，不能用接收时间代替源时间。质量为 Good 也要核对单位、符号、量程、倍率、变化方向和数据新鲜度。时间戳不一定随恒值变化；结合现场已知变化进行判断。由设备负责人给出偏差容限。未转换原数据，复杂类型可能输出字符串。不得以本测试替代实时闭环或联锁。

### 4.1 常驻采集（readerd）

批处理 `reader` 保留原语义用于验收；长期采集用同镜像的常驻服务：

```bash
mkdir -p results      # 属主需匹配容器 user（readerd 以 1000:1000 运行，便于宿主直接读写）
docker compose --profile field up -d readerd
docker compose --profile field ps        # STATUS 列 healthy / unhealthy 即健康状态
docker compose --profile field logs -f readerd
```

与批处理的差异：

- 断线、超时、PLC 重启不再退出：按 5s→120s 指数退避重连，连接成功即复位；`session_timeout` 默认 300000ms（配置键 `session_timeout_ms`），进程被异常杀掉时死会话 5 分钟内被 PLC 回收，避免快速重启循环占满 PLC 会话名额。
- 采集间隔按目标时刻对齐，不再叠加单轮读取耗时（消除"读完再睡"的累积漂移）。
- 每轮成功写 `/tmp/last_success`；healthcheck 以"5 分钟内是否有更新"判定 healthy/unhealthy。若 `interval_ms` 配置超过 300000，需同步放宽 compose 里 `find -mmin` 的值。
- 结果按天写入 `results/<UTC日期>.jsonl`，默认保留 7 天（配置键 `retention_days`），宿主 `results/` 持久化；Docker 日志本身已有 5MB×2 轮转。
- NaN/Inf 转 `null` 并计为坏质量（`good=false`），批处理与常驻均不再因此中断；节点按 `read_group_size`（默认 20，范围 1..64）分组读取，规避 PLC 单次读取上限 BadTooManyOperations。
- SIGTERM/SIGINT 优雅关闭会话（`stop_grace_period: 30s`）；`restart: unless-stopped` 仅兜底进程级崩溃，网络类异常由应用内退避处理。
- 启动前置条件：系统时钟已 NTP 同步（`field.sh` 已加年份检查；readerd 由宿主拉起时同样需保证，否则加密连接证书校验失败）。
- 上述配置键均为 `config/plc.json` 可选项，缺省即为文中默认值；批处理模式行为除 NaN/分组读两点修复外与原版一致。

72 小时浸泡测试（拔网线、重启 PLC、重启板子、证书临期）尚未执行，需接真实 PLC 后进行。

## 5. 原 DLL 独立兼容测试

可选。wine/app 为已经发布的 Windows 测试工程，wine/runtime 为从本机 SDK 复制的 Windows 运行时。wine/Program.cs 和 wine/wine-long.txt 分别为测试源码及上轮混合模拟记录。建议在支持多架构 BuildKit 的独立构建机生成镜像。构建器必须能执行 linux/amd64 和 linux/arm64 两种 RUN，单架构设备缺少模拟支持会报 exec format error。需要 Debian 软件源和基础镜像。该步骤无需接触现场 PLC。

```bash
docker buildx inspect --bootstrap
docker buildx build --platform linux/arm64 --load -t rk-kossi-probe:1 ./wine
docker save rk-kossi-probe:1 | gzip > probe-arm64.tar.gz
# 在目标板加载已传输的镜像
docker load -i probe-arm64.tar.gz
docker compose --profile legacy run --rm -T probe
```

第一阶段用 x64 Wine 预初始化 Windows 目录，第二阶段 ARM64 安装 Box64，复制 Wine 及依赖。启动时将前缀解包到临时目录。预期 PASS JSON、LOAD、DATA、CLIENT 且退出 0。超时 124、缺少 wineserver、kernel32、地址空间或指令错误均按未通过处理。原先模拟时 x64 可辅助启动子进程，纯 ARM64 上的 Wine 子进程与库需单独验证。板端验收已完成：RK3588 真机四阶段 PASS（见 MIGRATION-REPORT.md）。板上构建使用 wine/Dockerfile.board（单架构适配，含 wineserver 的 box64 包装修复，compose 已默认指向它）；本节的原版 Dockerfile 仅供支持双架构 BuildKit 的构建机使用。不要把 x64 辅助环境的成功等同于独立运行成功。此服务失败不阻塞 reader。

## 6. 排错与退出

- BadNodeIdUnknown：重新核对命名空间索引及标识符类型。BadUserAccessDenied：核对只读角色和节点授权。
- BadCertificate 或 BadSecurity：检查证书、时间、应用 URI、策略和服务器信任列表。连接超时先核对地址、端口、路由和防火墙。
- 只读客户端无发布端口，不依赖 host 网络。若目标在现场 VLAN，应由网络管理员验证容器出站路径。
- 停止前台采集用 Ctrl+C。必要时用 docker ps 查看 rk-kossi 相关容器，docker stop 指定本次容器。执行 docker compose --profile field --profile legacy down 清理项目网络。保留 results、配置和日志，按现场制度保管密钥。撤销测试证书授权，原 PLC 和上位机配置保持不变。
- 如需回退，停止新任务，重新加载已验证的镜像归档及配套配置，再做 demo 和小批次只读验收。

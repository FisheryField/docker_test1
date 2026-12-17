import asyncio, json, sys, math, signal, logging
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from asyncua import Client, ua
from asyncua.crypto.security_policies import SecurityPolicyBasic256Sha256

BACKOFF_START, BACKOFF_MAX = 5.0, 120.0
HEALTH_DEFAULT, RESULTS_DEFAULT = "/tmp/last_success", "/results"

def _line(**data):
    return json.dumps(dict(received=datetime.now(timezone.utc).isoformat(), **data),
                      ensure_ascii=False, default=str, allow_nan=False)

def emit(**data):
    print(_line(**data), flush=True)

def finite(v):
    """NaN/Inf -> None，由调用方标为坏质量（good=false），避免 allow_nan=False 抛错中断整批。"""
    if isinstance(v, float) and not math.isfinite(v):
        return None
    return v

def validate(cfg, daemon=False):
    url = cfg["endpoint"]
    u = urlsplit(url)
    if u.scheme != "opc.tcp" or not u.hostname or u.username or u.password or not u.port:
        raise ValueError("Expected opc.tcp://host:port/path without credentials")
    tags = cfg["nodes"]
    if not isinstance(tags, dict) or not 1 <= len(tags) <= 64:
        raise ValueError("1..64 nodes required")
    for node in tags.values():
        ua.NodeId.from_string(node)
    delay = cfg["interval_ms"]
    if type(delay) != int or not 500 <= delay <= 60000:
        raise ValueError("interval_ms 500..60000")
    group = cfg.get("read_group_size", 20)
    if type(group) != int or not 1 <= group <= 64:
        raise ValueError("read_group_size 1..64")
    count = None
    if not daemon:
        count = cfg["samples"]
        if type(count) != int or not 1 <= count <= 3600:
            raise ValueError("samples 1..3600")
    return url, u, tags, count, delay, group

def make_client(cfg, url, u):
    client = Client(url, timeout=6)
    # 死会话 5 分钟过期（原为默认 1 小时）：进程被杀时不会长期占用 PLC 会话名额
    client.session_timeout = int(cfg.get("session_timeout_ms", 300000))
    if cfg["security"] == "Basic256Sha256":
        client.application_uri = cfg["application_uri"]
        client.set_security(SecurityPolicyBasic256Sha256, "/certs/client.der",
                            "/certs/client.pem", server_certificate="/certs/server.der",
                            mode=ua.MessageSecurityMode.SignAndEncrypt)
        if cfg.get("user"):
            client.set_user(cfg["user"])
            client.set_password(Path("/certs/password").read_text().rstrip("\r\n"))
    elif cfg["security"] != "None" or cfg.get("user") or (
            u.hostname not in ("127.0.0.1", "localhost", "sim") and not cfg.get("allow_plaintext") is True):
        raise ValueError("Plaintext disabled or unsupported security policy")
    return client

async def read_round(client, tags, group):
    """按 read_group_size 分组读取，规避 PLC 单次读取上限（BadTooManyOperations）。"""
    names = list(tags)
    nodes = [client.get_node(tags[n]) for n in names]
    values = []
    for i in range(0, len(nodes), group):
        values.extend(await asyncio.wait_for(client.read_attributes(nodes[i:i + group]), 12))
    return names, values

def emit_round(round_no, tags, names, values, results_dir=None):
    bad = 0
    lines = []
    for name, dv in zip(names, values, strict=True):
        raw = dv.Value.Value if dv.Value is not None else None
        val = finite(raw)
        ok = dv.StatusCode.is_good() and val is not None  # NaN/Inf -> None -> 坏质量
        bad += int(not ok)
        lines.append(_line(sample=round_no, tag=name, node=tags[name],
                           status=dv.StatusCode.name, code=hex(dv.StatusCode.value),
                           good=ok, value=val, source=dv.SourceTimestamp,
                           server=dv.ServerTimestamp))
    text = "\n".join(lines)
    print(text, flush=True)
    if results_dir is not None:
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        with open(results_dir / f"{day}.jsonl", "a", encoding="utf-8") as fh:
            fh.write(text + "\n")
    return bad

async def collect(cfg):
    """单批采集（field.sh 验收路径）：契约与原版一致——0=全部好、2=存在坏质量、异常上抛退出 1。"""
    url, u, tags, count, delay, group = validate(cfg, daemon=False)
    bad_total = 0
    async with make_client(cfg, url, u) as client:
        for i in range(count):
            names, values = await read_round(client, tags, group)
            bad_total += emit_round(i + 1, tags, names, values)
            if i + 1 < count:
                await asyncio.sleep(delay / 1000)
    emit(total=count * len(tags), failed=bad_total)
    return 2 if bad_total else 0

async def run_daemon(cfg):
    """常驻模式：断线指数退避重连(5s→120s)、目标时刻对齐定时、优雅退出、健康文件、按天结果+保留期。"""
    url, u, tags, _, delay, group = validate(cfg, daemon=True)
    interval = delay / 1000
    health_file = Path(cfg.get("health_file", HEALTH_DEFAULT))
    results_dir = Path(cfg.get("results_dir", RESULTS_DEFAULT))
    retention = int(cfg.get("retention_days", 7))

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, stop.set)
        except NotImplementedError:
            pass

    def cleanup_results():
        if not results_dir.is_dir():
            return
        cutoff = datetime.now(timezone.utc).timestamp() - retention * 86400
        for f in results_dir.glob("*.jsonl"):
            try:
                if f.stat().st_mtime < cutoff:
                    f.unlink()
            except OSError:
                pass

    if results_dir.is_dir():
        cleanup_results()
    backoff, rounds, next_t, last_cleanup = BACKOFF_START, 0, loop.time(), loop.time()
    while not stop.is_set():
        try:
            async with make_client(cfg, url, u) as client:
                backoff = BACKOFF_START  # 连接成功即复位退避
                while not stop.is_set():
                    names, values = await read_round(client, tags, group)
                    rounds += 1
                    emit_round(rounds, tags, names, values,
                               results_dir=results_dir if results_dir.is_dir() else None)
                    health_file.write_text(datetime.now(timezone.utc).isoformat())
                    # 目标时刻对齐：周期不叠加单轮耗时；落后过多则重新对齐，不突发补跑
                    next_t += interval
                    now = loop.time()
                    if next_t <= now:
                        next_t = now + interval
                    try:
                        await asyncio.wait_for(stop.wait(), timeout=max(0.0, next_t - loop.time()))
                        break
                    except asyncio.TimeoutError:
                        pass
                    if loop.time() - last_cleanup > 86400:
                        cleanup_results()
                        last_cleanup = loop.time()
        except Exception as exc:
            emit(error=type(exc).__name__, detail=str(exc), daemon="reconnect", backoff_s=backoff)
            if stop.is_set():
                break
            try:
                await asyncio.wait_for(stop.wait(), timeout=backoff)
                break
            except asyncio.TimeoutError:
                pass
            backoff = min(backoff * 2, BACKOFF_MAX)
    emit(daemon="stopped", rounds=rounds)
    return 0

if __name__ == "__main__":
    logging.basicConfig(level=logging.ERROR)
    daemon = "--daemon" in sys.argv[1:]
    args = [a for a in sys.argv[1:] if a != "--daemon"]
    try:
        cfg = json.loads(Path(args[0]).read_text(encoding="utf-8-sig"))
        sys.exit(asyncio.run(run_daemon(cfg) if daemon else collect(cfg)))
    except Exception as exc:
        emit(error=type(exc).__name__, detail=str(exc))
        sys.exit(1)

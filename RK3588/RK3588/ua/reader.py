import asyncio, json, sys, os, logging
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from asyncua import Client, ua
from asyncua.crypto.security_policies import SecurityPolicyBasic256Sha256

def emit(**data):
    print(json.dumps(dict(received=datetime.now(timezone.utc).isoformat(), **data),
                     ensure_ascii=False, default=str, allow_nan=False), flush=True)

async def collect(cfg):
    url = cfg["endpoint"]
    u = urlsplit(url)
    if u.scheme != "opc.tcp" or not u.hostname or u.username or u.password or not u.port:
        raise ValueError("Expected opc.tcp://host:port/path without credentials")
    tags = cfg["nodes"]
    if not isinstance(tags, dict) or not 1 <= len(tags) <= 64:
        raise ValueError("1..64 nodes required")
    for node in tags.values():
        ua.NodeId.from_string(node)
    count, delay = cfg["samples"], cfg["interval_ms"]
    if type(count) != int or not 1 <= count <= 3600 or type(delay) != int or not 500 <= delay <= 60000:
        raise ValueError("samples 1..3600, interval_ms 500..60000")
    client = Client(url, timeout=6)
    secure = cfg["security"] == "Basic256Sha256"
    if secure:
        client.application_uri = cfg["application_uri"]
        await client.set_security(SecurityPolicyBasic256Sha256, "/certs/client.der",
                                  "/certs/client.pem", server_certificate="/certs/server.der",
                                  mode=ua.MessageSecurityMode.SignAndEncrypt)
        if cfg.get("user"):
            client.set_user(cfg["user"])
            client.set_password(Path("/certs/password").read_text().rstrip("\r\n"))
    elif cfg["security"] != "None" or cfg.get("user") or (
            u.hostname not in ("127.0.0.1","localhost","sim") and not cfg.get("allow_plaintext") is True):
        raise ValueError("Plaintext disabled or unsupported security policy")
    bad = 0
    async with client:
        nodes = [client.get_node(n) for n in tags.values()]
        for i in range(count):
            values = await asyncio.wait_for(client.read_attributes(nodes), 12)
            for (name, node), dv in zip(tags.items(), values, strict=True):
                ok = dv.StatusCode.is_good() and dv.Value is not None and dv.Value.Value is not None
                bad += int(not ok)
                emit(sample=i+1, tag=name, node=node, status=dv.StatusCode.name,
                     code=hex(dv.StatusCode.value), good=ok, value=dv.Value.Value if ok else None,
                     source=dv.SourceTimestamp, server=dv.ServerTimestamp)
            if i+1 < count:
                await asyncio.sleep(delay/1000)
    emit(total=count*len(tags), failed=bad)
    return 2 if bad else 0

if __name__ == "__main__":
    logging.basicConfig(level=logging.ERROR)
    try:
        sys.exit(asyncio.run(collect(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig")))))
    except Exception as exc:
        emit(error=type(exc).__name__, detail=str(exc))
        sys.exit(1)

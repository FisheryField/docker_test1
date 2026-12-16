import asyncio, sys, json, logging
from asyncua import Server, ua
from reader import collect

async def main():
    server = Server()
    await server.init()
    server.set_endpoint("opc.tcp://127.0.0.1:4840/demo/")
    server.set_security_policy([ua.SecurityPolicyType.NoSecurity])
    ns = await server.register_namespace("urn:rk3588:demo")
    await server.nodes.objects.add_variable(ua.NodeId("DemoForce", ns), "DemoForce", 12.5)
    async with server:
        cfg = dict(endpoint="opc.tcp://127.0.0.1:4840/demo/", security="None", interval_ms=500,
                   samples=3, nodes={"demo":f"ns={ns};s=DemoForce","clock":"i=2258"})
        if await collect(cfg) != 0:
            return 1
        cfg.update(samples=1,nodes={"invalid":f"ns={ns};s=missing"})
        if await collect(cfg) != 2:
            return 1
        print("PASS demo: 6 valid reads and 1 expected bad node")
        return 0

logging.basicConfig(level=logging.ERROR)
sys.exit(asyncio.run(main()))

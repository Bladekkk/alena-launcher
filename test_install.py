import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import launcher  # noqa: F401  (neoforge version patch)
import minecraft_launcher_lib as m

mc = Path(r"C:\Users\Developer\Desktop\MC launcher for alena\minecraft")
last = [0.0, 1]


def cb():
    def st(s):
        print("STATUS", s, flush=True)

    def pr(p):
        if (p / (last[1] or 1) - last[0] >= 0.05) or p >= last[1]:
            last[0] = p / (last[1] or 1)
            print(f"PROGRESS {p}/{last[1]}", flush=True)

    def mx(m):
        last[1] = m or 1
        last[0] = 0.0

    return {"setStatus": st, "setProgress": pr, "setMax": mx}


print("mc dir", mc, flush=True)
m.install.install_minecraft_version("26.3", mc, callback=cb())
print("vanilla done", flush=True)
info = m.runtime.get_version_runtime_information("26.3", mc)
print("runtime info", info, flush=True)
java = m.runtime.get_executable_path(info["name"], mc)
if not java:
    m.runtime.install_jvm_runtime(info["name"], mc, callback=cb())
    java = m.runtime.get_executable_path(info["name"], mc)
print("java", java, flush=True)
loader = m.mod_loader.get_mod_loader("neoforge")
installed = loader.install("26.3", mc, callback=cb(), java=java)
print("installed", installed, flush=True)
opts = {
    "username": "misaxqz",
    "uuid": launcher.offline_uuid("misaxqz"),
    "token": "",
    "executablePath": java,
    "gameDirectory": str(mc / "instances" / "26.3-neoforge"),
    "jvmArguments": ["-Xms1G", "-Xmx4G"],
}
cmd = m.command.get_minecraft_command(installed, mc, opts)
print("CMD", " ".join(str(c) for c in cmd[:8]), flush=True)
print("DONE", flush=True)

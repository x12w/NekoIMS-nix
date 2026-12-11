import ipaddress
import json
import os
from pathlib import Path

from paths import state


def prepare(line, pcscf, iface, sim_socket):
    line.update(
        pcscf=str(ipaddress.ip_address(pcscf)),
        interface="ims0",
        simcard_server="unix:" + str(sim_socket),
        ctrl_tcp=True,
        ctrl_tcp_listen="127.0.0.1:4444",
        httpd=False,
        audio_device="default",
    )
    line.setdefault(
        "p_access_network_info",
        (
            "IEEE-802.11"
            if (Path("/sys/class/net") / iface / "wireless").is_dir()
            else "IEEE-802.3"
        ),
    )
    return line


if __name__ == "__main__":
    os.umask(0o077)
    line = json.loads((state / "line.json").read_text())
    pcscf = (state / "tunnel/pcscf").read_text().split()[0]
    iface = (state / "iface").read_text().strip()
    prepare(line, pcscf, iface, state / "tunnel/simcard.sock")
    new = state / "ims.new"
    new.write_text(json.dumps(line))
    new.replace(state / "ims.json")

import contextlib
import io
import json
import os
import sys
from pathlib import Path

import mkconfig
from carriers import GatewayResolver, SetupError, select_network
from paths import state


def configure(resolve, index=None):
    if index is None:
        from smartcard.System import readers

        usim = mkconfig.load_simcard_server().Usim
        for index in range(len(readers())):
            try:
                usim(index).imsi()
            except Exception:
                continue
            break
        else:
            raise SetupError("没有找到可读取的 SIM。请插入 PC/SC 读卡器并启用卡配置。")

    home = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    custom = home / "nekoims/carrier-bundles"
    network = {}

    def select(ident, bundles_dir):
        plmn, profile, standard, addresses = select_network(
            ident, Path(bundles_dir), custom, resolve
        )
        network.update(plmn=plmn, addresses=addresses, reader=index)
        network["profile"] = profile
        return profile, plmn[3:], standard, plmn

    tmp = state / "line.card.tmp"
    args = ["--sim", "pcsc", "--reader", str(index), "--output", str(tmp), "--force"]
    imei = os.environ.get("NEKOIMS_IMEI")
    if imei:
        if not mkconfig.imei_ok(imei):
            raise SetupError("NEKOIMS_IMEI 需要填写设备实际使用的有效 15 位 IMEI。")
        args += ["--imei", imei]
    try:
        # mkconfig diagnostics include IMSI/IMPI. Keep these off the desktop and journal.
        with contextlib.redirect_stderr(io.StringIO()):
            mkconfig.main(args, carrier_selector=select)
        line_file = state / "line.json"
        line = json.loads(tmp.read_text())
        if line_file.is_file() and not line.get("msisdn"):
            previous = json.loads(line_file.read_text())
            if previous.get("impi") == line["impi"] and previous.get("msisdn"):
                line["msisdn"] = previous["msisdn"]
                tmp.write_text(json.dumps(line))

        plmn = network["plmn"]
        directory = state / "tunnel/carriers" / plmn
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        profile_tmp = directory / "profile.tmp"
        profile_tmp.write_text(json.dumps(network.pop("profile")))
        profile_tmp.replace(directory / (plmn + ".json"))
        tmp.replace(line_file)
        return network
    except SystemExit as exc:
        raise SetupError(
            f"无法读取读卡器 {index} 的 SIM 身份，请检查卡和读卡器。"
        ) from exc
    finally:
        tmp.unlink(missing_ok=True)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        index = os.environ.get("NEKOIMS_READER")
        if index is not None and not (index.isascii() and index.isdigit()):
            raise SetupError("NEKOIMS_READER 需要填写从 0 开始的读卡器序号。")
        port = int(sys.argv[1])
        network = configure(GatewayResolver(port), int(index) if index else None)
        print(json.dumps(network))
    except SetupError as exc:
        print(exc, file=sys.stderr)
        sys.exit(1)
    except Exception:
        print(
            "无法生成 SIM 配置，请检查 PC/SC 服务、读卡器和运营商配置。",
            file=sys.stderr,
        )
        sys.exit(1)

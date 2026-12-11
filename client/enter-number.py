import json
import os
import subprocess

from paths import state
from phone_numbers import home_region, number

dialog = "@zenity@/bin/zenity"
label = "SIM 没有提供本机号码。可以输入带 + 和国家代码的号码，也可以使用卡上的注册身份继续。"
os.umask(0o077)
while True:
    ans = subprocess.run(
        [
            dialog,
            "--entry",
            "--title=NekoIMS 本机号码",
            "--text=" + label,
            "--width=520",
            "--ok-label=使用号码",
            "--cancel-label=跳过",
        ],
        capture_output=True,
        text=True,
    )
    if ans.returncode:
        break
    own = number(ans.stdout.strip(), home_region(), short_codes=False)
    if own:
        line = json.loads((state / "line.json").read_text())
        line["msisdn"] = own
        tmp = state / "line.number.tmp"
        tmp.write_text(json.dumps(line))
        tmp.replace(state / "line.json")
        break
    label = "请输入完整的国际号码，例如 +44 7700 900123。"

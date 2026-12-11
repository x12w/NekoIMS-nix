import importlib.util

spec = importlib.util.spec_from_file_location(
    "dialer", "@nekoims@/share/nekoims/dialers/strongswan-dialer.py"
)
dialer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dialer)
standard_conf = dialer.strongswan_conf
standard_connection = dialer.connection


def local_conf(*args, **kwargs):
    return standard_conf(*args, **kwargs).replace(
        "charon {\n",
        "charon {\n  port = 14500\n  port_nat_t = 4500\n  keep_alive = 10s\n",
        1,
    )


def local_connection(*args, **kwargs):
    cfg = standard_connection(*args, **kwargs)
    cfg[dialer.CONN].update(local_port="14500", remote_port="500")
    return cfg


dialer.strongswan_conf = local_conf
dialer.connection = local_connection
dialer.main()

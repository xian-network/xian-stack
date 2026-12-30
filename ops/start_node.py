"""Opt-in recovery for an existing Xian node in the core container."""
import argparse
import asyncio
import base64
import fcntl
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import threading
import tomllib
import urllib.request

HOME = Path.home() / ".cometbft"
CORE = Path.cwd() / "xian-core"


def check_identity(chain, address):
    if not chain or chain != os.environ["XIAN_CHAIN_ID"]:
        raise ValueError("unexpected chain ID")
    if address != os.environ["XIAN_VALIDATOR_ADDRESS"].upper():
        raise ValueError("unexpected validator address")


def preflight():
    for name in ("XIAN_CHAIN_ID", "XIAN_VALIDATOR_ADDRESS"):
        if not os.environ.get(name):
            raise ValueError(f"{name} must be set")
    config = tomllib.loads((HOME / "config/config.toml").read_text())
    if config.get("priv_validator_laddr"):
        raise ValueError("remote signers require a separate recovery procedure")
    if config.get("db_backend", "goleveldb") != "goleveldb":
        raise ValueError("expected GoLevelDB storage")
    for key, path in {
        "genesis_file": "config/genesis.json",
        "priv_validator_key_file": "config/priv_validator_key.json",
        "priv_validator_state_file": "data/priv_validator_state.json",
        "node_key_file": "config/node_key.json",
        "db_dir": "data",
    }.items():
        target = HOME / path
        present = target.is_dir() if key == "db_dir" else target.is_file() and target.stat().st_size
        if config.get(key, path) != path or not present:
            raise ValueError(f"expected existing {path} at the default location")
    if not any((HOME / "xian/contract_state").iterdir()):
        raise ValueError("empty contract state")
    for db in ("blockstore.db", "state.db"):
        if not (HOME / "data" / db / "CURRENT").is_file():
            raise ValueError(f"missing LevelDB metadata for {db}")

    last = json.loads((HOME / "data/priv_validator_state.json").read_text())
    signed = int(last["height"])
    applied = json.loads((HOME / "xian/__latest_block.json").read_text())["height"]
    if type(applied) is not int or applied <= 0 or signed not in (applied, applied + 1):
        raise ValueError("check application and signing heights manually")
    if (
        last.get("step") not in (1, 2, 3)
        or last.get("round", -1) < 0
        or not last.get("signature")
        or not last.get("signbytes")
    ):
        raise ValueError("incomplete signing state")

    # Derive the address from CometBFT's public output. Never log the key file.
    pub = json.loads(subprocess.check_output(["./cometbft", "show-validator"]))
    if pub["type"] != "tendermint/PubKeyEd25519":
        raise ValueError("only local Ed25519 validators are supported")
    raw = base64.b64decode(pub["value"], validate=True)
    if len(raw) != 32:
        raise ValueError("invalid Ed25519 public key")
    address = hashlib.sha256(raw).hexdigest()[:40]
    genesis = json.loads((HOME / "config/genesis.json").read_text())
    check_identity(genesis["chain_id"], address.upper())
    bds = config["xian"]["block_service_mode"]
    if not isinstance(bds, bool):
        raise ValueError("invalid block_service_mode")
    return "up-bds" if bds else "up"


async def wait_for_database():
    import asyncpg
    from xian.services.bds.config import Config

    cfg = Config("config.json")
    while True:
        try:
            conn = await asyncpg.connect(
                host=cfg.get("db_host"), port=cfg.get("db_port"),
                user=cfg.get("db_user"), password=cfg.get("db_pass"),
                database=cfg.get("db_name"), timeout=5,
            )
        except (OSError, asyncpg.CannotConnectNowError):
            print("Waiting for BDS PostgreSQL")
            await asyncio.sleep(3)
        else:
            await conn.close(timeout=5)
            return


def health():
    with urllib.request.urlopen("http://127.0.0.1:26657/status", timeout=3) as response:
        result = json.load(response)["result"]
    check_identity(result["node_info"]["network"], result["validator_info"]["address"])


def start():
    target = preflight()
    if target == "up-bds":
        asyncio.run(wait_for_database())
    stopping = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stopping.set())
    subprocess.run(["make", target], cwd=CORE, check=True)
    stopping.wait()
    subprocess.run(["make", "down"], cwd=CORE, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--health", action="store_true")
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--start", action="store_true")
    args = parser.parse_args()
    if args.health:
        health()
    elif args.check:
        print("Preflight passed for make", preflight())
    else:
        # Keep a local advisory lock for the lifetime of this launcher.
        with (HOME / "config/config.toml").open("rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            start()

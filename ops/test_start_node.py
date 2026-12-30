"""Run without Docker, network access, validator secrets or real node data."""
import asyncio
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import AsyncMock, Mock, patch

import start_node as node


class RecoveryTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / ".cometbft"
        for path in ("config", "data/state.db", "data/blockstore.db", "xian/contract_state"):
            (self.home / path).mkdir(parents=True)
        for path in ("config/priv_validator_key.json", "config/node_key.json",
                     "data/state.db/CURRENT", "data/blockstore.db/CURRENT", "xian/contract_state/test"):
            (self.home / path).write_text("fixture")
        self.config = self.home / "config/config.toml"
        self.config.write_text("[xian]\nblock_service_mode = false\n")
        (self.home / "config/genesis.json").write_text('{"chain_id":"local-test"}')
        (self.home / "xian/__latest_block.json").write_text('{"height":42}')
        self.state = self.home / "data/priv_validator_state.json"
        self.state.write_text(json.dumps(dict(height="42", round=0, step=3,
                                              signature="fixture", signbytes="fixture")))
        raw = bytes(range(32))
        self.pub = json.dumps({"type": "tendermint/PubKeyEd25519",
                               "value": base64.b64encode(raw).decode()})
        self.address = hashlib.sha256(raw).hexdigest()[:40].upper()
        self.enterContext(patch.object(node, "HOME", self.home))
        self.enterContext(patch.dict(os.environ, HOME=str(self.root), XIAN_CHAIN_ID="local-test",
                                     XIAN_VALIDATOR_ADDRESS=self.address))

    def test_selects_existing_make_target(self):
        with patch("subprocess.check_output", return_value=self.pub):
            self.assertEqual(node.preflight(), "up")
            self.config.write_text("[xian]\nblock_service_mode = true\n")
            self.assertEqual(node.preflight(), "up-bds")

    def test_requires_both_settings_even_if_compose_accepts_empty_values(self):
        for name in ("XIAN_CHAIN_ID", "XIAN_VALIDATOR_ADDRESS"):
            with self.subTest(name=name), patch.dict(os.environ, {name: ""}):
                with self.assertRaisesRegex(ValueError, name):
                    node.preflight()

    def test_refuses_remote_signer(self):
        self.config.write_text('priv_validator_laddr = "unix:///tmp/signer.sock"')
        with self.assertRaisesRegex(ValueError, "remote signers"):
            node.preflight()

    def test_refuses_wrong_identity(self):
        with patch("subprocess.check_output", return_value=self.pub):
            for key in ("XIAN_CHAIN_ID", "XIAN_VALIDATOR_ADDRESS"):
                with self.subTest(key=key), patch.dict(os.environ, {key: "wrong"}):
                    with self.assertRaisesRegex(ValueError, "unexpected"):
                        node.preflight()

    def test_refuses_unsafe_state_before_running_commands(self):
        with patch("subprocess.check_output") as show, patch("subprocess.run") as run:
            for height in ("0", "41", "44"):
                self.state.write_text(json.dumps({"height": height}))
                with self.assertRaisesRegex(ValueError, "heights"):
                    node.start()
            self.state.write_text('{"height":"42"}')
            with self.assertRaisesRegex(ValueError, "incomplete"):
                node.start()
            self.state.unlink()
            with self.assertRaisesRegex(ValueError, "priv_validator_state"):
                node.start()
            show.assert_not_called()
            run.assert_not_called()

    def test_bds_waits_for_postgres(self):
        conn = AsyncMock()
        pg = Mock(CannotConnectNowError=RuntimeError)
        pg.connect = AsyncMock(side_effect=[OSError(), RuntimeError(), conn])
        modules = {"asyncpg": pg, "xian.services.bds.config": Mock()}
        with patch.dict(sys.modules, modules), patch("asyncio.sleep") as sleep:
            asyncio.run(node.wait_for_database())
        self.assertEqual(sleep.await_count, 2)
        conn.close.assert_awaited_once()

    def test_health_checks_rpc_identity(self):
        result = {"node_info": {"network": "local-test"}, "validator_info": {"address": self.address}}
        with patch("urllib.request.urlopen") as get:
            get.return_value = io.BytesIO(json.dumps({"result": result}).encode())
            node.health()
            get.side_effect = OSError("no RPC")
            with self.assertRaises(OSError):
                node.health()

    def test_single_start_and_shutdown(self):
        # Exercise the actual CLI, advisory lock, SIGTERM and make dispatch.
        fake = self.root / "cometbft"
        fake.write_text("#!/bin/sh\necho '" + self.pub + "'\n")
        fake.chmod(0o700)
        core = self.root / "xian-core"
        core.mkdir()
        (core / "Makefile").write_text("up down:\n\t@echo $@ >> calls\n")
        cmd = [sys.executable, str(Path(node.__file__).resolve())]
        subprocess.run(cmd + ["--check"], cwd=self.root, check=True)
        calls = core / "calls"
        self.assertFalse(calls.exists())
        with subprocess.Popen(cmd + ["--start"], cwd=self.root) as proc:
            try:
                for _ in range(100):
                    if calls.exists() or proc.poll() is not None:
                        break
                    time.sleep(0.05)
                self.assertEqual(calls.read_text(), "up\n")
                other = subprocess.run(cmd + ["--start"], cwd=self.root, capture_output=True, timeout=5)
                self.assertIn(b"BlockingIOError", other.stderr)
            finally:
                proc.terminate()
                proc.wait(timeout=5)
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(calls.read_text(), "up\ndown\n")

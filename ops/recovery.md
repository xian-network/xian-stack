# Validator reboot recovery

Use this override only on a configured, previously signing node with the
standard local CometBFT Ed25519 signer, GoLevelDB and Python 3.11 core image.
It skips startup-time package installs. Build the image with the same core
and contracting revisions as the mounted source before relying on it.

**Only one machine may sign with this key.** Disable any failover signer and
prevent old hosts from starting before enabling recovery. The launcher checks
local files and takes an advisory lock against another copy of the launcher
on the same config file. It cannot detect another host, a manual start or
a rollback of the entire data directory. Never enable it on a copied snapshot.
Test a restart with a disposable validator on an isolated network first.

## Check the running node

Use the public chain ID and 40-character validator address from a trusted
record of your node. Do not enter a private key. Run from the stack root.
For core-only nodes omit `-f docker-compose-core-bds.yml`.

```sh
export XIAN_CHAIN_ID='<chain ID>'
export XIAN_VALIDATOR_ADDRESS='<public address>'
recovery_compose() {
  docker compose -f docker-compose-core.yml -f docker-compose-core-bds.yml \
    -f docker-compose-autostart.yml "$@"
}
recovery_compose config --quiet
recovery_compose exec -T -e XIAN_CHAIN_ID="$XIAN_CHAIN_ID" \
  -e XIAN_VALIDATOR_ADDRESS="$XIAN_VALIDATOR_ADDRESS" core \
  python3 - --check < ops/start_node.py
```

Check that the reported target matches the deployment. The launcher uses
`[xian].block_service_mode` in config.toml to select `up-bds` or `up`.
It requires nonempty contract state and a positive application height.
Signing state must be at that height or one ahead, as a vote can precede
application of a block. Investigate any refusal before proceeding. Never
reset signing state to pass the check.

## Enable during a maintenance window

The following command **recreates core and resumes signing**. It leaves
PostgreSQL and PostGraphile running. For BDS, the launcher waits for a
connection to the configured PostgreSQL database before starting services.

```sh
recovery_compose up -d --no-deps --no-build core
recovery_compose ps
recovery_compose logs --tail 40 core
curl -fsS http://127.0.0.1:26657/status
```

Docker retains the settings across reboots. Keep using the same Compose
files and exported values for future container changes. Running the normal
`make core-bds-up` or `make core-bds-shell` can recreate core without the
override. Use `recovery_compose exec core bash` for a shell.

Docker health checks verify local RPC identity. Also monitor new block times,
commit signatures and BDS freshness externally. An unhealthy status alone
does not restart a running container.

## Stop or revert

Use `recovery_compose stop core` before maintenance or failover. Confirm the
container has stopped. The `unless-stopped` policy respects a deliberate
container stop across reboots. Running only `make down` inside the container
leaves automatic signing enabled on the next container start.

To return to manual operation, stop core as above, then recreate just core
without the override. Omit the BDS file for a core-only node.

```sh
docker compose -f docker-compose-core.yml -f docker-compose-core-bds.yml \
  up -d --no-deps --no-build --force-recreate core
```

Use the normal manual start command only after verifying signer exclusivity.

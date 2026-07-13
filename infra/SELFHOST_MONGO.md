# Self-hosting MongoDB + migrating off Atlas

This adds a self-hosted MongoDB to `infra/docker-compose.yml` and a script to
migrate the existing Atlas database into it.

## Why it's set up this way

- **Replica set (single node).** Prisma requires MongoDB to run as a replica set
  (it uses transactions). That's why `mongod` runs with `--replSet rs0` and a
  one-shot `mongo-init` service runs `rs.initiate()`.
- **Keyfile + auth.** MongoDB requires an internal-auth keyfile whenever access
  control and replication are enabled together. `mongo-keyfile` generates it once
  with the right owner (`999:999`) and permissions (`400`).
- **Loopback-only port.** `27017` is published on `127.0.0.1` only — reachable
  from the VM host (for migration/admin) but not the public internet.

## 1. Configure credentials

```bash
cp infra/.env.example infra/.env
# edit infra/.env → set a strong MONGO_ROOT_PASSWORD
```

`docker compose` auto-loads `infra/.env` when you run it from the `infra/` dir.

## 2. Bring the database up

```bash
cd infra
docker compose up -d mongo-init      # starts mongo-keyfile → mongo → initiates the replica set
docker compose ps                    # wait until `mongo` shows healthy (~30–60s the first time)
```

## 3. Migrate the Atlas data in

Run this **on the VM** (it needs to reach both Atlas and the local DB).

Prerequisites:
- The VM's public IP is allow-listed in **Atlas → Network Access**.
- `infra/.env` has the Mongo credentials.
- `apps/api/.env` still holds the current Atlas `DATABASE_URL` (the script reads
  it as the migration source), **or** pass the source URI explicitly.

```bash
./infra/migrate-mongo.sh
# or, explicit source:
./infra/migrate-mongo.sh "mongodb+srv://user:pass@cluster0.xxxx.mongodb.net/multiagent"
```

The script builds a small `mongodb-database-tools` image, `mongodump`s the source,
and `mongorestore --drop`s it into the self-hosted DB. It's re-runnable.

## 4. Point the API at the self-hosted DB

Edit `apps/api/.env`:

```
DATABASE_URL=mongodb://root:<MONGO_ROOT_PASSWORD>@mongo:27017/multiagent?replicaSet=rs0&authSource=admin
```

`replicaSet=rs0` and `authSource=admin` are both required. `mongo` is the compose
service name (resolvable on the internal network from the API container).

Then bring everything up:

```bash
cd infra
docker compose up -d
```

## Verify

```bash
# from the VM host — note directConnection (the RS advertises the internal name 'mongo')
docker run --rm --network host mongo:7 mongosh \
  "mongodb://root:<pw>@localhost:27017/multiagent?authSource=admin&directConnection=true" \
  --quiet --eval 'db.getCollectionNames()'
```

You should see your collections. Confirm the API is talking to it via the app.

## Notes / operations

- **Backups:** `docker run --rm --network host -v "$PWD/backup:/dump" mongo-tools:local \
  mongodump --host=localhost:27017 -u root -p <pw> --authenticationDatabase=admin --out=/dump`
- **Data lives in** the `mongo_data` named volume. Back it up / snapshot the VM disk.
- **Never delete** the `mongo_keyfile` volume while `mongo_data` exists — the node
  won't start without its keyfile.
- To expose Mongo to other hosts, change the port mapping from `127.0.0.1:27017:27017`
  to `27017:27017` and firewall it appropriately (and rotate the password).

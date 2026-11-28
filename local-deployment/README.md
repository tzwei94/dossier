# macOS local deployment

Local changes built against Dossier v1.12.0 (`363f96a264f155d231421560d8cea567b406576e`). The upstream source remains unchanged; the Docker build applies the posting patches to a private copy used by the New Application Fetch action.

## Included changes

- SQLite persistence in the `dossier-local_data` Docker volume.
- Browser access bound to `127.0.0.1:3847`.
- Standard Docker bridge networking, including `host.docker.internal` for APIs on the Mac.
- LinkedIn job-description extraction and a MyCareersFuture adapter using its public job details API.
- Public-address and standard-port checks, redirect validation, request deadlines, and guarded JSON responses.
- Parser regression checks during the Docker build.
- Optional dedicated native Ollama LaunchAgent for macOS GPU inference.
- Guarded one-time import and signed-in Fetch verification tools.

## Start

Start Docker or OrbStack, then run from this directory:

```sh
cp .env.example .env
chmod 600 .env
# Fill DOSSIER_PASSWORD with a password hash and DOSSIER_SECRET with a random secret.
# See the upstream .env.example for hash-password instructions.
docker compose up -d --build
curl -fsS http://127.0.0.1:3847/api/health
```

An existing private env file can be selected with `DOSSIER_ENV_FILE=/absolute/path/to/.env`. Keep candidate data and credentials outside the repository. `private/`, local databases, backups, and env files are ignored.

For an OpenAI-compatible API listening on the Mac at port 20128, set Dossier's server address to `http://host.docker.internal:20128/v1`. For native Ollama, install the Homebrew `ollama` formula and run `./scripts/setup_local_model.sh`; then use `http://host.docker.internal:11435` with `qwen2.5:3b`. The dedicated Ollama service uses `~/.private/dossier/ollama-home` and `~/Library/Application Support/Dossier/Ollama/models`.

## Checks and private imports

The Docker build runs the public-address, LinkedIn, and MyCareersFuture checks before compiling the app. To exercise the signed-in Fetch action without saving an application:

```sh
python3 scripts/check_posting_fetch.py 'PUBLIC_JOB_URL' --expect 'WORDS FROM THE POSTING'
```

The scripts expect the local login password in `~/.private/dossier/login.env` as `DOSSIER_LOGIN_PASSWORD`. This file is never part of the image or repository.

`import_snapshot.py` is an optional migration helper for an empty v1.12.0 instance. It refuses to restore over an existing profile or applications. Keep any snapshot under the ignored `private/` directory. Use Dossier's native Export for later backups; restoring replaces app data.

## Stop or remove

`docker compose down` removes the application container and network while retaining the data volume. Export and verify a private backup before separately removing the volume. If the optional Ollama service was installed, unload `local.dossier.ollama` and archive its LaunchAgent and model directory. Do not remove a shared Homebrew Ollama installation.

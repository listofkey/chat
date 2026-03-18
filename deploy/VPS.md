# VPS Deployment

This project is set up for CI/CD deployment to a small `1C1G` VPS.

## Architecture

- GitHub Actions builds and pushes Docker images to Docker Hub
- The VPS only pulls images and restarts containers
- The VPS runs:
  - `frontend` as static site + reverse proxy
  - `backend` as FastAPI
  - `postgres`
  - `redis`

## Why this fits 1C1G

- No source build on the VPS
- Single backend worker
- Postgres and Redis are memory-limited with conservative settings
- Only port `80` is exposed publicly

## VPS bootstrap

```bash
sudo apt update
sudo apt install -y ca-certificates curl gnupg
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker $USER
sudo mkdir -p /opt/jianchat/deploy
```

Log in again after adding your user to the `docker` group.

## GitHub Secrets

Set these repository secrets before enabling deploy:

- `VPS_HOST`
- `VPS_PORT`
- `VPS_USER`
- `VPS_SSH_KEY`
- `POSTGRES_PASSWORD`
- `JWT_SECRET_KEY`
- `LLM_API_KEY`
- `CORS_ORIGINS`
- `DOCKERHUB_USERNAME`
- `DOCKERHUB_TOKEN`

`DOCKERHUB_TOKEN` should be a Docker Hub access token. If your images are public, you can remove the remote `docker login` step.

Create these Docker Hub repositories first:

- `your-dockerhub-name/jianchat-backend`
- `your-dockerhub-name/jianchat-frontend`

## Deploy path

The workflow deploys to:

```text
/opt/jianchat
```

Files placed there:

- `deploy/docker-compose.prod.yml`
- `.env`

## Trigger

Push to `main`, or run the workflow manually from GitHub Actions.

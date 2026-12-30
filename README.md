# log

Local-first ML training toolkit for PyTorch.

## Installation

```bash
pip install -e .
```

## Usage

```python
import log
import torch

@log.run(project="mnist", config={"lr": 1e-4})
def train(cfg):
    for step in range(100):
        loss = torch.rand(1).item()
        log.log("loss", loss, step=step)

train()
```

## Backend

Start the observability server:

```bash
python -m backend.main
```

## Frontend

Install and run:

```bash
cd frontend
npm install
npm run dev
```

## Structure

- `src/log/` - Training-side toolkit
- `src/backend/` - Observability server (queries, live WebSocket updates, and mutating endpoints for deleting/renaming runs and saving views, workspaces, project settings, and push subscriptions under `LOG_RUNS_ROOT`; VAPID private key is stored outside `runs_root` or at `LOG_VAPID_KEY_PATH`)
- `frontend/` - React SPA

FROM python:3.12-slim

# Инструменты, которыми агент будет пользоваться через Bash
RUN apt-get update \
 && apt-get install -y --no-install-recommends git curl ca-certificates ripgrep jq \
 && rm -rf /var/lib/apt/lists/*

# Агент работает не от root
RUN useradd -m -u 1000 agent
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY agent_bot ./agent_bot

USER agent
ENV WORKSPACE_DIR=/home/agent/workspace \
    DATA_DIR=/home/agent/data \
    PYTHONUNBUFFERED=1
CMD ["python", "-m", "agent_bot"]

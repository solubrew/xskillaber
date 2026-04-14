---
name: ollama
description: Use local Ollama models via Podman or local installation.
---

# Ollama Setup Guide

Senbot supports local LLMs via Ollama. This guide explains how to set it up, specifically for Podman users.

## 1. Start Ollama with Podman

To run Ollama in a Podman container, use the following command. This exposes the Ollama API on port 11434 and mounts a volume for model storage.

```bash
podman run -d \
  --name ollama \
  -p 11434:11434 \
  -v ollama:/root/.ollama \
  ollama/ollama
```

If you have an NVIDIA GPU, add `--device nvidia.com/gpu=all` to the command (requires NVIDIA Container Toolkit).

## 2. Pull a Model

Once the container is running, pull a model (e.g., llama3):

```bash
podman exec -it ollama ollama pull llama3
```

## 3. Configure Senbot

Update your `~/.senbot/config.json` to use Ollama.

### Basic Setup (Ollama on localhost)

If senbot is running on the same host as the Podman container:

```json
{
  "agents": {
    "defaults": {
      "model": "ollama/llama3"
    }
  },
  "providers": {
    "ollama": {
      "apiBase": "http://localhost:11434"
    }
  }
}
```

### Using Podman Network (Container to Container)

If you are running `senbot` itself inside another Podman container and want them to talk over a network:

1. Create a network: `podman network create senbot-net`
2. Run Ollama on that network: `--network senbot-net --name ollama`
3. In senbot's `config.json`, set `apiBase` to `http://ollama:11434`.

## 4. Verify Connection

Run `senbot status` to check if the Ollama provider is detected correctly:

```bash
senbot status
```

You should see:
`Ollama: ✓ http://localhost:11434`

## 5. Troubleshooting

- **Connection Refused**: Ensure the container is running (`podman ps`) and port 11434 is mapped correctly.
- **Model Not Found**: Ensure you pulled the model inside the container.
- **Slow Performance**: Check if GPU acceleration is working. Without a GPU, large models will be slow on CPU.

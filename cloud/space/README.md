---
title: BioSentinel AI
emoji: 🛡️
colorFrom: red
colorTo: blue
sdk: gradio
sdk_version: 5.49.1
app_file: app.py
pinned: false
short_description: Always-on cloud copy of the BioSentinel AI server
preload_from_hub:
  - fakespot-ai/roberta-base-ai-text-detection-v1 config.json,merges.txt,model.safetensors,special_tokens_map.json,tokenizer.json,tokenizer_config.json,vocab.json f9cdb14d1f8b105f597d80fa7b56f20c6ea0e9db
---

Always-on cloud copy of the BioSentinel deepfake and AI-content checker. The BioSentinel Android app
switches to it automatically while the main server is offline. Scans need a signed-in BioSentinel account.

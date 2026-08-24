# Jarvis — Local Voice Assistant

A fully local, privacy-first voice assistant built from scratch — my first real Python project. No cloud STT/TTS, no third-party voice data collection. Everything except the LLM reasoning step runs on-device.

## What it does

- **Voice in, voice out** — local Whisper for speech-to-text, streaming Kokoro TTS for responses
- **Reasoning** — Claude API as the assistant's "brain"
- **Two-way Telegram control** — talk to it by text or voice from anywhere, not just at the desktop
- **PC/system automation** — launches apps, opens sites, runs browser searches on command
- **Scheduled reminders** — n8n-based reminder system that notifies via Telegram even when the PC is off
- **Runs as a real service** — auto-starts on boot, built for daily use rather than as a one-off demo

## Why local

Cloud voice assistants send everything through a third party. This one keeps speech recognition and speech synthesis on-device, and only sends text to Claude for reasoning — smaller footprint, no wake-word data harvesting, and it keeps working even if a cloud voice API changes terms or pricing.

## Architecture

Voice input → local Whisper (STT) → Claude API (reasoning) → Kokoro (TTS, streamed)
                                    ↓
                    Telegram bridge (text/voice) + n8n (scheduling)
                                    ↓
                        PC/system control layer

## Status

Personal daily-use project, not packaged for general installation. Built solo, end-to-end, over about a week.

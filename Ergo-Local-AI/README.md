# 🌵 Ergo — Local AI Assistant for Android

Ergo is a local-first AI assistant designed to run on Android using Termux. It provides a mobile-friendly interface for AI conversations, offline language-model support, conversation history, and shopping-list management.

The project is designed to keep core services on the Android device while allowing optional online AI services.

## Features

- **Offline AI:** Run Qwen 2.5 0.5B locally using llama.cpp.
- **Online AI:** Optional OpenRouter integration.
- **Automatic fallback:** Use local Qwen when online AI is unavailable.
- **Conversation history:** Store conversations in SQLite.
- **Shopping lists:** Manage shopping items locally.
- **Optional Cactus integration:** Additional natural-language tool processing.
- **Mobile interface:** Access Ergo using Chrome.
- **Voice input:** Supported browser speech-recognition functionality.
- **Service management:** Start, stop, inspect and diagnose services using Termux commands.
- **Data preservation:** Installer backups and rollback protection.

## 1. Beginner installation guide

### Requirements

- Android phone with ARM64 support.
- Termux installed.
- Internet connection for initial setup and model downloads.
- Sufficient free storage for the application and AI model.
- A supported Android version and compatible Termux packages.

Use a trusted Termux distribution source. Do not download Termux APKs from unknown websites.

### Step 1 — Prepare Termux

Open Termux and update packages:

```bash
pkg update && pkg upgrade -y
```

Install Git:

```bash
pkg install git -y
```

### Step 2 — Download the project

Clone the GitHub repository:

```bash
git clone https://github.com/GAP2883/Chat.git
```

Enter the Ergo project directory:

```bash
cd Chat/Ergo-Local-AI
```

The installer is located at:

```text
installer/install.sh
```

### Step 3 — Check the installer

Run the safe validation mode:

```bash
bash installer/install.sh --check
```

This checks the device architecture, required tools, installer scripts and application source.

The check mode does not install application files or modify existing user data.

### Step 4 — Install Ergo

When ready, run:

```bash
bash installer/install.sh --install
```

The installer:

- Checks device compatibility.
- Installs required Termux packages.
- Creates the application directories.
- Backs up existing application files and service commands.
- Installs the Ergo backend and service-management scripts.
- Validates the installed Python source.
- Provides rollback protection if installation fails after the backup stage.

If an existing service is responding on a required port, installation stops rather than overwriting an active service.

Do not stop an existing working installation until you are ready to migrate it.

### Step 5 — Download the Qwen model

After installation, download the model separately:

```bash
ergo-download-qwen
```

The downloader checks the model's SHA-256 checksum before accepting it.

Model location:

```text
~/cactus-android/models/qwen2.5-0.5b-instruct-q4_k_m.gguf
```

The model is not bundled with the source repository.

An internet connection is required for the initial model download. Once downloaded, local Qwen inference can work without internet access.

### Step 6 — Start Ergo

Run:

```bash
ergo-start
```

When both services are ready, open Chrome:

```text
http://127.0.0.1:8000
```

### Step 7 — Check service status

```bash
ergo-status
```

### Step 8 — Stop services

```bash
ergo-stop
```

Use these commands rather than manually killing processes.

## 2. Application architecture

| Component | Purpose | Port |
|---|---|---:|
| Ergo Python backend | Application and API | 8000 |
| Qwen / llama.cpp | Offline AI inference | 8081 |
| Cactus | Optional tool processing | 8080 |
| SQLite | Persistent application data | — |
| OpenRouter | Optional online AI | Internet |

The Ergo backend and Qwen are the core services for local AI conversations.

Cactus and OpenRouter are optional integrations.

## 3. AI operating modes

### Offline mode

Uses the locally installed Qwen model through llama.cpp.

After installation and model download, local inference does not require an internet connection.

### Online mode

Uses OpenRouter and requires internet access and a valid API key.

Create the configuration directory:

```bash
mkdir -p ~/.config/local-ai-assistant
```

Save your API key securely:

```bash
python -c 'import getpass,pathlib; k=getpass.getpass("OpenRouter API key: ").strip(); p=pathlib.Path.home()/".config/local-ai-assistant/openrouter.key"; p.parent.mkdir(parents=True,exist_ok=True); p.write_text(k); p.chmod(0o600); print("API key saved securely")'
```

Never upload your API key to GitHub.

### Automatic mode

Attempts online AI and can fall back to local Qwen when the online request fails.

The local Qwen model must already be installed and running for offline fallback.

## 4. Optional integrations

### Cactus shopping integration

Cactus provides additional natural-language tool processing.

Cactus is optional and is not required for the core Ergo backend or direct local Qwen conversations.

Its executable and Needle model must be installed separately before using features that depend on its service.

Cactus service port: `8080`.

### Image generation (optional)

Ergo can use a local Stable Diffusion engine for image generation.

The installer does not download or bundle the Stable Diffusion engine or its model.
Install them separately at these locations:

- Engine: `~/cactus-android/image-engine/build-installer-test3/bin/sd-server`
- Model: `~/cactus-android/models/image/stable-diffusion-v1-5-Q4_0.gguf`
- Service port: `8090`

When both the executable and model are present, `ergo-start` attempts to start
Stable Diffusion along with the Qwen AI and Ergo backend. If either file is
missing, image generation is skipped; the other services can still run.

### Managing services

Run these commands in Termux:

- `ergo-start` — start Qwen, Ergo and optional Stable Diffusion.
- `ergo-status` — check service availability and optional image-engine files.
- `ergo-stop` — stop services managed by the Ergo scripts.

Service addresses:

- Ergo web interface: `http://127.0.0.1:8000`
- Qwen offline AI: `http://127.0.0.1:8081`
- Stable Diffusion: `http://127.0.0.1:8090`

The Cactus shopping engine on port `8080` is separate and must be installed
and configured independently.

### OpenRouter

Online AI is optional. Ergo can be used with local Qwen without an OpenRouter API key.

## 5. Data storage and preservation

The main application directories are:

| Data | Location |
|---|---|
| Application files | `~/cactus-android/webapp/` |
| Conversation database | `~/cactus-android/webapp/assistant.db` |
| Generated images | `~/cactus-android/webapp/generated_images/` |
| AI models | `~/cactus-android/models/` |
| Tool configuration | `~/cactus-android/tools.json` |
| Private configuration | `~/.config/local-ai-assistant/` |
| Backups | `~/cactus-android/backups/` |
| Service logs | `~/cactus-android/logs/` |

The installer is designed to preserve existing databases, generated images, models and private configuration.

Before changing an existing installation, keep an additional independent backup of important personal data.

## 6. Backup and rollback

During installation, Ergo creates a timestamped code backup.

If installation fails after the rollback protection is activated, the installer attempts to:

- Restore previously backed-up application files.
- Restore previous service commands.
- Remove newly created replacement files.
- Preserve the original installation failure exit code.

Rollback protects the files managed by the installer. It is not a substitute for a complete device backup.

Do not manually delete backup directories until you have verified the installation.

## 7. Developer information

### Project structure

```text
Ergo-Local-AI/
├── README.md
├── .gitignore
├── tools.json
├── installer/
│   ├── install.sh
│   ├── ergo-start
│   ├── ergo-stop
│   ├── ergo-status
│   ├── ergo-doctor
│   └── download-qwen-model.sh
└── webapp/
    ├── server_v5.py
    └── needle_actions.py
```

### Installer validation

From the `Ergo-Local-AI` directory:

```bash
bash installer/install.sh --check
```

Validate shell scripts:

```bash
for file in installer/*.sh installer/ergo-start installer/ergo-stop installer/ergo-status installer/ergo-doctor; do
    bash -n "$file" || exit 1
done
```

Validate Python syntax:

```bash
python -m py_compile webapp/server_v5.py webapp/needle_actions.py
```

Remove generated bytecode directories before preparing a clean source package if necessary.

### Service management

| Command | Function |
|---|---|
| `ergo-start` | Start Ergo and Qwen services |
| `ergo-stop` | Stop managed services |
| `ergo-status` | Display service status |
| `ergo-doctor` | Run diagnostic checks |
| `ergo-download-qwen` | Download and verify the Qwen model |

### Important development rule

Test changes on a development installation before upgrading a working device.

Do not run the installer over active services. Follow the port checks and migration instructions.

## 8. Troubleshooting

### Installer reports an unsupported architecture

Check:

```bash
uname -m
```

The supported architecture for this installer is:

```text
aarch64
```

### Installer reports a port conflict

Check service status:

```bash
ergo-status
```

The installer intentionally refuses to overwrite an active service on its required ports.

Only stop existing services when you are ready to perform the installation.

### Qwen is not responding

Check:

```bash
ergo-doctor
```

Confirm that the model exists:

```bash
ls -lh ~/cactus-android/models/
```

Check the Qwen endpoint:

```bash
curl http://127.0.0.1:8081/health
```

The model must be downloaded before local inference can work.

### Ergo is not responding

Check:

```bash
ergo-status
```

Check the local backend:

```bash
curl http://127.0.0.1:8000/
```

Review logs:

```bash
ls -lh ~/cactus-android/logs/
```

### OpenRouter is unavailable

Check:

- Internet connectivity.
- API key validity.
- Account credits.
- Model availability.
- Private key file permissions.

Local Qwen can provide an alternative when configured correctly.

### Cactus is unavailable

Cactus is optional. Check its installation and service separately if you use features that depend on it.

## 9. Privacy and security

Ergo may store private conversations and application data locally.

Never publish:

- API keys or credentials.
- SQLite databases containing personal information.
- Private backups.
- Downloaded model files unless explicitly intended.
- Device-specific configuration.
- Temporary logs containing private information.

Review `.gitignore` and inspect Git status before publishing changes.

## 10. Future development

Potential improvements include:

- Native Android APK.
- Better voice input and spoken responses.
- Additional local language models.
- Document and file understanding.
- Improved conversation management.
- Advanced shopping-list features.
- Optional local image-generation integration.

## 11. Repository

GitHub: https://github.com/GAP2883/Chat

Project directory: `Ergo-Local-AI`

## 12. Disclaimer

Ergo is an independent personal AI assistant project.

OpenRouter, Qwen, llama.cpp and Cactus are separate technologies and retain their respective licenses and terms of use.

Users are responsible for obtaining and using external models, software and credentials in accordance with their applicable licenses and terms.

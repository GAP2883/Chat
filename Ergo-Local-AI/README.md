🌵 Ergo — Local AI Assistant for Android

Ergo is a dual-mode AI assistant designed to run locally on Android using Termux.

It supports online AI through OpenRouter and offline AI through Qwen, with automatic fallback when the online service is unavailable.

It also includes shopping-list management powered by Cactus and persistent conversation history using SQLite.

✨ Features

- AI conversations: Ask questions and receive natural-language responses.
- Online AI: Connect to OpenRouter.
- Offline AI: Run Qwen locally without an internet connection.
- Automatic fallback: Switch to local Qwen when the online provider fails.
- Shopping list: Add and manage shopping items using Cactus.
- Chat history: Store conversations in SQLite.
- Mobile interface: Use the assistant through Chrome on Android.
- Voice input: Use supported browser speech recognition.

🏗️ Architecture

Component| Purpose| Local port
Python backend| API and application logic| 8000
Qwen / llama.cpp| Offline conversational AI| 8081
Cactus| Shopping-list tool processing| 8080
SQLite| Persistent chat and shopping data| —
OpenRouter| Online AI provider| Internet

AI operating modes

Online

- Uses OpenRouter.
- Requires an internet connection and a valid API key.

Offline

- Uses the locally installed Qwen model.
- Does not require internet after setup and model downloads.

Auto

- Tries OpenRouter first.
- Automatically falls back to Qwen when the online request fails.

Shopping-list commands use the local Cactus engine.

📱 Requirements

- Android phone with ARM64 support.
- Termux.
- Python 3.
- Git.
- llama.cpp with "llama-server".
- Cactus Android ARM64 executable.
- Qwen 2.5 0.5B Instruct GGUF model.
- Cactus Needle 3 model.
- OpenRouter API key for online mode.

Models and executables must be obtained separately; they are not included in this source-code repository.

📂 Project structure

Ergo-Local-AI/
├── .gitignore
├── README.md
├── tools.json
└── webapp/
    ├── server_v4.py
    └── upgrade_v4.py

The Android runtime files and models are kept separately on the device.

⚙️ Installation and setup

1. Install Termux

Install Termux from a trusted distribution source and open it.

Update packages:

pkg update && pkg upgrade -y
pkg install -y python git

2. Prepare the project

Clone the GitHub repository:

git clone https://github.com/GAP2883/Chat.git

Enter the project directory:

cd Chat/Ergo-Local-AI

The Python backend is located in:

webapp/server_v4.py

3. Configure OpenRouter

Create a private configuration directory:

mkdir -p ~/.config/local-ai-assistant

Enter your API key securely:

python -c 'import getpass,pathlib; k=getpass.getpass("OpenRouter API key: ").strip(); p=pathlib.Path.home()/".config/local-ai-assistant/openrouter.key"; p.parent.mkdir(parents=True,exist_ok=True); p.write_text(k); p.chmod(0o600); print("API key saved securely")'

Never upload your API key to GitHub or share it publicly.

4. Start the Qwen offline engine

In a separate Termux session:

llama-server \
-m ~/cactus-android/models/qwen2.5-0.5b-instruct-q4_k_m.gguf \
-c 1024 \
-t 2 \
--host 127.0.0.1 \
--port 8081

5. Start the Cactus engine

In another Termux session:

~/cactus-android/android-arm64/cactus \
--model ~/cactus-android/android-arm64/needle3.cact \
--tools ~/cactus-android/tools.json \
--serve --port 8080

6. Start Ergo

In another Termux session:

cd ~/Chat/Ergo-Local-AI/webapp
python server_v4.py

Open Chrome on your Android device:

http://127.0.0.1:8000

Keep the three Termux server sessions running while using Ergo.

Note: These commands assume the models and executables have already been installed in the specified local paths.

🛒 Shopping-list examples

Try these commands:

Add 5 bananas to my shopping list.

Add 2 kg potatoes to my shopping list.

Add 1 litre milk to my shopping list.

Cactus processes shopping-list requests locally and stores the results in SQLite.

🔒 Privacy and security

Ergo uses a local SQLite database for chat and shopping data.

The following files should never be uploaded to GitHub:

- OpenRouter API keys.
- SQLite databases containing personal conversations.
- Private backups.
- Large AI model files.
- Temporary Python files.

The ".gitignore" file helps prevent accidental uploads.

📴 Offline operation

After downloading all required dependencies and models, Ergo can run without an internet connection using Qwen and Cactus.

OpenRouter requires internet access.

Browser voice recognition may also require an internet connection or supported speech-recognition services.

🧰 Troubleshooting

Port 8000 already in use

Check whether another Ergo backend is running:

pgrep -af server_v4.py

Stop the existing backend if necessary:

pkill -f '[s]erver_v4.py'

Then restart:

python server_v4.py

Qwen is not responding

Check the local endpoint:

curl http://127.0.0.1:8081/health

Make sure the Qwen server is running.

Cactus is not responding

Check:

curl http://127.0.0.1:8080/

Make sure the Cactus server is running.

OpenRouter is not responding

Check:

- Internet connectivity.
- API key validity.
- OpenRouter account credits and model availability.
- API key file permissions.

Automatic mode should attempt the local Qwen fallback when an online request fails.

🚀 Future improvements

Potential future enhancements include:

- Native Android APK.
- Improved voice input and spoken responses.
- More local AI models.
- Document and file understanding.
- Better conversation management.
- Advanced shopping-list features.

👨‍💻 Repository

GitHub: https://github.com/GAP2883/Chat

Project directory: "Ergo-Local-AI"

📜 Disclaimer

Ergo is an independent personal AI assistant project. OpenRouter, Qwen, llama.cpp and Cactus are separate technologies and retain their respective licenses and terms of use.


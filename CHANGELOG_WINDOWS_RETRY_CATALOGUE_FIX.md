# Windows retry speed and channel catalogue test fix

- Fixed `test_catalogue_is_under_50_and_has_requested_category_split`: it now measures the shipped static 34-channel baseline independently from user-saved runtime channels. The runtime merge is tested separately. This prevents restored custom channels from making the test fail on an otherwise healthy Windows install.
- Installer retries reuse the existing matching repository checkout and Python virtual environment instead of moving the project aside and cloning/reinstalling everything again. The Git base is refreshed with `reset --mixed`, preserving working-tree and untracked local files.
- Python dependencies are version-probed; pip installation is skipped when installed versions already satisfy `backend/requirements.txt`. pip is no longer upgraded on every retry.
- Cached Qwen3-VL model and mmproj files are verified locally by size and GGUF header. If both pass, the Hugging Face metadata/download process is skipped.
- Faster-Whisper and dependency/HF probes redirect stdout and stderr to files and use the process exit code, preventing harmless PowerShell 5.1 stderr warnings from terminating setup.
- Validation in the build environment: 233/233 Python tests, Python compilation, JavaScript syntax and source contract validator passed. PowerShell 5.1 and the target Windows PC are not available in this build environment, so target-PC install remains unverified.

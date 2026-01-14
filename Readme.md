# Duplicate File Locator

A modern, interactive Terminal User Interface (TUI) tool for finding and managing duplicate files. Built with Python and [Rich](https://github.com/Textualize/rich), it offers a safe, visual way to clean up your storage.

## 🌟 Key Features

* **Interactive TUI:** Navigate duplicate groups and files using keyboard shortcuts.
* **Smart Preview System:**
    * **Images:** Opens a graphical popup window (resized to fit screen).
    * **PDFs:** Graphical page viewer (requires GUI) or text extraction fallback.
    * **Archives:** Lists contents of ZIP, TAR, and GZ files without extracting.
    * **Media:** Displays detailed metadata (Duration, Bitrate, Codec) for Audio/Video using FFmpeg or Mutagen.
    * **Binaries:** Fallback Hex/ASCII dump view.
    * **Code/Text:** Syntax-highlighted text preview.
* **Safe Deletion:** Files are **moved to a Session Trash** directory instead of being permanently deleted. Directory structure is preserved.
* **Smart Marking:** Auto-select duplicates to delete based on strategies:
    * *Keep Oldest / Newest*
    * *Keep Shortest Path*
    * *Mark by Pattern*
* **Recursive Control:** Toggle recursive scanning with a simple flag.

## 📦 Installation

### 1. Prerequisites
* Python 3.8+
* A Unix-like environment (Linux, macOS, WSL). *Windows CMD is not supported for raw input handling.*

### 2. Install Python Dependencies
Install the required libraries using pip:

```bash
pip install rich pypdf pymupdf Pillow mutagen
```

- `rich`: **Required** for the interface.
- `Pillow`: For Image GUI previews.
- `pymupdf`: For graphical PDF previews.
- `pypdf`: For text-based PDF previews.
- `mutagen`: For audio metadata (MP3, FLAC, etc.).

### 3. System Dependencies (Optional but Recommended)

For Media Metadata:

Install ffmpeg to get detailed info for video and audio files.

- **Ubuntu/Debian:** `sudo apt install ffmpeg`
- **macOS:** `brew install ffmpeg`

For GUI Support (Images/PDFs):

Ensure Tkinter is installed (usually included with Python, but Linux users may need it):

- **Ubuntu/Debian:** `sudo apt install python3-tk`

## 🚀 Usage

Put the dupl.py script in a directory which is on the path, and then run the script pointing to the directory you want to scan:

Bash

```
# Scan current directory (Recursive)
python3 dupl.py

# Scan specific folder
python3 dupl.py ~/Downloads

# Scan non-recursively (ignore subfolders)
python3 dupl.py ~/Downloads -n
```

### Keyboard Controls

| **Key**         | **Action**                              |
| --------------- | --------------------------------------- |
| **↑ / ↓**       | Navigate lists                          |
| **PgUp / PgDn** | Scroll fast                             |
| **Home / End**  | Jump to top/bottom                      |
| **Tab / Enter** | Switch between Group list and File list |
| **Space / d**   | Mark/Unmark file for deletion           |
| **s**           | Open **Smart Mark** menu                |
| **v**           | **View** file (Preview Mode)            |
| **x**           | Execute **Move to Trash**               |
| **q**           | Quit                                    |

**In Preview Mode:**

- **q** / **Esc**: Close preview.
- **Left / Right**: Flip pages (PDF GUI only).

## 🗑️ Trash & Recovery

This tool **does not** permanently delete files. When you press `x`:

1. Files are moved to: `~/Trash/session_YYYY-MM-DD_HH-MM-SS/`
2. The original folder structure is preserved inside the trash.
3. Collision handling: If a file with the same name exists in the trash, the new one is renamed automatically.

To recover files, simply move them back from the trash folder. To free up space, delete the trash folder manually after verification.

## 🛠️ Troubleshooting

- "No $DISPLAY environment variable found":

  This error appears if you try to open an Image/PDF GUI preview via SSH or a headless server. The tool will automatically fall back to text/hex view.

- Missing Metadata:

  If you see "No metadata tools found," install ffmpeg or the python mutagen library.

- Crashes on startup:

  Ensure you are running in a standard terminal emulator. Some IDE terminals (like PyCharm) may not handle raw input mode (tty) correctly.
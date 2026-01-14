#!/usr/bin/env python3

import os
import hashlib
import sys
import argparse
import termios
import tty
import subprocess
import datetime
import math
import json
import shutil
from pathlib import Path
from collections import defaultdict
import stat
import zipfile
import tarfile

# --- External Dependencies ---
try:
    from rich.console import Console, Group
    from rich.layout import Layout
    from rich.panel import Panel
    from rich.table import Table
    from rich.text import Text
    from rich.live import Live
    from rich import box
    from rich.progress import track, Progress
    from rich.syntax import Syntax
    from rich.align import Align
except ImportError:
    print("Error: Please install 'rich' library: pip install rich")
    sys.exit(1)

# Check for GUI libraries (Images)
HAS_GUI_SUPPORT = False
try:
    import tkinter as tk
    from PIL import Image, ImageTk
    HAS_GUI_SUPPORT = True
except ImportError:
    pass

# Check for PDF Text Extraction (pypdf)
HAS_PYPDF = False
try:
    import pypdf
    HAS_PYPDF = True
except ImportError:
    pass

# Check for PDF Rendering (PyMuPDF / fitz)
HAS_FITZ = False
try:
    import fitz # PyMuPDF
    HAS_FITZ = True
except ImportError:
    pass

# Check for Mutagen (Audio Metadata)
HAS_MUTAGEN = False
try:
    import mutagen
    HAS_MUTAGEN = True
except ImportError:
    pass

# Check for FFmpeg/FFprobe
def check_ffmpeg():
    try:
        subprocess.run(["ffprobe", "-version"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except FileNotFoundError:
        return False

HAS_FFMPEG = check_ffmpeg()

# ---------------- CONFIG ----------------

HASH_CHUNK_SIZE = 65536
SCROLL_STEP = 1

console = Console()
marked_for_delete = set()

# Initialize Session Trash Directory
TRASH_BASE = Path.home() / "Trash"
SESSION_ID = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
TRASH_DIR = TRASH_BASE / f"session_{SESSION_ID}"

# ---------------- LOGIC ----------------

def sha256(path: Path) -> str:
    h = hashlib.sha256()
    try:
        with path.open("rb") as f:
            while chunk := f.read(HASH_CHUNK_SIZE):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return "error"

def human(size):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024:
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} PB"

def is_binary(path):
    try:
        with path.open("rb") as f:
            chunk = f.read(1024)
            return b"\0" in chunk
    except OSError:
        return True

def is_image_file(path: Path):
    return path.suffix.lower() in {'.png', '.jpg', '.jpeg', '.gif', '.bmp', '.webp', '.tiff'}

def is_pdf_file(path: Path):
    return path.suffix.lower() == '.pdf'

def is_archive_file(path: Path):
    return path.suffix.lower() in {'.zip', '.tar', '.gz', '.tgz'}

def is_media_file(path: Path):
    audio = {'.mp3', '.wav', '.flac', '.aac', '.ogg', '.m4a', '.wma'}
    video = {'.mp4', '.mkv', '.avi', '.mov', '.wmv', '.flv', '.webm'}
    return path.suffix.lower() in (audio | video)

def get_file_type_description(path: Path) -> str:
    try:
        result = subprocess.run(['file', '-b', str(path)], capture_output=True, text=True)
        if result.returncode == 0:
            return result.stdout.strip()
    except Exception:
        pass
    return "Unknown Binary Data"

def get_file_properties(path: Path) -> str:
    try:
        st = path.stat()
        perms = stat.filemode(st.st_mode)
        created = datetime.datetime.fromtimestamp(st.st_ctime).strftime('%Y-%m-%d %H:%M:%S')
        modified = datetime.datetime.fromtimestamp(st.st_mtime).strftime('%Y-%m-%d %H:%M:%S')
        
        props = [
            f"[bold cyan]File:[/bold cyan] {path.name}",
            f"[bold cyan]Type:[/bold cyan] {get_file_type_description(path)}",
            f"[bold cyan]Size:[/bold cyan] {human(st.st_size)} ({st.st_size} bytes)",
            f"[bold cyan]Perms:[/bold cyan] {perms}",
            f"[bold cyan]Modified:[/bold cyan] {modified}",
            f"[bold cyan]Created:[/bold cyan]  {created}"
        ]
        return "\n".join(props)
    except Exception as e:
        return f"[red]Error reading properties: {e}[/red]"

def generate_hexdump_lines(path: Path, start_row: int, line_count: int) -> str:
    bytes_per_row = 16
    start_byte = start_row * bytes_per_row
    lines = []
    try:
        with path.open("rb") as f:
            f.seek(start_byte)
            data = f.read(line_count * bytes_per_row)
        for i in range(0, len(data), bytes_per_row):
            chunk = data[i:i+bytes_per_row]
            current_offset = start_byte + i
            hex_part = " ".join(f"{b:02x}" for b in chunk)
            hex_part = hex_part.ljust(bytes_per_row * 3 - 1)
            ascii_part = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
            line = f"[dim yellow]{current_offset:08x}[/dim yellow]  {hex_part}  [bold green]|{ascii_part}|[/bold green]"
            lines.append(line)
        if not lines: lines.append("[dim]End of file[/dim]")
        return "\n".join(lines)
    except Exception as e:
        return f"[red]Error reading hex data: {e}[/red]"

def get_ffmpeg_metadata(path: Path) -> str:
    try:
        cmd = ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", str(path)]
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0: return None
        data = json.loads(result.stdout)
        fmt = data.get("format", {})
        streams = data.get("streams", [])
        lines = []
        duration = float(fmt.get("duration", 0))
        mins, secs = divmod(duration, 60)
        bit_rate = int(fmt.get("bit_rate", 0)) // 1000
        lines.append(f"[bold magenta]Duration:[/bold magenta] {int(mins)}m {int(secs)}s")
        lines.append(f"[bold magenta]Bitrate:[/bold magenta]  {bit_rate} kb/s")
        lines.append(f"[bold magenta]Format:[/bold magenta]   {fmt.get('format_long_name', 'Unknown')}")
        tags = fmt.get("tags", {})
        if "title" in tags: lines.append(f"[bold magenta]Title:[/bold magenta]    {tags['title']}")
        if "artist" in tags: lines.append(f"[bold magenta]Artist:[/bold magenta]   {tags['artist']}")
        for s in streams:
            codec_type = s.get("codec_type", "unknown").upper()
            codec_name = s.get("codec_name", "unknown")
            lines.append("")
            lines.append(f"[bold underline]{codec_type} Stream[/bold underline]")
            lines.append(f"  [cyan]Codec:[/cyan] {codec_name}")
            if codec_type == "VIDEO":
                w = s.get("width", "?")
                h = s.get("height", "?")
                fps = s.get("avg_frame_rate", "0/0")
                try:
                    num, den = map(int, fps.split('/'))
                    if den > 0: fps = f"{num/den:.2f}"
                except: pass
                lines.append(f"  [cyan]Res:[/cyan]   {w}x{h}")
                lines.append(f"  [cyan]FPS:[/cyan]   {fps}")
            if codec_type == "AUDIO":
                hz = s.get("sample_rate", "?")
                ch = s.get("channels", "?")
                lines.append(f"  [cyan]Sample:[/cyan] {hz} Hz")
                lines.append(f"  [cyan]Chans:[/cyan]  {ch}")
        return "\n".join(lines)
    except Exception as e:
        return f"FFprobe Error: {e}"

def get_mutagen_metadata(path: Path) -> str:
    try:
        f = mutagen.File(path)
        if not f: return None
        lines = []
        if f.info:
            mins, secs = divmod(f.info.length, 60)
            bitrate = int(f.info.bitrate / 1000) if hasattr(f.info, 'bitrate') else "?"
            hz = f.info.sample_rate if hasattr(f.info, 'sample_rate') else "?"
            lines.append(f"[bold magenta]Duration:[/bold magenta] {int(mins)}m {int(secs)}s")
            lines.append(f"[bold magenta]Bitrate:[/bold magenta]  {bitrate} kb/s")
            lines.append(f"[bold magenta]Sample:[/bold magenta]   {hz} Hz")
        tags = f.tags
        if tags:
            lines.append("")
            lines.append("[bold underline]Tags[/bold underline]")
            for k in ['title', 'artist', 'album', 'genre', 'TIT2', 'TPE1']:
                val = tags.get(k)
                if val:
                    if isinstance(val, list): val = val[0]
                    lines.append(f"  [cyan]{k}:[/cyan] {val}")
        return "\n".join(lines)
    except Exception as e:
        return f"Mutagen Error: {e}"

def get_media_info_preview(path: Path) -> str:
    info = None
    source = ""
    if HAS_FFMPEG:
        info = get_ffmpeg_metadata(path)
        source = "FFmpeg"
    if not info and HAS_MUTAGEN:
        info = get_mutagen_metadata(path)
        source = "Mutagen"
    if info:
        return f"[dim]Source: {source}[/dim]\n\n{info}"
    missing = []
    if not HAS_FFMPEG: missing.append("'ffmpeg' (System)")
    if not HAS_MUTAGEN: missing.append("'mutagen' (Pip)")
    return f"[yellow]No metadata tools found.[/yellow]\n\nInstall:\n" + "\n".join(f"- {m}" for m in missing)

def get_pdf_text_preview(path: Path) -> str:
    if not HAS_PYPDF: return "Error: Install 'pypdf' to view PDF text:\n\npip install pypdf"
    try:
        text_content = []
        reader = pypdf.PdfReader(str(path))
        max_pages = min(len(reader.pages), 50)
        for i in range(max_pages):
            page_text = reader.pages[i].extract_text()
            if page_text:
                text_content.append(f"--- Page {i+1} ---")
                text_content.append(page_text)
                text_content.append("") 
        if len(reader.pages) > max_pages:
            text_content.append(f"\n... (Preview truncated at page {max_pages})")
        return "\n".join(text_content)
    except Exception as e:
        return f"Error extracting PDF text: {e}"

def get_archive_listing(path: Path) -> str:
    lines = []
    lines.append(f"{'Size':>12}  {'Date':<19}  {'Name'}")
    lines.append("-" * 60)
    count = 0
    limit = 100 
    try:
        if zipfile.is_zipfile(path):
            with zipfile.ZipFile(path, 'r') as zf:
                info_list = zf.infolist()
                for info in info_list[:limit]:
                    dt = datetime.datetime(*info.date_time).strftime('%Y-%m-%d %H:%M:%S')
                    lines.append(f"{human(info.file_size):>12}  {dt:<19}  {info.filename}")
                    count += 1
                if len(info_list) > limit:
                    lines.append(f"\n... ({len(info_list) - limit} more files not shown)")
        elif tarfile.is_tarfile(path):
            with tarfile.open(path, 'r') as tf:
                for member in tf:
                    dt = datetime.datetime.fromtimestamp(member.mtime).strftime('%Y-%m-%d %H:%M:%S')
                    lines.append(f"{human(member.size):>12}  {dt:<19}  {member.name}")
                    count += 1
                    if count >= limit:
                        lines.append(f"\n... (Listing truncated at {limit} files)")
                        break
        else:
            return "Unknown or corrupted archive format."
        if count == 0: return "Archive is empty."
        return "\n".join(lines)
    except Exception as e:
        return f"Error reading archive:\n{e}"

def show_gui_viewer(path: Path):
    if not HAS_GUI_SUPPORT: return "Python 'tk' or 'Pillow' library missing."
    if os.name == 'posix' and 'DISPLAY' not in os.environ and sys.platform != 'darwin':
        return "No $DISPLAY environment variable found.\nCannot open GUI."
    is_pdf = is_pdf_file(path)
    if is_pdf and not HAS_FITZ: return "Install 'pymupdf' for Graphical PDF View:\n\npip install pymupdf"
    try:
        root = tk.Tk()
        root.title(f"Preview: {path.name}")
        root.configure(bg="#202020")
        state = {"page_num": 0, "doc": None}
        def get_resized_imagetk(pil_image):
            screen_w = root.winfo_screenwidth()
            screen_h = root.winfo_screenheight()
            max_w = int(screen_w * 0.8)
            max_h = int(screen_h * 0.8)
            img_w, img_h = pil_image.size
            ratio = min(max_w / img_w, max_h / img_h)
            if ratio < 1:
                method = Image.Resampling.LANCZOS if hasattr(Image, "Resampling") else Image.LANCZOS
                new_size = (int(img_w * ratio), int(img_h * ratio))
                pil_image = pil_image.resize(new_size, method)
            return ImageTk.PhotoImage(pil_image)
        def render_current_page():
            try:
                if is_pdf:
                    page = state["doc"].load_page(state["page_num"])
                    pix = page.get_pixmap()
                    mode = "RGBA" if pix.alpha else "RGB"
                    pil_img = Image.frombytes(mode, [pix.width, pix.height], pix.samples)
                    root.title(f"PDF Preview: {path.name} - Page {state['page_num']+1}/{len(state['doc'])}")
                else:
                    pil_img = Image.open(path)
                tk_img = get_resized_imagetk(pil_img)
                lbl.configure(image=tk_img)
                lbl.image = tk_img
            except Exception as e:
                print(f"Render Error: {e}")
        def next_page(event=None):
            if is_pdf and state["page_num"] < len(state["doc"]) - 1:
                state["page_num"] += 1
                render_current_page()
        def prev_page(event=None):
            if is_pdf and state["page_num"] > 0:
                state["page_num"] -= 1
                render_current_page()
        def close(event=None): root.destroy()
        if is_pdf: state["doc"] = fitz.open(path)
        lbl = tk.Label(root, bg="#202020")
        lbl.pack(expand=True, fill="both", padx=10, pady=10)
        render_current_page()
        root.bind("<q>", close)
        root.bind("<Escape>", close)
        if is_pdf:
            root.bind("<Right>", next_page)
            root.bind("<Left>", prev_page)
            footer = tk.Label(root, text="Left/Right: Navigate Pages | Q: Quit", bg="#202020", fg="white")
            footer.pack(side="bottom", pady=5)
        root.update_idletasks()
        win_w = root.winfo_reqwidth()
        win_h = root.winfo_reqheight()
        screen_w = root.winfo_screenwidth()
        screen_h = root.winfo_screenheight()
        pos_x = (screen_w // 2) - (win_w // 2)
        pos_y = (screen_h // 2) - (win_h // 2)
        root.geometry(f"+{pos_x}+{pos_y}")
        root.lift()
        root.attributes('-topmost', True)
        root.after_idle(root.attributes, '-topmost', False)
        root.focus_force()
        root.mainloop()
        return None 
    except Exception as e:
        return f"GUI Error: {e}"

def find_duplicates(root: Path, recursive: bool = True):
    by_size = defaultdict(list)
    iterator = root.rglob("*") if recursive else root.glob("*")
    files = [p for p in iterator if p.is_file()]
    if not files: return []
    for p in track(files, description="Scanning file sizes..."):
        try:
            by_size[p.stat().st_size].append(p)
        except OSError: pass
    potential_dupes = {s: p for s, p in by_size.items() if len(p) > 1}
    groups = []
    total_checks = sum(len(p) for p in potential_dupes.values())
    with Progress() as progress:
        task = progress.add_task("Hashing duplicates...", total=total_checks)
        for size, paths in potential_dupes.items():
            by_hash = defaultdict(list)
            for p in paths:
                progress.advance(task)
                file_hash = sha256(p)
                if file_hash != "error": by_hash[file_hash].append(p)
            for g in by_hash.values():
                if len(g) > 1: groups.append([size, list(g)])
    groups.sort(key=lambda x: x[0], reverse=True)
    return groups

def read_key():
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        c = sys.stdin.read(1)
        if c == "\x1b":
            seq = sys.stdin.read(2)
            c += seq
            if len(seq) == 2 and seq[0] == '[' and seq[1].isdigit():
                c += sys.stdin.read(1)
        return c
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)

# --- SMART MARK LOGIC ---

def apply_smart_mark(groups, strategy, pattern=None):
    count = 0
    marked_for_delete.clear()
    
    for size, paths in groups:
        keeper = None
        sorted_paths = []
        
        if strategy == "newest":
            sorted_paths = sorted(paths, key=lambda p: p.stat().st_mtime, reverse=True)
            keeper = sorted_paths[0]
            to_mark = sorted_paths[1:]
        elif strategy == "oldest":
            sorted_paths = sorted(paths, key=lambda p: p.stat().st_mtime)
            keeper = sorted_paths[0]
            to_mark = sorted_paths[1:]
        elif strategy == "shortest":
            sorted_paths = sorted(paths, key=lambda p: len(str(p)))
            keeper = sorted_paths[0]
            to_mark = sorted_paths[1:]
        elif strategy == "pattern" and pattern:
            to_mark = [p for p in paths if pattern.lower() in p.name.lower()]
            if len(to_mark) == len(paths): to_mark.pop(0)
        else:
            continue

        for p in to_mark:
            marked_for_delete.add(p)
            count += 1
    return count

def read_line_input(prompt):
    sys.stdout.write(f"\r\033[K{prompt}")
    sys.stdout.flush()
    user_input = []
    while True:
        k = read_key()
        if k == "\r": break 
        elif k == "\x7f": 
            if user_input:
                user_input.pop()
                sys.stdout.write("\b \b")
                sys.stdout.flush()
        elif k == "\x03": return None 
        elif len(k) == 1 and k.isprintable():
            user_input.append(k)
            sys.stdout.write(k)
            sys.stdout.flush()
    return "".join(user_input)

def render_smart_mark_menu():
    text = """
    [bold white]Smart Mark Strategies[/bold white]
    
    [bold cyan]1[/bold cyan] Keep [green]Oldest[/green] (Modified Date)
    [bold cyan]2[/bold cyan] Keep [green]Newest[/green] (Modified Date)
    [bold cyan]3[/bold cyan] Keep [green]Shortest Path[/green] (Root-most)
    [bold cyan]4[/bold cyan] Mark by [green]Pattern[/green] (Name contains...)
    
    [dim]Press 1-4 or q to cancel[/dim]
    """
    return Panel(Align.center(Text.from_markup(text)), title="Smart Mark", border_style="green", box=box.ROUNDED, padding=(1, 2))

def render_message_box(title, message):
    """Renders a simple popup message box."""
    return Panel(
        Align.center(Text.from_markup(message, justify="center")),
        title=f"[bold]{title}[/bold]",
        border_style="bold yellow",
        box=box.DOUBLE,
        padding=(1, 4),
        width=60
    )

# --- RENDERING ---

def render_groups(groups, selected_idx, active_panel):
    table = Table(show_header=True, header_style="bold cyan", box=box.SIMPLE, expand=True, row_styles=["none", "dim"])
    table.add_column("#", width=4)
    table.add_column("Count", width=6, justify="center")
    table.add_column("Size", width=10, justify="right")
    start = max(0, selected_idx - 10)
    end = start + 25
    for i in range(start, min(len(groups), end)):
        size, group = groups[i]
        style = "reverse bold" if i == selected_idx else ""
        has_marks = any(p in marked_for_delete for p in group)
        count_str = f"{len(group)}"
        if has_marks: count_str += " [red]*[/red]"
        table.add_row(str(i+1), count_str, human(size), style=style)
    return Panel(table, title=f"[b]Duplicate Groups ({len(groups)})[/b]", border_style="yellow" if active_panel == "groups" else "white")

def render_files(group, selected_idx, active_panel):
    table = Table(show_header=True, header_style="bold cyan", box=box.SIMPLE, expand=True)
    table.add_column("Mark", width=4, justify="center")
    table.add_column("Date", width=19, justify="center")
    table.add_column("Path", overflow="fold")
    for i, path in enumerate(group):
        is_marked = path in marked_for_delete
        mark_symbol = "[red]✖[/red]" if is_marked else " "
        style = "reverse bold" if active_panel == "files" and i == selected_idx else ""
        try:
            mtime = path.stat().st_mtime
            date_str = datetime.datetime.fromtimestamp(mtime).strftime('%Y-%m-%d %H:%M:%S')
        except OSError:
            date_str = "???"
        path_str = str(path)
        if is_marked: path_str = f"[dim strike]{path_str}[/dim strike]"
        table.add_row(mark_symbol, date_str, path_str, style=style)
    return Panel(table, title="[b]File Details[/b]", border_style="yellow" if active_panel == "files" else "white")

def render_preview(path: Path, offset: int, screen_height: int, gui_error: str = None, cached_content: str = None, is_archive: bool = False):
    available_lines = max(5, screen_height - 2)
    if is_media_file(path):
        full_text = cached_content if cached_content else "Analyzing metadata..."
        if gui_error: full_text = f"GUI Error: {gui_error}\n\n" + full_text
        content = Text.from_markup(full_text)
        return Panel(content, title=f"Media Metadata: {path.name} | [q] Return", border_style="magenta", box=box.ROUNDED, expand=True, height=screen_height)
    elif is_archive or is_pdf_file(path):
        full_text = cached_content if cached_content else "Loading content..."
        if gui_error: full_text = f"GUI Error: {gui_error}\n\n" + full_text
        start_line = offset + 1
        end_line = start_line + available_lines
        content = Syntax(full_text, lexer="text", theme="monokai", line_numbers=True, word_wrap=True, line_range=(start_line, end_line))
        title = "Archive Contents" if is_archive else "PDF Text Preview"
        return Panel(content, title=f"{title}: {path.name} | [q] Return", border_style="magenta", box=box.ROUNDED, expand=True, height=screen_height)
    elif is_binary(path):
        properties_text = get_file_properties(path)
        if gui_error: properties_text += f"\n\n[bold yellow]GUI Error:[/bold yellow] {gui_error}"
        header_renderable = Text.from_markup(properties_text)
        header_height = properties_text.count('\n') + 2 
        hex_height = max(5, available_lines - header_height)
        hex_text = generate_hexdump_lines(path, offset, hex_height)
        hex_renderable = Text.from_markup(hex_text)
        content = Group(Panel(header_renderable, title="Properties", border_style="dim"), Panel(hex_renderable, title=f"Hex View (Offset {offset*16:x})", border_style="blue", box=box.SIMPLE))
        return Panel(content, title=f"Binary Preview: {path.name} | [q] Return", border_style="magenta", box=box.ROUNDED, expand=True, height=screen_height)
    else:
        try:
            with path.open("r", encoding="utf-8", errors="replace") as f: full_text = f.read()
            ext = path.suffix.lstrip(".") or "txt"
            start_line = offset + 1
            end_line = start_line + available_lines
            content = Syntax(full_text, lexer=ext, theme="monokai", line_numbers=True, word_wrap=False, line_range=(start_line, end_line))
        except Exception as e:
            content = Text(f"Error reading file:\n{e}", style="red")
        return Panel(content, title=f"Text Preview: {path.name} | [q] Return", border_style="magenta", box=box.ROUNDED, expand=True, height=screen_height)

def render_help():
    keys = [("↑↓", "Nav"), ("Tab", "Switch"), ("v", "View"), ("Space", "Mark"), ("s", "Smart"), ("x", "Trash"), ("q", "Quit")]
    text_parts = [f"[bold cyan]{k}[/]: {v}" for k, v in keys]
    return Panel(Text.from_markup("  ".join(text_parts), justify="center"), style="white on black", box=box.HEAVY)

def generate_layout(groups, group_idx, file_idx, active):
    layout = Layout()
    layout.split_column(Layout(name="main", ratio=1), Layout(name="help", size=3))
    layout["main"].split_row(Layout(name="left", ratio=1), Layout(name="right", ratio=2))
    current_group_files = groups[group_idx][1]
    layout["left"].update(render_groups(groups, group_idx, active))
    layout["right"].update(render_files(current_group_files, file_idx, active))
    layout["help"].update(render_help())
    return layout

def main():
    if os.name == 'nt': print("Error: This script requires a Unix-like environment."); return
    parser = argparse.ArgumentParser(description="Rich Duplicate Finder")
    parser.add_argument("path", nargs="?", default=".", help="Root path to scan")
    parser.add_argument("-n", "--no-recursive", action="store_true", help="Do not scan subdirectories")
    args = parser.parse_args()
    root = Path(args.path).resolve()
    
    console.print(f"[bold green]Scanning {root}...[/bold green]")
    groups = find_duplicates(root, recursive=not args.no_recursive)
    if not groups: console.print("[bold green]No duplicates found![/bold green]"); return

    group_idx, file_idx, active = 0, 0, "groups"
    view_mode, view_offset, view_max_lines = False, 0, 0
    gui_error_message, text_cache = None, None
    smart_mode = False
    message_box_content = None # Tuple (Title, Message) if active

    with Live(renderable=Layout(), refresh_per_second=20, screen=True, auto_refresh=False) as live:
        while True:
            if not groups: live.update(Panel("All duplicates resolved!", style="green")); read_key(); break
            screen_height = console.size.height
            page_step = max(5, screen_height - 5)
            group_idx = max(0, min(group_idx, len(groups) - 1))
            current_group_files = groups[group_idx][1]
            file_idx = max(0, min(file_idx, len(current_group_files) - 1))
            current_file_path = current_group_files[file_idx]

            # --- RENDER LAYERS ---
            if message_box_content:
                # Render Message Overlay
                live.update(render_message_box(message_box_content[0], message_box_content[1]))
                live.refresh()
                # Blocking wait for dismiss
                read_key()
                message_box_content = None
                continue

            if smart_mode:
                base_layout = generate_layout(groups, group_idx, file_idx, active)
                live.update(render_smart_mark_menu())
                live.refresh()
                key = read_key()
                if key == "1": apply_smart_mark(groups, "oldest")
                elif key == "2": apply_smart_mark(groups, "newest")
                elif key == "3": apply_smart_mark(groups, "shortest")
                elif key == "4":
                    live.stop()
                    pat = read_line_input("Enter pattern to mark: ")
                    live.start() 
                    if pat: apply_smart_mark(groups, "pattern", pat)
                smart_mode = False 
                continue

            elif view_mode:
                file_is_pdf = is_pdf_file(current_file_path)
                file_is_archive = is_archive_file(current_file_path)
                file_is_media = is_media_file(current_file_path)
                file_is_bin_view = is_binary(current_file_path) and not (file_is_pdf or file_is_archive or file_is_media)
                try:
                    if file_is_pdf or file_is_archive or file_is_media:
                        view_max_lines = text_cache.count('\n') if text_cache else 0
                    elif not file_is_bin_view:
                        with current_file_path.open("rb") as f: view_max_lines = sum(1 for _ in f)
                    else:
                        view_max_lines = math.ceil(current_file_path.stat().st_size / 16)
                except: view_max_lines = 0
                
                buffer = screen_height - 10 if file_is_bin_view else screen_height
                view_offset = max(0, min(view_offset, view_max_lines - max(1, buffer) + 5))
                target_renderable = render_preview(current_file_path, view_offset, screen_height, gui_error=gui_error_message, cached_content=text_cache, is_archive=file_is_archive)
            else:
                target_renderable = generate_layout(groups, group_idx, file_idx, active)
            
            live.update(target_renderable)
            live.refresh()
            
            # --- INPUT ---
            key = read_key()

            if key == "s" and not view_mode:
                smart_mode = True
                continue

            if key == "v":
                gui_error_message, text_cache = None, None
                if HAS_GUI_SUPPORT and (is_image_file(current_file_path) or is_pdf_file(current_file_path)):
                    error = show_gui_viewer(current_file_path)
                    if error is None: continue
                    else: gui_error_message = error
                
                if is_archive_file(current_file_path):
                    live.update(Panel("Reading archive contents...", style="bold cyan")); live.refresh()
                    text_cache = get_archive_listing(current_file_path)
                elif is_media_file(current_file_path):
                     live.update(Panel("Analyzing media metadata...", style="bold cyan")); live.refresh()
                     text_cache = get_media_info_preview(current_file_path)
                elif is_pdf_file(current_file_path):
                    live.update(Panel("Extracting PDF text (Fallback)...", style="bold cyan")); live.refresh()
                    text_cache = get_pdf_text_preview(current_file_path)
                
                view_mode = not view_mode
                view_offset = 0
                continue

            if view_mode:
                if key == "q": view_mode = False; gui_error_message = None; text_cache = None
                elif key == "\x1b[A": view_offset = max(0, view_offset - SCROLL_STEP)
                elif key == "\x1b[B": view_offset += SCROLL_STEP
                elif key == "\x1b[5~": view_offset = max(0, view_offset - page_step)
                elif key == "\x1b[6~": view_offset += page_step
                elif key in ("\x1b[H", "\x1b[1~"): view_offset = 0
                elif key in ("\x1b[F", "\x1b[4~"): view_offset = view_max_lines
                continue

            if key == "q": break
            elif key == "\x1b[A":
                if active == "groups": group_idx -= 1
                else: file_idx -= 1
            elif key == "\x1b[B":
                if active == "groups": group_idx += 1
                else: file_idx += 1
            elif key == "\x1b[5~":
                if active == "groups": group_idx -= 10
                else: file_idx -= 10
            elif key == "\x1b[6~":
                if active == "groups": group_idx += 10
                else: file_idx += 10
            elif key in ("\x1b[H", "\x1b[1~"):
                if active == "groups": group_idx = 0
                else: file_idx = 0
            elif key in ("\x1b[F", "\x1b[4~"):
                if active == "groups": group_idx = len(groups) - 1
                else: file_idx = len(current_group_files) - 1
            elif key in ("\t", "\r"):
                if active == "groups": active, file_idx = "files", 0
                else: active = "groups"
            elif key in ("d", " "):
                if active == "groups":
                    if len(groups[group_idx][1]) > 1:
                        target = groups[group_idx][1][1]
                        if target in marked_for_delete: marked_for_delete.remove(target)
                        else: marked_for_delete.add(target)
                else:
                    path = groups[group_idx][1][file_idx]
                    if path in marked_for_delete: marked_for_delete.remove(path)
                    else: marked_for_delete.add(path)
            elif key == "x":
                if not marked_for_delete: continue
                
                # Setup Trash Session
                if not TRASH_DIR.exists():
                    TRASH_DIR.mkdir(parents=True, exist_ok=True)
                
                deleted = set()
                moved_count = 0
                
                for p in list(marked_for_delete):
                    try:
                        # Calculate path relative to scan root to preserve structure
                        try:
                            rel_path = p.relative_to(root)
                        except ValueError:
                            # Fallback if file is outside root (unlikely but possible with symlinks)
                            rel_path = Path(p.name)
                            
                        dest = TRASH_DIR / rel_path
                        
                        # Ensure parent dir exists in trash
                        if not dest.parent.exists():
                            dest.parent.mkdir(parents=True, exist_ok=True)
                        
                        # Handle collision
                        if dest.exists():
                            counter = 1
                            stem = dest.stem
                            suffix = dest.suffix
                            while dest.exists():
                                dest = dest.parent / f"{stem}_{counter}{suffix}"
                                counter += 1
                        
                        shutil.move(str(p), dest)
                        deleted.add(p)
                        moved_count += 1
                    except Exception: pass
                
                marked_for_delete.clear()
                
                # Cleanup Data Structure
                for g_i in range(len(groups) - 1, -1, -1):
                    groups[g_i][1] = [f for f in groups[g_i][1] if f not in deleted]
                    if len(groups[g_i][1]) < 2: groups.pop(g_i)
                
                active = "groups"
                
                # Show Completion Message
                msg = f"""
                [bold green]Successfully moved {moved_count} files to Trash![/bold green]
                
                [cyan]Location:[/cyan]
                {TRASH_DIR}
                
                [dim]Directory structure preserved.[/dim]
                [dim]Press any key to continue.[/dim]
                """
                message_box_content = ("Operation Complete", msg)

if __name__ == "__main__":
    main()
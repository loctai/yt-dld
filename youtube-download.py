import tkinter as tk
from tkinter import ttk, messagebox, PhotoImage
import subprocess
import os
import re
import threading
import queue
import time

# ─── HÀM HỖ TRỢ ────────────────────────────────────────────────────────────────

def extract_single_video_url(playlist_url):
    match = re.search(r"v=([a-zA-Z0-9_-]+)", playlist_url)
    if match:
        return f"https://www.youtube.com/watch?v={match.group(1)}"
    return playlist_url


def run_ffmpeg_convert(input_file, target_format):
    base_name = os.path.splitext(os.path.basename(input_file))[0]
    output_dir = os.path.dirname(input_file)
    output_file = os.path.join(output_dir, f"{base_name}.{target_format}")

    if target_format == "mp4":
        cmd = [
            "ffmpeg", "-i", input_file,
            "-vcodec", "libx264", "-acodec", "aac",
            "-b:v", "2500k", "-b:a", "128k",
            "-preset", "fast", "-crf", "22", "-movflags", "+faststart",
            "-y", output_file
        ]
    elif target_format == "mkv":
        cmd = [
            "ffmpeg", "-i", input_file,
            "-c:v", "libx264", "-c:a", "aac",
            "-b:v", "2500k", "-b:a", "128k",
            "-y", output_file
        ]
    else:
        return None, "Định dạng không hỗ trợ"

    try:
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return output_file, None
    except Exception as e:
        return None, str(e)


def resource_path(relative_path):
    """Lấy đường dẫn đúng khi build .exe (PyInstaller)"""
    try:
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.abspath(".")
    return os.path.join(base_path, relative_path)
# ─── CLASS CHÍNH ────────────────────────────────────────────────────────────────

class YouTubeDownloaderApp:
    def __init__(self, root):
        self.root = root
        self.root.title("YouTube Downloader")
        self.root.geometry("640x520")
        self.root.resizable(False, False)

        icon_path = resource_path("icon.png")
        try:
            icon_img = PhotoImage(file=icon_path)
            self.root.iconphoto(True, icon_img)  # True = áp dụng cho tất cả toplevel sau
        except Exception as e:
            print(f"Không thể load icon: {e}")

        self.queue = queue.Queue()
        self.current_process = None
        self.cancel_requested = False

        self.create_widgets()
        self.check_queue()

    def create_widgets(self):
        pad = {'padx': 14, 'pady': 8}

        # URL
        ttk.Label(self.root, text="YouTube URL:").grid(row=0, column=0, sticky="w", **pad)
        self.url_var = tk.StringVar()
        ttk.Entry(self.root, textvariable=self.url_var, width=70).grid(
            row=0, column=1, columnspan=2, sticky="ew", **pad)

        # Playlist
        self.playlist_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(self.root, text="Tải toàn bộ playlist (nếu có)", variable=self.playlist_var).grid(
            row=1, column=0, columnspan=3, sticky="w", **pad)

        # File type
        ttk.Label(self.root, text="Tải về:").grid(row=2, column=0, sticky="w", **pad)
        self.filetype_var = tk.StringVar(value="mp4")
        ttk.Radiobutton(self.root, text="Video (MP4)", variable=self.filetype_var, value="mp4").grid(
            row=2, column=1, sticky="w")
        ttk.Radiobutton(self.root, text="Âm thanh (MP3)", variable=self.filetype_var, value="mp3").grid(
            row=2, column=2, sticky="w")

        # Quality

        ttk.Label(self.root, text="Chất lượng:").grid(row=3, column=0, sticky="w", padx=14, pady=8)

        self.quality_var = tk.StringVar(value="medium")

        # Dùng frame để xếp ngang, tránh lỗi grid
        quality_frame = ttk.Frame(self.root)
        quality_frame.grid(row=3, column=1, columnspan=2, sticky="w", pady=8)

        ttk.Radiobutton(quality_frame, text="Low (480p)", variable=self.quality_var, value="low").pack(side="left", padx=10)
        ttk.Radiobutton(quality_frame, text="Medium (720p)", variable=self.quality_var, value="medium").pack(side="left", padx=10)
        ttk.Radiobutton(quality_frame, text="High (1080p)", variable=self.quality_var, value="high").pack(side="left", padx=10)



        # Progress area
        self.progress = ttk.Progressbar(self.root, orient="horizontal", length=500, mode="determinate")
        self.progress.grid(row=4, column=0, columnspan=3, pady=10, padx=20, sticky="ew")

        self.percent_var = tk.StringVar(value="0%")
        ttk.Label(self.root, textvariable=self.percent_var, font=("Segoe UI", 11, "bold")).grid(
            row=5, column=0, columnspan=3, pady=(0, 10))

        self.status_var = tk.StringVar(value="Sẵn sàng...")
        ttk.Label(self.root, textvariable=self.status_var, wraplength=580).grid(
            row=6, column=0, columnspan=3, pady=6, padx=12, sticky="ew")

        # Log
        self.log_text = tk.Text(self.root, height=9, width=76, state="disabled", bg="#1e1e1e", fg="#e0e0e0", font=("Consolas", 9))
        self.log_text.grid(row=7, column=0, columnspan=3, padx=12, pady=8, sticky="nsew")

        # Buttons
        btn_frame = ttk.Frame(self.root)
        btn_frame.grid(row=8, column=0, columnspan=3, pady=12)

        self.btn_download = ttk.Button(btn_frame, text="TẢI NGAY", command=self.start_download, style="Accent.TButton")
        self.btn_download.pack(side="left", padx=10)

        ttk.Button(btn_frame, text="Hủy", command=self.cancel_download, state="disabled").pack(side="left", padx=10)

        ttk.Button(btn_frame, text="Mở thư mục output", command=self.open_output_folder).pack(side="left", padx=10)

        style = ttk.Style()
        style.configure("Accent.TButton", font=("Segoe UI", 11, "bold"))

    def log(self, msg):
        self.queue.put(("log", msg))

    def set_status(self, text):
        self.queue.put(("status", text))

    def set_progress(self, value):
        self.queue.put(("progress", value))

    def check_queue(self):
        try:
            while True:
                typ, val = self.queue.get_nowait()
                if typ == "log":
                    self.log_text.configure(state="normal")
                    self.log_text.insert("end", val + "\n")
                    self.log_text.see("end")
                    self.log_text.configure(state="disabled")
                elif typ == "status":
                    self.status_var.set(val)
                elif typ == "progress":
                    self.progress["value"] = val
                    self.percent_var.set(f"{int(val)}%")
                elif typ == "done":
                    self.btn_download.config(state="normal")
                    self.root.config(cursor="")
                    self.set_status("Hoàn tất — kiểm tra thư mục output")
        except queue.Empty:
            pass
        self.root.after(150, self.check_queue)

    def open_output_folder(self):
        folder = os.path.abspath("output")
        os.makedirs(folder, exist_ok=True)
        if os.name == 'nt':
            os.startfile(folder)
        elif os.name == 'posix':
            subprocess.call(['open' if 'darwin' in os.sys.platform else 'xdg-open', folder])

    def cancel_download(self):
        self.cancel_requested = True
        if self.current_process and self.current_process.poll() is None:
            self.current_process.terminate()
        self.set_status("Đã yêu cầu hủy...")
        self.btn_download.config(state="normal")

    def start_download(self):
        url = self.url_var.get().strip()
        if not url:
            messagebox.showwarning("Thiếu URL", "Vui lòng nhập link YouTube!")
            return

        is_playlist = self.playlist_var.get()
        if "list=" in url and not is_playlist:
            if messagebox.askyesno("Playlist", "Link chứa playlist.\nChỉ tải video này?"):
                url = extract_single_video_url(url)
            else:
                is_playlist = True

        self.btn_download.config(state="disabled")
        self.cancel_requested = False
        self.progress["value"] = 0
        self.percent_var.set("0%")
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")

        threading.Thread(
            target=self.download_task,
            args=(url, self.filetype_var.get(), self.quality_var.get(), is_playlist),
            daemon=True
        ).start()

        self.root.config(cursor="watch")
        self.set_status("Đang chuẩn bị yt-dlp...")

    def download_task(self, url, file_type, quality, is_playlist):
        output_dir = "output"
        os.makedirs(output_dir, exist_ok=True)

        audio_q = {"low": "64K", "medium": "128K", "high": "192K"}
        video_res = {"low": "480", "medium": "720", "high": "1080"}

        filename_tpl = os.path.join(output_dir, "%(title)s.%(ext)s")

        cmd = [
            "yt-dlp",
            "-o", filename_tpl,
            "--no-warnings",
            "--progress",
            "--newline"   # rất quan trọng để đọc từng dòng progress
        ]

        if file_type == "mp3":
            cmd += ["-x", "--audio-format", "mp3", "--audio-quality", audio_q.get(quality, "128K")]
        else:
            res = video_res.get(quality, "720")
            cmd += [
                "-f", f"bv*[height<={res}]+ba/best",
                "--merge-output-format", "mp4",
                "--embed-thumbnail", "--embed-metadata"
            ]

        if not is_playlist:
            cmd.append("--no-playlist")

        cmd.append(url)

        try:
            self.current_process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,          # line buffered
                universal_newlines=True
            )

            downloaded_file = None
            is_converting = False

            while True:
                if self.cancel_requested:
                    break

                line = self.current_process.stdout.readline()
                if not line and self.current_process.poll() is not None:
                    break

                line = line.strip()
                if line:
                    self.log(line)

                    # Phát hiện tên file đã tải xong
                    if "[Merger]" in line or "Destination:" in line or line.endswith(".mp4") or line.endswith(".mp3"):
                        possible_file = re.search(r"Destination: (.+)", line)
                        if possible_file:
                            downloaded_file = possible_file.group(1).strip()
                        elif line.endswith((".mp4", ".mp3", ".mkv", ".webm")):
                            parts = line.split()
                            if len(parts) > 1 and os.path.isfile(parts[-1]):
                                downloaded_file = parts[-1]

                    # Parse tiến trình
                    if "[download]" in line and "%" in line:
                        try:
                            percent_str = re.search(r"(\d+\.?\d*)%", line)
                            if percent_str:
                                percent = float(percent_str.group(1))
                                self.set_progress(percent)
                                self.set_status(f"Đang tải: {percent:.1f}%")
                        except:
                            pass

            self.current_process.wait()

            if self.cancel_requested:
                self.set_status("Đã hủy tải xuống.")
                self.set_progress(0)
                return

            if self.current_process.returncode != 0:
                self.set_status("Lỗi khi tải — xem log chi tiết")
                return

            if downloaded_file and os.path.isfile(downloaded_file):
                self.set_status("Tải xong! Đang kiểm tra file...")
                self.set_progress(100)
                self.log(f"File chính: {downloaded_file}")

                if file_type == "mp4":
                    convert = messagebox.askyesno(
                        "Convert?",
                        f"Đã tải: {os.path.basename(downloaded_file)}\n\n"
                        "Bạn muốn convert sang định dạng khác?\n"
                        "(MP4 tái mã hóa / MKV)"
                    )
                    if convert:
                        choice = messagebox.askyesno(
                            "Định dạng đích",
                            "Yes = MP4 (tái nén)\nNo = MKV"
                        )
                        target = "mp4" if choice else "mkv"

                        self.set_status(f"Đang convert sang {target.upper()}...")
                        out_file, err = run_ffmpeg_convert(downloaded_file, target)

                        if out_file:
                            self.log(f"Convert thành công → {out_file}")
                            self.set_status(f"Hoàn tất! File: {os.path.basename(out_file)}")
                        else:
                            self.log(f"Convert lỗi: {err}")
                            self.set_status("Convert thất bại — file gốc vẫn dùng được")

            else:
                self.set_status("Không tìm thấy file tải về")

        except Exception as e:
            self.log(f"Lỗi nghiêm trọng: {str(e)}")
            self.set_status("Có lỗi xảy ra")
        finally:
            self.queue.put(("done", None))
            self.current_process = None


if __name__ == "__main__":
    root = tk.Tk()
    app = YouTubeDownloaderApp(root)
    root.mainloop()

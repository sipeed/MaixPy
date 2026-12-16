
from .trans import tr

def download_file(url, file_path, callback=lambda curr, total: False):
    try:
        import requests
        import os
        if os.path.exists(file_path):
            os.remove(file_path)
        r = requests.get(url, stream=True)
        if not r.status_code in [200, 206]:
            return False, tr("Refused")
        total = int(r.headers.get('content-length', 0))
        curr = 0
        cacel = False
        with open(file_path, 'wb') as f:
            i = 0
            for chunk in r.iter_content(chunk_size=4096):
                i += 1
                if chunk:
                    curr += len(chunk)
                    f.write(chunk)
                    f.flush()
                    cacel = callback(curr, total)
                    if cacel:
                        break
        if cacel:
            try:
                os.remove(file_path)
            except Exception:
                pass
            return False, tr("Canceled")
    except Exception as e:
        print("Download error:", e)
        return False, ""
    return True, ""

MODEL_ROOT = "/root/models/maixhub"


def model_directory(model_id):
    import os

    if type(model_id) not in (str, int):
        raise ValueError("Invalid model ID")
    name = str(model_id)
    # IDs are single Linux path components. Preserve printable Unicode and
    # spaces used by existing deployments without allowing path syntax.
    if (not name.strip() or not name.isprintable() or len(name.encode("utf-8")) > 255
            or name.startswith(".") or ".." in name or "/" in name or "\\" in name):
        raise ValueError("Invalid model ID")
    path = os.path.join(MODEL_ROOT, name)
    if os.path.realpath(path) != path or os.path.islink(path):
        raise ValueError("Invalid model directory")
    return path


def _install_entry(src, dst):
    """Create a directory when src is None, otherwise replace a staged file."""
    import os

    # Pin each directory while descending. A link swapped in after preflight
    # must never redirect a write, including the metadata update.
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(MODEL_ROOT, flags)
    try:
        parts = os.path.relpath(dst, MODEL_ROOT).split(os.sep)
        if any(part in ("", ".", "..") for part in parts):
            raise ValueError("Invalid destination")
        directories = parts if src is None else parts[:-1]
        for component in directories:
            try:
                os.mkdir(component, dir_fd=fd)
            except FileExistsError:
                pass
            child = os.open(component, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        if src is not None:
            os.replace(src, parts[-1], dst_dir_fd=fd)
    finally:
        os.close(fd)


def install_model(zip_path, info):
    import json
    import os
    import stat
    import tempfile
    import zipfile

    target = model_directory(info["id"])
    os.makedirs(MODEL_ROOT, exist_ok=True)
    # Never extract through existing model files or links. Stage on the same
    # filesystem so replacing a file does not follow its previous inode.
    with tempfile.TemporaryDirectory(dir=MODEL_ROOT) as stage:
        with zipfile.ZipFile(zip_path) as archive:
            members = archive.infolist()
            if not any(not m.is_dir() for m in members):
                raise ValueError("Empty model archive")
            for member in members:
                name = member.orig_filename
                # ZipFile.extractall normalizes current-directory components.
                parts = name.split("/")
                if ("\\" in name or "\x00" in name or name.startswith("/")
                        or ".." in parts
                        or stat.S_ISLNK(member.external_attr >> 16)):
                    raise ValueError("Invalid model archive entry")
            archive.extractall(stage)
        with open(os.path.join(stage, "model_info.json"), "w") as f:
            json.dump({k: v for k, v in info.items() if k != "model"}, f)

        # Validate every destination before updating an existing installation.
        pending = []
        for current, dirs, files in os.walk(stage):
            dest = os.path.normpath(os.path.join(target, os.path.relpath(current, stage)))
            if os.path.realpath(dest) != dest or (os.path.exists(dest) and not os.path.isdir(dest)):
                raise ValueError("Invalid destination directory")
            if not files and not dirs:
                pending.append((None, dest))
            for name in files:
                path = os.path.join(dest, name)
                if os.path.islink(path) or os.path.isdir(path):
                    raise ValueError("Invalid destination file")
                pending.append((os.path.join(current, name), path))
        for src, dst in pending:
            _install_entry(src, dst)
    return target


def remove_dir(path):
    try:
        import os
        if os.path.exists(path):
            names = os.listdir(path)
            for name in names:
                os.remove(os.path.join(path, name))
            os.rmdir(path)
    except Exception as e:
        print(f"delete dir {path} error:", e)

class Audio:
    def __init__(self, file_path):
        import wave, pyaudio
        self.pyaudio = pyaudio
        self.file_path = file_path
        wf = wave.open(self.file_path, 'rb')
        self.p = pyaudio.PyAudio()
        self.channels = wf.getnchannels()
        self.stream = self.p.open(
                        format=self.p.get_format_from_width(wf.getsampwidth()),
                        channels=self.channels,
                        rate=wf.getframerate(),
                        output=True,
                        start=False,
                        stream_callback=self._play)
        self._start = 0
        self._closed = False
        self.data = b''
        while 1:
            data = wf.readframes(1024)
            if not data:
                break
            self.data += data

    def __del__(self):
        self.close()

    def _play(self, in_data, frame_count, time_info, status):
        start = self._start
        self._start += frame_count * self.pyaudio.get_sample_size(self.pyaudio.paInt16) * self.channels
        data = self.data[start : self._start]
        if self._start >= len(self.data):
            self._start = 0
        return (data, self.pyaudio.paContinue)

    def play(self):
        self.stream.stop_stream()
        self.stream.start_stream()

    def close(self):
        try:
            if not self._closed:
                self.stream.stop_stream()
                self.stream.close()
                self.p.terminate()
                self._closed = True
        except Exception as e:
            import traceback
            traceback.print_exc()

def bytes_to_human(num : int):
    if num > 1024 * 1024 * 1024:
        return f"{num / 1024 / 1024 / 1024:.2f} GB"
    if num > 1024 * 1024:
        return f"{num / 1024 / 1024:.2f} MB"
    if num > 1024:
        return f"{num / 1024:.2f} KB"
    return  f"{num}B"
